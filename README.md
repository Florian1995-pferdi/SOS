# PraxisNotruf – Pi-Alarmdienst, erste Ausbaustufe

Entwicklungsstand. Kein geprüftes medizinisches Alarmgerät und kein alleiniger Notrufweg. Ein unabhängiger Ersatzalarmweg bleibt Pflicht. Keine Patientendaten in diesem System verwenden.

Diese Stufe legt Protokoll 2, den Raspberry-Pi-Dienst, den Sollbestand und den Präsenzwächter fest. Die taktische Windows-Oberfläche, eigene Alarmtöne, TLS und GPIO sind noch nicht enthalten.

Das festgeschriebene Protokoll steht in [docs/protocol-2.md](docs/protocol-2.md).

## Voraussetzungen

- Python 3.12, nur Standardbibliothek
- Linux mit systemd für den Pi-Betrieb
- Zustand unter `/var/lib/praxisnotruf`
- Konfiguration unter `/etc/praxisnotruf/config.json`

## Dienst lokal starten

```bash
python3 -m praxisnotruf init-config --config /tmp/praxisnotruf-config.json
python3 -m praxisnotruf serve --config /tmp/praxisnotruf-config.json --data-dir /tmp/praxisnotruf-data --http-port 8080
```

Lokale Statusseite: `http://127.0.0.1:8080/`  
Health: `http://127.0.0.1:8080/health`

Kopplungscode für einen Soll-Raum erzeugen, solange der Dienst läuft:

```bash
python3 -m praxisnotruf pair --room "Behandlung 1" --http-port 8080
```

Der Code gilt kurz, ist einmal verwendbar und erscheint nicht dauerhaft auf der Statusseite. Es ist jeweils nur ein Kopplungscode aktiv; ein neuer Code ersetzt den vorherigen.

## Installation auf dem Raspberry Pi

```bash
sudo useradd --system --home /var/lib/praxisnotruf --shell /usr/sbin/nologin praxisnotruf
sudo mkdir -p /opt/praxisnotruf /etc/praxisnotruf /var/lib/praxisnotruf
sudo cp -a praxisnotruf /opt/praxisnotruf/
sudo cp deploy/config.example.json /etc/praxisnotruf/config.json
sudo cp deploy/praxisnotruf.service /etc/systemd/system/praxisnotruf.service
sudo chown -R praxisnotruf:praxisnotruf /var/lib/praxisnotruf
sudo chmod 750 /var/lib/praxisnotruf
sudo systemctl daemon-reload
sudo systemctl enable --now praxisnotruf.service
```

Die Statusseite ist in dieser Stufe absichtlich nur auf `127.0.0.1` gebunden. TCP 5000 nur im Praxis-LAN freigeben, keine Portweiterleitung ins Internet.

Soll-Räume in `/etc/praxisnotruf/config.json` an die Praxis anpassen. Mindestens ein Raum braucht die Rolle `empfang`. Danach den Dienst neu starten.

## Verhalten dieser Stufe

- Protokoll 2, JSON-Zeilen über TCP
- Sollbestand mit Pflicht- und optionalen Plätzen
- Kopplung per kurzem Code, danach Wiederanmeldung mit ID und Token
- Präsenz `PRESENT`, `STALE`, `MISSING`, `UNPAIRED`, `OPTIONAL_OFF`
- Systemlage `BEREIT`, `GESTÖRT`, `ALARM`
- Alarm zuerst speichern, dann verteilen
- Bestätigen beendet den Alarm nicht
- Quittieren durch den Ursprung; Empfang zusätzlich, wenn der Ursprung fehlt oder bewusst übernimmt
- Aktive Alarme überleben den Neustart
- Beschädigte Zustandsdatei: Dienst startet nicht stillschweigend leer

Ein nie gekoppelter Pflichtplatz bleibt `UNPAIRED` und verhindert `BEREIT`. Nach einem Neustart sind gekoppelte Plätze zunächst `MISSING`.

## Tests

Im Projektordner:

```bash
python3 -m unittest discover -s tests -t . -v
```

Die Tests prüfen Registrierung, Präsenz einschließlich hart beendetem Client und Alarm-Persistenz.

## Grenzen

Noch nicht enthalten: Windows-Client, taktische Lageanzeige, Alarmtöne, TLS, Dateirechte-Härtung über die Dienstunit hinaus, mDNS, GPIO, Zustellquote in der Oberfläche. Transport und Kopplung sind in dieser Stufe nur für ein abgeschottetes Testnetz gedacht.
