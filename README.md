# PraxisNotruf – Pi-Dienst, Client und Lageanzeige

Entwicklungsstand. Kein geprüftes medizinisches Alarmgerät und kein alleiniger Notrufweg. Ein unabhängiger Ersatzalarmweg bleibt Pflicht. Keine Patientendaten in diesem System verwenden.

Diese Stufe umfasst Protokoll 2, den Raspberry-Pi-Dienst, den Sollbestand, den Präsenzwächter, die Zustellrückmeldung, den Windows-Client und die taktische Lageanzeige im LAN. TLS, GPIO und mDNS folgen in der Härtung.

Das Protokoll steht in [docs/protocol-2.md](docs/protocol-2.md).

## Voraussetzungen

- Python 3.12, nur Standardbibliothek
- Für den Client: Windows 10/11 mit Tkinter, oder Linux mit `python3-tk`
- Zustand des Dienstes unter `/var/lib/praxisnotruf`
- Konfiguration unter `/etc/praxisnotruf/config.json`

## Dienst lokal starten

```bash
python3 -m praxisnotruf init-config --config /tmp/praxisnotruf-config.json
python3 -m praxisnotruf serve --config /tmp/praxisnotruf-config.json --data-dir /tmp/praxisnotruf-data --http-port 8080
```

Lageanzeige: `http://127.0.0.1:8080/`  
Anmeldung mit dem Passwort aus der Konfiguration. Ist `display_password` leer, erzeugt der Dienst eines und schreibt es nach `display_password.txt` im Datenverzeichnis.  
Health ohne Geheimnisse: `http://127.0.0.1:8080/health`

Kopplungscode, solange der Dienst läuft:

```bash
python3 -m praxisnotruf pair --room "Behandlung 1" --http-port 8080 --data-dir /tmp/praxisnotruf-data --password IHRPASSWORT
```

Der Code gilt kurz, ist einmal verwendbar und erscheint nur in der Verwaltung, nicht auf der Lageanzeige. Es ist jeweils nur ein Kopplungscode aktiv.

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

In `/etc/praxisnotruf/config.json` Soll-Räume und `display_password` setzen. Die Lageanzeige lauscht auf Port 8080 im Praxis-LAN und verlangt die Anmeldung. TCP 5000 und HTTP 8080 nur intern freigeben, keine Portweiterleitung ins Internet. TLS fehlt in dieser Stufe; nur in einem abgeschotteten Testnetz betreiben.

## Windows-Client

```bash
py -3.12 -m praxisnotruf.client
```

1. Serveradresse eintragen, Raum aus dem Sollbestand wählen, Kopplungscode aus der Verwaltung eingeben.
2. Nach der Kopplung merkt sich der Client ID und Token. Der Raumname kommt danach vom Server.
3. Heartbeat alle 2 Sekunden. Ohne Verbindung keine Erfolgsmeldung, Hinweis auf den Ersatzweg.
4. Nach sichtbarer Alarmlage und gestartetem Ton sendet der Client `delivered`. Die Anzeige lautet `gesehen n/m`.
5. Bestätigen lässt den Alarm aktiv und pausiert den eigenen Ton 120 Sekunden, Restzeit sichtbar. `TON PAUSE` pausiert 5 Minuten.
6. Quittieren darf der Ursprung. Der Empfang darf quittieren, wenn der Ursprung fehlt.
7. Hotkey `F1+F10`. Zuerst Windows-Registrierung von F10, F1 wird zusätzlich geprüft; Polling bleibt Rückfallebene.
8. Es läuft nur eine Client-Instanz. Beenden ist bei aktivem Alarm gesperrt. Das Fensterkreuz minimiert.

Eigene WAV-Dateien liegen unter `%LOCALAPPDATA%\PraxisNotruf\Client\tones\` und hängen nicht vom Windows-Soundschema ab.

### Login-Autostart

`deploy/Autostart_Client.cmd` legt eine Verknüpfung im Autostart des **aktuell angemeldeten** Windows-Benutzers an. Der Client startet nicht vor dem Login, nicht auf dem Sperrbildschirm und nicht bei abgemeldetem Benutzer. Diese Lücke gehört zum Betriebskonzept; der Ersatzweg bleibt nötig.

Einstellungen: `%LOCALAPPDATA%\PraxisNotruf\Client\client_settings.json`. Datei enthält den Client-Token, nicht auf andere PCs kopieren.

## Lageanzeige

Nach der Anmeldung zeigt die Seite Lage, Arbeitsplatzkacheln, aktive Alarme, Laufzeit, Bestätigung und Zustellquote. Aktualisierung per Server-Sent Events, ohne Seiten-Reload. Fällt der Browser aus, läuft der Alarmdienst weiter.

Verwaltung unter `/manage`: Kopplungscode erzeugen, Client lösen. Der Code steht nicht auf der Live-Ansicht.

## Tests

```bash
python3 -m unittest discover -s tests -t . -v
```

Geprüft werden Registrierung, Präsenz, Alarm-Persistenz, Zustellrückmeldung, Lageanzeige mit Anmeldung und die Client-Zustandsmaschine.

## Grenzen

Noch nicht enthalten: TLS, mDNS, GPIO, Dateirechte-Härtung über die Dienstunit hinaus. Transport, Lageanzeige und Kopplung sind ohne TLS nur für ein abgeschottetes Testnetz gedacht.
