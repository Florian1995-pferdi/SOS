"""Taktische Windows-Konsole und Alarmlage."""
from __future__ import annotations

import os
import queue
import time
import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk

from praxisnotruf.audio import TonePlayer
from praxisnotruf.client_net import ClientNetwork, load_settings, settings_ready
from praxisnotruf.client_state import ClientMachine
from praxisnotruf.hotkeys import HotkeyMonitor
from praxisnotruf.store import save_json

BG = "#0B0F0C"
PANEL = "#171E19"
LINE = "#2A3530"
TEXT = "#E7EEE8"
MUTED = "#9AAB9E"
COLORS = {
    "BEREIT": ("#102016", "#D7F5E2"),
    "GESTÖRT": ("#5A4310", "#FFE7B0"),
    "ALARM": ("#8E1B24", "#FFFFFF"),
    "READY": ("#102016", "#D7F5E2"),
    "DEGRADED": ("#5A4310", "#FFE7B0"),
    "CONNECTING": ("#5A4310", "#FFE7B0"),
    "UNCONFIGURED": ("#5A4310", "#FFE7B0"),
    "SEND_UNCONFIRMED": ("#5A4310", "#FFE7B0"),
}


def client_directory() -> Path:
    base = Path(os.environ.get("LOCALAPPDATA", Path.home() / ".local" / "share"))
    path = base / "PraxisNotruf" / "Client"
    path.mkdir(parents=True, exist_ok=True)
    return path


class ClientApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.dir = client_directory()
        self.settings_path = self.dir / "client_settings.json"
        self.cfg = load_settings(self.settings_path)
        self.machine = ClientMachine()
        self.events: queue.Queue = queue.Queue()
        self.network = ClientNetwork(self.cfg, self.events, self.machine, self.settings_path)
        self.tones = TonePlayer(self.dir / "tones")
        self.network.audio_ready = self.tones.audio_ready()
        self.network.ui_ready = True
        self.hotkeys = HotkeyMonitor(self.trigger)
        self.alarm_win: tk.Toplevel | None = None
        self.selected_alarm: str | None = None
        self.silence_until = 0.0
        self.last_alarm_ids: set[str] = set()
        self.last_beep = 0.0
        self.last_fault_tone = 0.0
        self.prev_system = ""
        self.banner: tk.Label | None = None
        self.alarm_cards: dict[str, dict] = {}
        self._server_stamp = ""
        self._server_anchor = 0.0
        self.root.title("PraxisNotruf")
        self.root.geometry("520x640")
        self.root.configure(bg=BG)
        self.root.protocol("WM_DELETE_WINDOW", self.minimize)
        self._build()
        self.machine.configure(settings_ready(self.cfg), self.cfg.get("room") or "")
        if not settings_ready(self.cfg):
            self.root.after(200, self.settings)
        self.network.start()
        self.root.after(80, self.tick)

    def _build(self) -> None:
        self.head = tk.Frame(self.root, bg="#102016")
        self.head.pack(fill="x")
        top = tk.Frame(self.head, bg="#102016")
        top.pack(fill="x", padx=16, pady=12)
        self.brand = tk.Label(top, text="PRAXISNOTRUF", bg="#102016", fg=TEXT, font=("Noto Sans Display", 14, "bold"))
        self.brand.pack(side="left")
        self.lage = tk.Label(top, text="—", bg="#102016", fg=TEXT, font=("Noto Sans Display", 28, "bold"))
        self.lage.pack(side="left", expand=True)
        self.meta = tk.Label(top, text="0/0", bg="#102016", fg=TEXT, font=("JetBrains Mono", 14))
        self.meta.pack(side="right")
        self.room_label = tk.Label(self.head, text="RAUM  —", bg="#102016", fg=MUTED, font=("Noto Sans Display", 16, "bold"))
        self.room_label.pack(anchor="w", padx=16, pady=(0, 10))
        body = tk.Frame(self.root, bg=BG)
        body.pack(fill="both", expand=True, padx=16, pady=16)
        self.alarm_button = tk.Button(
            body, text="NOTRUF AUSLÖSEN", command=self.trigger, bg="#8E1B24", fg="white",
            activebackground="#6d141b", activeforeground="white", relief="flat",
            font=("Noto Sans Display", 20, "bold"), pady=16,
        )
        self.alarm_button.pack(fill="x", pady=(0, 16))
        tk.Label(body, text="ARBEITSPLÄTZE", bg=BG, fg=MUTED, font=("Inter", 11, "bold")).pack(anchor="w")
        self.roster_box = tk.Frame(body, bg=BG)
        self.roster_box.pack(fill="both", expand=True, pady=8)
        self.status = tk.Label(body, text="", bg=BG, fg=MUTED, font=("Inter", 12), wraplength=470, justify="left")
        self.status.pack(anchor="w", pady=8)
        foot = tk.Frame(self.root, bg=BG)
        foot.pack(fill="x", padx=16, pady=(0, 12))
        tk.Label(foot, text="Hotkey F1+F10", bg=BG, fg=MUTED, font=("JetBrains Mono", 11)).pack(side="left")
        self.conn = tk.Label(foot, text="Verbindung —", bg=BG, fg=MUTED, font=("JetBrains Mono", 11))
        self.conn.pack(side="right")
        tk.Button(foot, text="Einstellungen", command=self.settings, bg=PANEL, fg=TEXT, relief="flat").pack(side="right", padx=8)

    def trigger(self) -> None:
        if self.machine.active and any(a.get("source_id") == self.machine.client_id for a in self.machine.active.values()):
            self.show_alarm()
            return
        if not self.machine.connected:
            self.tones.play("fail")
            messagebox.showerror("NOTRUF", "ALARM NICHT ÜBERTRAGEN – keine Serververbindung. Sofort Ersatzalarmweg nutzen.")
            return
        self.network.request("alarm")

    def minimize(self) -> None:
        self.root.iconify()

    def close(self) -> None:
        if self.machine.active:
            messagebox.showwarning("Aktiver Alarm", "Client nicht beenden, solange ein Alarm aktiv ist.")
            return
        if messagebox.askyesno("Beenden", "Nach dem Beenden empfängt dieser PC keine Notrufe. Beenden?"):
            self.hotkeys.close()
            self.network.stop.set()
            self.tones.stop()
            self.root.destroy()

    def settings(self) -> None:
        win = tk.Toplevel(self.root)
        win.title("Einrichtung")
        win.configure(bg=PANEL)
        win.geometry("420x460")
        fields = {}
        for label, key in (("Server", "server_host"), ("TCP-Port", "server_port"), ("HTTP-Port", "http_port"), ("Raum", "room"), ("Kopplungscode", "pairing_code")):
            tk.Label(win, text=label, bg=PANEL, fg=TEXT).pack(anchor="w", padx=16, pady=(10, 0))
            var = tk.StringVar(value=str(self.cfg.get(key) or ""))
            tk.Entry(win, textvariable=var, bg=BG, fg=TEXT, insertbackground=TEXT).pack(fill="x", padx=16)
            fields[key] = var
        roster_var = tk.StringVar(value=self.cfg.get("room") or "")
        rooms = []
        try:
            rooms = [item["room"] for item in self.network.fetch_roster()]
        except OSError:
            rooms = []
        if rooms:
            ttk.Combobox(win, values=rooms, textvariable=roster_var).pack(fill="x", padx=16, pady=8)
            fields["room"] = roster_var

        def save() -> None:
            cfg = dict(self.cfg)
            cfg["server_host"] = fields["server_host"].get().strip()
            cfg["server_port"] = int(fields["server_port"].get().strip() or 5000)
            cfg["http_port"] = int(fields["http_port"].get().strip() or 8080)
            cfg["room"] = fields["room"].get().strip()
            cfg["pairing_code"] = fields["pairing_code"].get().strip()
            save_json(self.settings_path, cfg)
            self.cfg = cfg
            self.network.configure(cfg)
            self.machine.configure(settings_ready(cfg), cfg.get("room") or "")
            win.destroy()

        tk.Button(win, text="SPEICHERN", command=save, bg="#1B3A28", fg=TEXT, relief="flat").pack(pady=16)

    def show_alarm(self) -> None:
        if not self.machine.active:
            if self.alarm_win is not None:
                self.alarm_win.destroy()
                self.alarm_win = None
            self.alarm_cards = {}
            self.tones.stop()
            return
        if self.alarm_win is None:
            win = tk.Toplevel(self.root)
            win.title("NOTRUF")
            win.configure(bg=BG)
            win.geometry("720x560")
            win.attributes("-topmost", True)
            win.protocol("WM_DELETE_WINDOW", lambda: None)
            self.alarm_win = win
            self.banner = tk.Label(win, text="", bg="#5A4310", fg="#FFE7B0", font=("Inter", 14, "bold"))
            self.alarm_head = tk.Label(win, text="NOTRUF", bg="#8E1B24", fg="white", font=("Noto Sans Display", 28, "bold"), pady=12)
            self.alarm_head.pack(fill="x")
            self.alarm_body = tk.Frame(win, bg=BG)
            self.alarm_body.pack(fill="both", expand=True, padx=16, pady=12)
            bar = tk.Frame(win, bg=BG)
            bar.pack(fill="x", padx=16, pady=12)
            tk.Button(bar, text="BESTÄTIGEN", command=self.confirm, bg=PANEL, fg=TEXT, relief="flat", font=("Inter", 14, "bold"), padx=12, pady=8).pack(side="left")
            self.pause_btn = tk.Button(bar, text="TON PAUSE", command=self.pause_tone, bg=PANEL, fg=TEXT, relief="flat", font=("Inter", 14, "bold"), padx=12, pady=8)
            self.pause_btn.pack(side="left", padx=8)
            self.ack_btn = tk.Button(bar, text="QUITTIEREN", command=self.ack, bg="#8E1B24", fg="white", relief="flat", font=("Inter", 14, "bold"), padx=12, pady=8)
            self.ack_btn.pack(side="right")
        self.render_alarm()
        self.alarm_win.deiconify()
        self.alarm_win.lift()

    def render_alarm(self) -> None:
        if self.alarm_win is None:
            return
        if self.machine.stale_view or not self.machine.connected:
            self.banner.pack(fill="x", before=self.alarm_head)
            self.banner.config(text="VERBINDUNG WEG – STAND KANN VERALTET SEIN")
        else:
            self.banner.pack_forget()
        ids = list(self.machine.active)
        if self.selected_alarm not in self.machine.active:
            self.selected_alarm = ids[0]
        for gone in [aid for aid in self.alarm_cards if aid not in self.machine.active]:
            self.alarm_cards[gone]["card"].destroy()
            self.alarm_cards.pop(gone, None)
        for aid, alarm in self.machine.active.items():
            selected = aid == self.selected_alarm
            bg = "#2a1012" if selected else PANEL
            border = "#c43b45" if selected else LINE
            widgets = self.alarm_cards.get(aid)
            if widgets is None:
                card = tk.Frame(self.alarm_body, bg=bg, highlightbackground=border, highlightthickness=2)
                card.pack(fill="x", pady=6)
                card.bind("<Button-1>", lambda _e, i=aid: self.select_alarm(i))
                room = tk.Label(card, text="", bg=bg, fg=TEXT, font=("Noto Sans Display", 36, "bold"))
                room.pack(anchor="w", padx=12, pady=(8, 0))
                elapsed = tk.Label(card, text="", bg=bg, fg=TEXT, font=("JetBrains Mono", 16))
                elapsed.pack(anchor="w", padx=12)
                confirm = tk.Label(card, text="", bg=bg, fg=MUTED, font=("Inter", 13))
                confirm.pack(anchor="w", padx=12)
                seen = tk.Label(card, text="", bg=bg, fg=TEXT, font=("JetBrains Mono", 14))
                seen.pack(anchor="w", padx=12, pady=(0, 8))
                widgets = {"card": card, "room": room, "elapsed": elapsed, "confirm": confirm, "seen": seen}
                self.alarm_cards[aid] = widgets
            widgets["card"].configure(bg=bg, highlightbackground=border)
            for key in ("room", "elapsed", "confirm", "seen"):
                widgets[key].configure(bg=bg)
            widgets["room"].configure(text=alarm.get("room") or "—")
            widgets["elapsed"].configure(text=f"Laufzeit {self._elapsed(alarm.get('created_at'))}")
            conf = alarm.get("confirmations") or []
            if conf:
                first, last = conf[0], conf[-1]
                text = f"bestätigt: {first.get('room')}  {str(first.get('at') or '')[11:19]}"
                if len(conf) > 1:
                    text += f"  · zuletzt {last.get('room')}"
            else:
                text = "noch nicht bestätigt"
            widgets["confirm"].configure(text=text)
            widgets["seen"].configure(text=f"gesehen {alarm.get('seen_count', 0)}/{alarm.get('present_count', 0)}")
        remaining = max(0, int(self.silence_until - time.monotonic()))
        self.pause_btn.config(text=f"TON PAUSE  {remaining}s" if remaining else "TON PAUSE")
        can_ack = bool(self.selected_alarm and self.machine.can_ack(self.selected_alarm))
        self.ack_btn.config(state="normal" if can_ack else "disabled", bg="#8E1B24" if can_ack else "#3a2224")

    def select_alarm(self, alarm_id: str) -> None:
        self.selected_alarm = alarm_id
        self.render_alarm()

    def confirm(self) -> None:
        if not self.selected_alarm:
            return
        self.network.request("confirm", self.selected_alarm)
        self.silence_until = time.monotonic() + 120
        self.tones.stop()

    def pause_tone(self) -> None:
        self.silence_until = time.monotonic() + 300
        self.tones.stop()

    def ack(self) -> None:
        if not self.selected_alarm or not self.machine.can_ack(self.selected_alarm):
            return
        if not messagebox.askyesno("QUITTIEREN", "Alarm wirklich global beenden?", parent=self.alarm_win):
            return
        extra = {}
        alarm = self.machine.active.get(self.selected_alarm) or {}
        if self.machine.role == "empfang" and alarm.get("source_id") != self.machine.client_id:
            origin = next((row for row in self.machine.roster if row.get("client_id") == alarm.get("source_id")), None)
            if origin and origin.get("presence") == "PRESENT":
                extra["takeover"] = True
        self.network.request("ack", self.selected_alarm, **extra)

    def _elapsed(self, created: str | None) -> str:
        if not created:
            return "—"
        try:
            from datetime import datetime, timezone
            start = datetime.fromisoformat(created)
            if self.machine.server_time and self.machine.server_time != self._server_stamp:
                self._server_stamp = self.machine.server_time
                self._server_anchor = time.monotonic()
            if self.machine.server_time:
                base = datetime.fromisoformat(self.machine.server_time)
                now = base.timestamp() + max(0.0, time.monotonic() - self._server_anchor)
                seconds = max(0, int(now - start.timestamp()))
            else:
                seconds = max(0, int((datetime.now(timezone.utc) - start).total_seconds()))
        except ValueError:
            return "—"
        return f"{seconds // 3600:02d}:{(seconds % 3600) // 60:02d}:{seconds % 60:02d}"

    def render_console(self) -> None:
        machine = self.machine
        lage = machine.system_state if machine.connected else ("ALARM" if machine.active else "GESTÖRT")
        if machine.state == "SEND_UNCONFIRMED":
            lage = "GESTÖRT"
        if machine.state == "UNCONFIGURED":
            lage = "GESTÖRT"
        bg, fg = COLORS.get(lage, COLORS["GESTÖRT"])
        for widget in (self.head, self.brand, self.lage, self.meta, self.room_label):
            widget.configure(bg=bg)
        self.brand.configure(fg=fg)
        self.lage.configure(text=lage if machine.connected or machine.active else machine.state, fg=fg)
        self.meta.configure(text=f"{machine.required_present}/{machine.required_total}   {time.strftime('%H:%M:%S')}", fg=fg)
        self.room_label.configure(text=f"RAUM  {(machine.room or self.cfg.get('room') or '—').upper()}", fg=fg)
        for child in self.roster_box.winfo_children():
            child.destroy()
        for row in machine.roster:
            color = TEXT if row.get("presence") == "PRESENT" else "#FFE7B0"
            line = tk.Frame(self.roster_box, bg=BG)
            line.pack(fill="x")
            tk.Label(line, text=str(row.get("room") or "").upper(), bg=BG, fg=TEXT, font=("Noto Sans Display", 14, "bold"), width=18, anchor="w").pack(side="left")
            tk.Label(line, text=row.get("presence") or "—", bg=BG, fg=color, font=("JetBrains Mono", 12)).pack(side="right")
        missing = machine.missing_required_rooms()
        detail = machine.last_error
        if machine.state == "SEND_UNCONFIRMED":
            detail = "ÜBERTRAGUNG UNKLAR – ERSATZALARM AUSLÖSEN"
        elif machine.state == "DEGRADED" and missing:
            detail = "PFLICHTPLATZ FEHLT: " + ", ".join(missing)
        elif machine.state == "UNCONFIGURED":
            detail = "Einrichtung fehlt"
        self.status.config(text=detail)
        self.conn.config(text="Verbindung STABIL" if machine.connected else "Verbindung WEG")

    def tick(self) -> None:
        try:
            new_alarms = False
            for _ in range(80):
                try:
                    event = self.events.get_nowait()
                except queue.Empty:
                    break
                if event.get("type") == "state":
                    ids = {item["id"] for item in event.get("active") or []}
                    fresh = ids - self.last_alarm_ids
                    if fresh:
                        new_alarms = True
                        self.silence_until = 0
                        for alarm_id in fresh:
                            self.network.delivered(alarm_id)
                    self.last_alarm_ids = ids
            if new_alarms:
                self.show_alarm()
                self.tones.play("alarm", loop=True)
            if self.machine.active:
                self.show_alarm()
                now = time.monotonic()
                if now >= self.silence_until and now - self.last_beep >= 1.2:
                    self.tones.play("alarm")
                    self.last_beep = now
            elif self.alarm_win is not None:
                self.tones.play("ack")
                self.show_alarm()
            if self.machine.connected and self.machine.system_state == "GESTÖRT" and self.prev_system != "GESTÖRT":
                if time.monotonic() - self.last_fault_tone > 30:
                    self.tones.play("fault")
                    self.last_fault_tone = time.monotonic()
            self.prev_system = self.machine.system_state
            self.hotkeys.poll()
            self.render_console()
        finally:
            self.root.after(80, self.tick)


def acquire_lock(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = path.open("a+")
    try:
        if os.name == "nt":
            import msvcrt
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        handle.close()
        return None
    return handle


def run_client() -> int:
    lock = acquire_lock(client_directory() / "client.lock")
    if lock is None:
        try:
            root = tk.Tk()
            root.withdraw()
            messagebox.showwarning("PraxisNotruf", "Client läuft bereits.")
            root.destroy()
        except tk.TclError:
            print("Client läuft bereits.")
        return 1
    root = tk.Tk()
    ClientApp(root)
    root.mainloop()
    return 0
