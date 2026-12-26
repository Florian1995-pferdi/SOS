"""Sicherung und Wiederherstellung von Zustand und Sollbestand."""
from __future__ import annotations

import json
import shutil
from pathlib import Path

from praxisnotruf.store import restrict_file, utcnow


def backup_state(data_dir: Path, config_path: Path, dest: Path) -> Path:
    data_dir = Path(data_dir)
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    stamp = utcnow().replace(":", "").replace("+00:00", "Z")
    folder = dest / f"praxisnotruf-backup-{stamp}"
    folder.mkdir(parents=True, exist_ok=False)
    state = data_dir / "state.json"
    if not state.exists():
        raise FileNotFoundError("Zustandsdatei fehlt")
    shutil.copy2(state, folder / "state.json")
    shutil.copy2(config_path, folder / "config.json")
    roster = json.loads(Path(config_path).read_text(encoding="utf-8")).get("roster")
    (folder / "roster.json").write_text(json.dumps(roster, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    restrict_file(folder / "state.json")
    restrict_file(folder / "config.json")
    restrict_file(folder / "roster.json")
    try:
        folder.chmod(0o700)
    except OSError:
        pass
    return folder


def restore_state(data_dir: Path, config_path: Path, source: Path) -> None:
    data_dir = Path(data_dir)
    source = Path(source)
    state = source / "state.json"
    config = source / "config.json"
    if not state.exists() or not config.exists():
        raise FileNotFoundError("Sicherung unvollständig")
    data_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(state, data_dir / "state.json")
    shutil.copy2(config, config_path)
    restrict_file(data_dir / "state.json")
    restrict_file(Path(config_path))
