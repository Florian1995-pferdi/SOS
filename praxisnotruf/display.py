"""Taktische Lageanzeige im LAN: Live-Stand, Anmeldung, getrennte Verwaltung."""
from __future__ import annotations

import hashlib
import hmac
import html
import json
import secrets
import threading
import time
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from praxisnotruf.service import AlarmService, ServiceError
from praxisnotruf.store import save_json

SESSION_TTL = 12 * 3600


def hash_password(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


class DisplayAuth:
    def __init__(self, password: str):
        if not password:
            raise ValueError("Anzeigepasswort fehlt")
        self._hash = hash_password(password)
        self._sessions: dict[str, float] = {}
        self._lock = threading.Lock()

    def check_password(self, password: str) -> bool:
        if not isinstance(password, str):
            return False
        return hmac.compare_digest(hash_password(password), self._hash)

    def issue(self) -> str:
        token = secrets.token_hex(24)
        with self._lock:
            self._sessions[token] = time.time() + SESSION_TTL
        return token

    def valid(self, token: str | None) -> bool:
        if not token:
            return False
        with self._lock:
            expires = self._sessions.get(token)
            if expires is None:
                return False
            if expires < time.time():
                self._sessions.pop(token, None)
                return False
            return True

    def revoke(self, token: str | None) -> None:
        if not token:
            return
        with self._lock:
            self._sessions.pop(token, None)


def resolve_display_password(config: dict[str, Any], data_dir: Path) -> str:
    configured = (config.get("display_password") or "").strip()
    data_dir = Path(data_dir)
    data_dir.mkdir(parents=True, exist_ok=True)
    auth_path = data_dir / "display_auth.json"
    note = data_dir / "display_password.txt"
    if configured:
        save_json(auth_path, {"password_hash": hash_password(configured)})
        return configured
    if note.exists():
        existing = note.read_text(encoding="utf-8").strip()
        if existing:
            save_json(auth_path, {"password_hash": hash_password(existing), "generated": True})
            return existing
    generated = secrets.token_urlsafe(9)
    save_json(auth_path, {"password_hash": hash_password(generated), "generated": True})
    note.write_text(generated + "\n", encoding="utf-8")
    try:
        note.chmod(0o600)
    except OSError:
        pass
    return generated


LIVE_PAGE = """<!doctype html>
<html lang="de"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>PraxisNotruf Lage</title>
<style>
:root{--bg:#0B0F0C;--panel:#171E19;--line:#2A3530;--text:#E7EEE8;--muted:#9AAB9E;--ok:#1B3A28;--okfg:#D7F5E2;--warn:#5A4310;--warnfg:#FFE7B0;--alarm:#8E1B24;--alarmfg:#fff}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--text);font:500 18px Inter,Segoe UI,sans-serif}
header{display:grid;grid-template-columns:1fr auto 1fr;align-items:center;padding:18px 24px;background:#102016}
header.GESTOERT,header.GESTÖRT{background:var(--warn);color:var(--warnfg)}
header.ALARM{background:var(--alarm);color:var(--alarmfg);animation:pulse 1.6s ease-in-out infinite}
header.BEREIT{background:var(--ok);color:var(--okfg)}
.brand{letter-spacing:.12em;font-weight:700}.lage{font:700 42px/1 "Noto Sans Display",Inter,sans-serif;text-align:center}
.meta{text-align:right;font-family:"JetBrains Mono",monospace}
main{padding:20px 24px 40px}h2{font-size:15px;letter-spacing:.08em;color:var(--muted);font-weight:600}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:14px}
.tile{background:var(--panel);border:1px solid var(--line);padding:16px;min-height:120px}
.tile .room{font:700 28px/1.1 "Noto Sans Display",Inter,sans-serif}
.tile.PRESENT{border-color:#2f6a45}.tile.MISSING,.tile.UNPAIRED,.tile.STALE{border-color:#b8860b;background:#241c0c}
.tile.ALARMROOM{border-color:#c43b45;background:#2a1012}
.alarm{background:#2a1012;border:1px solid #c43b45;padding:18px;margin:10px 0}
.alarm .room{font:700 40px/1 "Noto Sans Display",Inter,sans-serif}
details{margin-top:22px;background:var(--panel);border:1px solid var(--line);padding:12px 16px}
a{color:var(--muted)} .muted{color:var(--muted)}
@keyframes pulse{50%{filter:brightness(1.18)}}
</style></head>
<body>
<header id="head" class="BEREIT"><div class="brand">PRAXISNOTRUF</div><div class="lage" id="lage">—</div><div class="meta"><div id="present">—</div><div id="clock">—</div></div></header>
<main>
<h2>ARBEITSPLÄTZE</h2><div class="tiles" id="tiles"></div>
<h2>AKTIVE ALARME</h2><div id="alarms"><p class="muted">Kein aktiver Alarm.</p></div>
<details><summary>Verlauf und Ereignisse</summary><div id="history"></div><div id="events"></div></details>
<p class="muted"><a href="/manage">Verwaltung</a></p>
</main>
<script>
const head=document.getElementById('head');
function elapsed(created, server){
  const a=Date.parse(created), b=Date.parse(server); if(!a||!b) return '—';
  let s=Math.max(0,Math.floor((b-a)/1000)); const h=String(Math.floor(s/3600)).padStart(2,'0'); s%=3600;
  const m=String(Math.floor(s/60)).padStart(2,'0'); const sec=String(s%60).padStart(2,'0'); return h+':'+m+':'+sec;
}
function age(last, server){
  if(!last) return '—'; const a=Date.parse(last), b=Date.parse(server); if(!a||!b) return '—';
  return Math.max(0,Math.floor((b-a)/1000))+' s';
}
function render(s){
  const lage=s.system_state||'GESTÖRT';
  head.className=lage; document.getElementById('lage').textContent=lage;
  document.getElementById('present').textContent=(s.required_present||0)+'/'+(s.required_total||0);
  document.getElementById('clock').textContent=(s.server_time||'').slice(11,19);
  const alarmRooms=new Set((s.active||[]).map(a=>a.room));
  document.getElementById('tiles').innerHTML=(s.roster||[]).map(r=>{
    const cls=alarmRooms.has(r.room)?'ALARMROOM':r.presence;
    return '<div class="tile '+cls+'"><div class="room">'+esc(r.room)+'</div><div>'+esc(r.presence)+'</div><div class="muted">'+age(r.last_seen,s.server_time)+'</div></div>';
  }).join('');
  const alarms=s.active||[];
  document.getElementById('alarms').innerHTML=alarms.length?alarms.map(a=>{
    const conf=(a.confirmations||[]);
    const first=conf[0], last=conf[conf.length-1];
    const confText=conf.length?('bestätigt: '+esc(first.room)+' '+esc((first.at||'').slice(11,19))+(conf.length>1?' · zuletzt '+esc(last.room):'')):'noch nicht bestätigt';
    return '<div class="alarm"><div class="room">'+esc(a.room)+'</div><div>Laufzeit '+elapsed(a.created_at,s.server_time)+'</div><div>'+confText+'</div><div>gesehen '+(a.seen_count||0)+'/'+(a.present_count||0)+'</div></div>';
  }).join(''):'<p class="muted">Kein aktiver Alarm.</p>';
  document.getElementById('history').innerHTML='<p class="muted">Quittiert</p>'+(s.history||[]).map(h=>'<div>'+esc(h.room)+' · '+esc(h.cleared_by_room||'')+'</div>').join('');
  document.getElementById('events').innerHTML='<p class="muted">Ereignisse</p>'+(s.events||[]).map(e=>'<div>'+esc(e.kind)+' · '+esc(e.detail)+'</div>').join('');
}
function esc(v){return String(v??'—').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));}
const src=new EventSource('/events');
src.onmessage=ev=>{try{render(JSON.parse(ev.data));}catch(e){}};
src.onerror=()=>{document.getElementById('lage').textContent='VERBINDUNG WEG'; head.className='GESTÖRT';};
</script>
</body></html>
"""

LOGIN_PAGE = """<!doctype html>
<html lang="de"><head><meta charset="utf-8"><title>PraxisNotruf Anmeldung</title>
<style>
body{margin:0;background:#0B0F0C;color:#E7EEE8;font:500 18px Inter,Segoe UI,sans-serif;display:grid;place-items:center;min-height:100vh}
form{background:#171E19;border:1px solid #2A3530;padding:28px;min-width:320px}
input,button{width:100%;margin-top:10px;padding:10px;font:inherit;background:#101612;color:#E7EEE8;border:1px solid #2A3530}
button{background:#1B3A28;cursor:pointer}
.err{color:#FFE7B0}
</style></head>
<body><form method="post" action="/login"><h1>PRAXISNOTRUF</h1><p>Lageanzeige anmelden</p>
{error}<label>Passwort<input type="password" name="password" autofocus></label>
<button type="submit">ANMELDEN</button></form></body></html>
"""

MANAGE_PAGE = """<!doctype html>
<html lang="de"><head><meta charset="utf-8"><title>PraxisNotruf Verwaltung</title>
<style>
body{margin:0;background:#0B0F0C;color:#E7EEE8;font:500 16px Inter,Segoe UI,sans-serif}
main{max-width:880px;margin:0 auto;padding:24px}
section{background:#171E19;border:1px solid #2A3530;padding:16px;margin:14px 0}
button,select,input{font:inherit;padding:8px;background:#101612;color:#E7EEE8;border:1px solid #2A3530}
a{color:#9AAB9E} .code{font:700 28px "JetBrains Mono",monospace;letter-spacing:.12em}
</style></head>
<body><main>
<p><a href="/">Lageanzeige</a></p>
<h1>Verwaltung</h1>
<section><h2>Sollbestand</h2><div id="roster"></div></section>
<section><h2>Kopplungscode</h2>
<p>Kurz gültig, einmal verwendbar, nur hier sichtbar.</p>
<select id="room"></select> <button id="pair">CODE ERZEUGEN</button>
<p class="code" id="code"></p></section>
<section><h2>Client lösen</h2><select id="unpairRoom"></select> <button id="unpair">LÖSEN</button></section>
</main>
<script>
async function refresh(){
  const r=await fetch('/api/manage'); const s=await r.json();
  document.getElementById('roster').innerHTML=(s.roster||[]).map(x=>'<div>'+x.room+' · '+x.role+' · '+(x.required?'pflicht':'optional')+' · '+(x.paired?'gekoppelt':'frei')+'</div>').join('');
  const free=(s.roster||[]).filter(x=>!x.paired).map(x=>'<option>'+x.room+'</option>').join('');
  const paired=(s.roster||[]).filter(x=>x.paired).map(x=>'<option>'+x.room+'</option>').join('');
  document.getElementById('room').innerHTML=free; document.getElementById('unpairRoom').innerHTML=paired;
}
document.getElementById('pair').onclick=async()=>{
  const room=document.getElementById('room').value;
  const r=await fetch('/pair',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({room})});
  const s=await r.json(); document.getElementById('code').textContent=s.ok?s.pairing_code:s.message; refresh();
};
document.getElementById('unpair').onclick=async()=>{
  const room=document.getElementById('unpairRoom').value;
  await fetch('/unpair',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({room})});
  refresh();
};
refresh();
</script>
</body></html>
"""


class DisplayHandler(BaseHTTPRequestHandler):
    service: AlarmService
    auth: DisplayAuth

    def log_message(self, fmt: str, *args: Any) -> None:
        return

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path == "/health":
            self._reply(json.dumps(self.service.health(), ensure_ascii=False).encode("utf-8"), "application/json")
            return
        if parsed.path == "/roster":
            body = json.dumps({"rooms": self.service.public_roster()}, ensure_ascii=False).encode("utf-8")
            self._reply(body, "application/json")
            return
        if parsed.path == "/login":
            self._reply(LOGIN_PAGE.replace("{error}", "").encode("utf-8"), "text/html; charset=utf-8")
            return
        if not self._authed():
            self._redirect("/login")
            return
        if parsed.path in ("/", "/status", "/index.html"):
            self._reply(LIVE_PAGE.encode("utf-8"), "text/html; charset=utf-8")
            return
        if parsed.path == "/manage":
            self._reply(MANAGE_PAGE.encode("utf-8"), "text/html; charset=utf-8")
            return
        if parsed.path == "/api/state":
            self._reply(json.dumps(self.service.display_state(), ensure_ascii=False).encode("utf-8"), "application/json")
            return
        if parsed.path == "/api/manage":
            self._reply(json.dumps({"roster": self.service.public_roster()}, ensure_ascii=False).encode("utf-8"), "application/json")
            return
        if parsed.path == "/events":
            self._sse()
            return
        self.send_error(404)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length).decode("utf-8") if length else ""
        if parsed.path == "/login":
            password = ""
            if self.headers.get("Content-Type", "").startswith("application/json"):
                try:
                    password = str(json.loads(raw or "{}").get("password") or "")
                except ValueError:
                    password = ""
            else:
                password = (parse_qs(raw).get("password") or [""])[0]
            if not self.auth.check_password(password):
                page = LOGIN_PAGE.replace("{error}", "<p class='err'>Anmeldung fehlgeschlagen.</p>")
                self._reply(page.encode("utf-8"), "text/html; charset=utf-8", 401)
                return
            token = self.auth.issue()
            wants_json = self.headers.get("Content-Type", "").startswith("application/json")
            if wants_json:
                self._reply(b'{"ok":true}', "application/json", cookies=[self._cookie(token)])
            else:
                self._redirect("/", cookies=[self._cookie(token)])
            return
        if parsed.path == "/logout":
            self.auth.revoke(self._token())
            self._redirect("/login", cookies=["pn_session=; Path=/; Max-Age=0"])
            return
        if not self._authed():
            self._reply(b'{"ok":false,"message":"anmeldung erforderlich"}', "application/json", 401)
            return
        payload = {}
        if raw:
            try:
                payload = json.loads(raw) if self.headers.get("Content-Type", "").startswith("application/json") else {k: v[0] for k, v in parse_qs(raw).items()}
            except ValueError:
                self._reply(b'{"ok":false,"message":"ungueltig"}', "application/json", 400)
                return
        if parsed.path == "/pair":
            try:
                issued = self.service.issue_pairing_code(str(payload.get("room") or ""))
            except ServiceError as exc:
                self._reply(json.dumps({"ok": False, "message": str(exc)}, ensure_ascii=False).encode("utf-8"), "application/json", 400)
                return
            self._reply(json.dumps({"ok": True, **issued}, ensure_ascii=False).encode("utf-8"), "application/json")
            return
        if parsed.path == "/unpair":
            try:
                self.service.unpair(str(payload.get("room") or ""))
            except ServiceError as exc:
                self._reply(json.dumps({"ok": False, "message": str(exc)}, ensure_ascii=False).encode("utf-8"), "application/json", 400)
                return
            self._reply(b'{"ok":true}', "application/json")
            return
        self.send_error(404)

    def _sse(self) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "keep-alive")
        self.end_headers()
        last = None
        try:
            while True:
                snap = self.service.display_state()
                marker = (snap.get("revision"), snap.get("system_state"), snap.get("server_time"))
                if marker != last:
                    payload = json.dumps(snap, ensure_ascii=False)
                    self.wfile.write(f"data: {payload}\n\n".encode("utf-8"))
                    self.wfile.flush()
                    last = marker
                time.sleep(0.4)
        except (BrokenPipeError, ConnectionResetError, OSError):
            return

    def _token(self) -> str | None:
        raw = self.headers.get("Cookie")
        if not raw:
            return None
        cookie = SimpleCookie()
        cookie.load(raw)
        morsel = cookie.get("pn_session")
        return morsel.value if morsel else None

    def _authed(self) -> bool:
        return self.auth.valid(self._token())

    def _cookie(self, token: str) -> str:
        return f"pn_session={token}; HttpOnly; SameSite=Strict; Path=/"

    def _redirect(self, location: str, cookies: list[str] | None = None) -> None:
        self.send_response(303)
        self.send_header("Location", location)
        for cookie in cookies or []:
            self.send_header("Set-Cookie", cookie)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _reply(self, body: bytes, content_type: str, status: int = 200, cookies: list[str] | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for cookie in cookies or []:
            self.send_header("Set-Cookie", cookie)
        self.end_headers()
        self.wfile.write(body)
