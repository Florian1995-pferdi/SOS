#!/usr/bin/env python3
"""Deckel und M3-Anschraubungen für die Verteilung (bananaaa).

Die Schale ist an der Rückseite (Y = 40 mm) offen.
Der Deckel wird mit M3-Senkkopfschrauben befestigt.
Die Einschmelzmuttern sitzen in 4,0-mm-Löchern.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import trimesh

ROOT = Path(__file__).resolve().parent
SRC = ROOT / "Verteilung_bananaaa.stl"

# Gehäuse, Originalkoordinaten
Y_BACK = 40.0
Z_TOP_OUTER = 2.0
Z_BOT_OUTER = -67.0
X_MAX = 125.0

# M3-Senkkopf / Einschmelzmutter
INSERT_HOLE_D = 4.0
INSERT_HOLE_DEPTH = 6.5
INSERT_CHAMFER_D = 4.8
INSERT_CHAMFER_H = 0.45
BOSS_D = 9.2
BOSS_DEPTH = 9.0  # von der Rückseite nach innen
SCREW_CLEARANCE_D = 3.4
CSK_D = 6.4
CSK_ANGLE_DEG = 90.0

# 6 Schrauben: oben und unten, jeweils links / mitte / rechts
SCREW_XS = (12.0, 62.5, 113.0)
SCREW_Z_TOP = -6.0
SCREW_Z_BOT = -59.0
SCREW_POINTS = tuple((x, SCREW_Z_TOP) for x in SCREW_XS) + tuple(
    (x, SCREW_Z_BOT) for x in SCREW_XS
)

LID_THICKNESS = 4.0
LIP_HEIGHT = 2.8
LIP_WALL = 1.6
LIP_CLEARANCE = 0.30
# Innenöffnung an der Rückseite
OPEN_X0, OPEN_X1 = 2.0, 123.0
OPEN_Z0, OPEN_Z1 = -65.0, 0.0


def _as_mesh(mesh: trimesh.Trimesh) -> trimesh.Trimesh:
    mesh = mesh.copy()
    mesh.merge_vertices()
    mesh.remove_unreferenced_vertices()
    trimesh.repair.fix_normals(mesh)
    return mesh


def cylinder_along_y(radius: float, y0: float, y1: float, x: float, z: float, sections: int = 72) -> trimesh.Trimesh:
    height = abs(y1 - y0)
    cyl = trimesh.creation.cylinder(radius=radius, height=height, sections=sections)
    # Z -> Y
    rot = trimesh.transformations.rotation_matrix(np.pi / 2.0, [1.0, 0.0, 0.0])
    cyl.apply_transform(rot)
    cyl.apply_translation([x, 0.5 * (y0 + y1), z])
    return _as_mesh(cyl)


def cone_along_y(r0: float, r1: float, y0: float, y1: float, x: float, z: float, sections: int = 72) -> trimesh.Trimesh:
    """Kegelstumpf von Radius r0 bei y0 nach r1 bei y1."""
    height = abs(y1 - y0)
    # trimesh cone: radius at bottom, tip or truncated via cylinder? use creation.cone then scale
    # Build frustum manually for reliability.
    angles = np.linspace(0.0, 2.0 * np.pi, sections, endpoint=False)
    c0 = np.column_stack([r0 * np.cos(angles), np.full(sections, y0), r0 * np.sin(angles)])
    c1 = np.column_stack([r1 * np.cos(angles), np.full(sections, y1), r1 * np.sin(angles)])
    verts = np.vstack([c0, c1, [[0.0, y0, 0.0]], [[0.0, y1, 0.0]]])
    faces = []
    for i in range(sections):
        j = (i + 1) % sections
        faces.append([i, j, sections + j])
        faces.append([i, sections + j, sections + i])
        faces.append([2 * sections, j, i])
        faces.append([2 * sections + 1, sections + i, sections + j])
    mesh = trimesh.Trimesh(vertices=verts, faces=np.asarray(faces), process=True)
    mesh.apply_translation([x, 0.0, z])
    return _as_mesh(mesh)


def box(x0, x1, y0, y1, z0, z1) -> trimesh.Trimesh:
    extents = [x1 - x0, y1 - y0, z1 - z0]
    mesh = trimesh.creation.box(extents=extents)
    mesh.apply_translation([(x0 + x1) / 2.0, (y0 + y1) / 2.0, (z0 + z1) / 2.0])
    return _as_mesh(mesh)


def union_all(meshes: list[trimesh.Trimesh]) -> trimesh.Trimesh:
    result = meshes[0]
    for mesh in meshes[1:]:
        result = result.union(mesh, engine="manifold")
    return _as_mesh(result)


def difference_all(base: trimesh.Trimesh, cutters: list[trimesh.Trimesh]) -> trimesh.Trimesh:
    result = base
    for cutter in cutters:
        result = result.difference(cutter, engine="manifold")
    return _as_mesh(result)


def boss_solid(x: float, z: float) -> trimesh.Trimesh:
    y0 = Y_BACK - BOSS_DEPTH
    y1 = Y_BACK
    r = BOSS_D / 2.0
    parts = [cylinder_along_y(r, y0, y1, x, z)]

    # Steg zur nächsten Deck- bzw. Bodenplatte, damit der Dom trägt.
    half_w = r
    if z > -30.0:
        # Deckelplatte innen bei Z = 0
        parts.append(box(x - half_w, x + half_w, y0, y1, z, 0.35))
    else:
        # Boden innen bei Z = -65
        parts.append(box(x - half_w, x + half_w, y0, y1, -65.35, z))
    return union_all(parts)


def insert_cutter(x: float, z: float) -> list[trimesh.Trimesh]:
    y_face = Y_BACK + 0.05
    y_bottom = Y_BACK - INSERT_HOLE_DEPTH
    hole = cylinder_along_y(INSERT_HOLE_D / 2.0, y_bottom, y_face, x, z)
    chamfer = cone_along_y(
        INSERT_CHAMFER_D / 2.0,
        INSERT_HOLE_D / 2.0,
        y_face,
        Y_BACK - INSERT_CHAMFER_H,
        x,
        z,
    )
    return [hole, chamfer]


def build_housing(src: trimesh.Trimesh) -> trimesh.Trimesh:
    housing = src
    for x, z in SCREW_POINTS:
        housing = housing.union(boss_solid(x, z), engine="manifold")
    cutters: list[trimesh.Trimesh] = []
    for x, z in SCREW_POINTS:
        cutters.extend(insert_cutter(x, z))
    housing = difference_all(housing, cutters)
    return housing


def countersink_depth() -> float:
    # 90° Senkung: radiale Differenz = Tiefe
    return 0.5 * (CSK_D - SCREW_CLEARANCE_D)


def build_lid() -> trimesh.Trimesh:
    """Deckel in Drucklage: Außenfläche auf Z=0, Lippe nach +Z."""
    # Original: Deckel sitzt auf der YZ-Rückseite. Drucklage dreht die Rückseite nach oben.
    # Abbildung Drucklage:
    #   X_print = X_gehäuse
    #   Y_print = Z_gehäuse - Z_BOT_OUTER   (0 .. 69)
    #   Z_print = 0 an der Außenfläche, Lippe zeigt nach +Z
    height = Z_TOP_OUTER - Z_BOT_OUTER  # 69
    plate = box(0.0, X_MAX, 0.0, height, 0.0, LID_THICKNESS)

    # Zentrierlippe
    lip_x0 = OPEN_X0 + LIP_CLEARANCE
    lip_x1 = OPEN_X1 - LIP_CLEARANCE
    lip_y0 = (OPEN_Z0 - Z_BOT_OUTER) + LIP_CLEARANCE
    lip_y1 = (OPEN_Z1 - Z_BOT_OUTER) - LIP_CLEARANCE
    z_lip0 = LID_THICKNESS - 0.02
    z_lip1 = LID_THICKNESS + LIP_HEIGHT
    outer = box(lip_x0, lip_x1, lip_y0, lip_y1, z_lip0, z_lip1)
    inner = box(
        lip_x0 + LIP_WALL,
        lip_x1 - LIP_WALL,
        lip_y0 + LIP_WALL,
        lip_y1 - LIP_WALL,
        z_lip0 - 0.1,
        z_lip1 + 0.1,
    )
    lip = outer.difference(inner, engine="manifold")

    # Aussparungen in der oberen und unteren Lippe für Dom und Steg
    keepouts = []
    relief = BOSS_D / 2.0 + 0.7
    for x, z in SCREW_POINTS:
        if z > -30.0:
            keepouts.append(
                box(x - relief, x + relief, lip_y1 - LIP_WALL - 0.4, lip_y1 + 0.4, z_lip0 - 0.2, z_lip1 + 0.2)
            )
        else:
            keepouts.append(
                box(x - relief, x + relief, lip_y0 - 0.4, lip_y0 + LIP_WALL + 0.4, z_lip0 - 0.2, z_lip1 + 0.2)
            )
    lip = difference_all(lip, keepouts)
    lid = plate.union(lip, engine="manifold")

    cutters = []
    csk_depth = countersink_depth()
    for x, z in SCREW_POINTS:
        y = z - Z_BOT_OUTER
        # Durchgangsloch, etwas länger als Platte+Lippe
        cutters.append(cylinder_z(SCREW_CLEARANCE_D / 2.0, -0.2, z_lip1 + 0.3, x, y))
        # Senkung von der Außenfläche (Z=0) nach innen
        cutters.append(
            cone_along_z(CSK_D / 2.0, SCREW_CLEARANCE_D / 2.0, -0.02, csk_depth, x, y)
        )
    lid = difference_all(lid, cutters)
    return lid


def cylinder_z(radius: float, z0: float, z1: float, x: float, y: float, sections: int = 72) -> trimesh.Trimesh:
    height = abs(z1 - z0)
    cyl = trimesh.creation.cylinder(radius=radius, height=height, sections=sections)
    cyl.apply_translation([x, y, 0.5 * (z0 + z1)])
    return _as_mesh(cyl)


def cone_along_z(r0: float, r1: float, z0: float, z1: float, x: float, y: float, sections: int = 72) -> trimesh.Trimesh:
    height = abs(z1 - z0)
    angles = np.linspace(0.0, 2.0 * np.pi, sections, endpoint=False)
    c0 = np.column_stack([r0 * np.cos(angles), r0 * np.sin(angles), np.full(sections, z0)])
    c1 = np.column_stack([r1 * np.cos(angles), r1 * np.sin(angles), np.full(sections, z1)])
    verts = np.vstack([c0, c1, [[0.0, 0.0, z0]], [[0.0, 0.0, z1]]])
    faces = []
    for i in range(sections):
        j = (i + 1) % sections
        faces.append([i, j, sections + j])
        faces.append([i, sections + j, sections + i])
        faces.append([2 * sections, j, i])
        faces.append([2 * sections + 1, sections + i, sections + j])
    mesh = trimesh.Trimesh(vertices=verts, faces=np.asarray(faces), process=True)
    mesh.apply_translation([x, y, 0.0])
    return _as_mesh(mesh)


def lid_in_assembly(lid_print: trimesh.Trimesh) -> trimesh.Trimesh:
    """Drucklage zurück auf die Gehäuse-Rückseite legen."""
    lid = lid_print.copy()
    # print (x, y, z) -> housing (x, Y_BACK + lid_thickness - z_print_from_outer?)
    # Druck: Z=0 Außenfläche, Z=LID_THICKNESS Innenfläche, Lippe weiter +Z
    # Montage: Außenfläche bei Y = Y_BACK + LID_THICKNESS, Innenfläche bei Y = Y_BACK
    # y_housing = Y_BACK + LID_THICKNESS - z_print
    # z_housing = y_print + Z_BOT_OUTER
    verts = lid.vertices.copy()
    x = verts[:, 0]
    y_print = verts[:, 1]
    z_print = verts[:, 2]
    lid.vertices = np.column_stack(
        [x, Y_BACK + LID_THICKNESS - z_print, y_print + Z_BOT_OUTER]
    )
    trimesh.repair.fix_normals(lid)
    return lid


def main() -> None:
    src = trimesh.load(SRC, force="mesh")
    src = _as_mesh(src)
    if not src.is_watertight:
        raise SystemExit("Ausgangsteil ist nicht wasserdicht")

    housing = build_housing(src)
    lid = build_lid()
    assembly_lid = lid_in_assembly(lid)
    assembly = trimesh.util.concatenate([housing, assembly_lid])

    housing.export(ROOT / "Verteilung_bananaaa_mit_anschraubungen.stl")
    lid.export(ROOT / "Deckel_M3.stl")
    assembly.export(ROOT / "Zusammenbau_Vorschau.stl")

    print("housing", housing.bounds, "watertight", housing.is_watertight, "volume", round(housing.volume, 1))
    print("lid", lid.bounds, "watertight", lid.is_watertight, "volume", round(lid.volume, 1))
    print("screws", SCREW_POINTS)
    print("csk depth", round(countersink_depth(), 3))


if __name__ == "__main__":
    main()
