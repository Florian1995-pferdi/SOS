# PraxisNotruf – Pi-Dienst, Client und Lageanzeige

Entwicklungsstand. Kein geprüftes medizinisches Alarmgerät und kein alleiniger Notrufweg. Ein unabhängiger Ersatzalarmweg bleibt Pflicht. Keine Patientendaten in diesem System verwenden.

Diese Stufe umfasst Protokoll 2, den Raspberry-Pi-Dienst, den Sollbestand, den Präsenzwächter, die Zustellrückmeldung, den Windows-Client, die taktische Lageanzeige im LAN und die Härtung für das Praxisnetz: TLS mit hinterlegter Server-Identität, Token-Hashes, Dateirechte 600, Sicherung und Wiederherstellung, optional mDNS. GPIO ist nicht enthalten.

Die kurze Installationsanleitung für Pi und Windows steht in [INSTALLATION.md](INSTALLATION.md). Das Protokoll steht in [docs/protocol-2.md](docs/protocol-2.md).

## Voraussetzungen

- Entwicklung: Python 3.12, nur Standardbibliothek. Fehlt `openssl`, erzeugt der Dienst das Zertifikat selbst.
- Server: Raspberry Pi oder Windows. Pi-Daten unter `/var/lib/praxisnotruf`, Windows-Daten unter `C:\ProgramData\PraxisNotruf\Server`
- Windows im Betrieb: Ordner `release/PraxisNotruf-Windows` mit `PraxisNotruf-Server.exe` und `PraxisNotruf-Client.exe`. Dort ist keine eigene Python-Installation nötig.
- Client auf dem Raspberry Pi: `python3-tk` und ein Abspielprogramm wie `aplay`

## Dienst lokal starten

```bash
python3 -m praxisnotruf init-config --config /tmp/praxisnotruf-config.json
python3 -m praxisnotruf serve --config /tmp/praxisnotruf-config.json --data-dir /tmp/praxisnotruf-data --http-port 8080
```

Beim ersten Start mit `tls_enabled` erzeugt der Dienst ein Übungszertifikat unter dem Datenverzeichnis und gibt den Fingerabdruck aus.

Lageanzeige: `http://127.0.0.1:8080/`  
Anmeldung mit dem Passwort aus der Konfiguration. Ist `display_password` leer, erzeugt der Dienst eines und schreibt es nach `display_password.txt` im Datenverzeichnis.  
Health ohne Geheimnisse: `http://127.0.0.1:8080/health`

Kopplungscode, solange der Dienst läuft:

```bash
python3 -m praxisnotruf pair --room "Behandlung 1" --http-port 8080 --data-dir /tmp/praxisnotruf-data --password IHRPASSWORT
```

Der Code gilt kurz, ist einmal verwendbar und erscheint nur in der Verwaltung, nicht auf der Lageanzeige. Es ist jeweils nur ein Kopplungscode aktiv.

## TLS auf dem Raspberry Pi einschalten

In der Beispielkonfiguration ist TLS bereits an:

```json
"tls_enabled": true,
"tls_cert": "",
"tls_key": ""
```

1. Dienst starten. Fehlen Zertifikat und Schlüssel, legt der Dienst `server.crt` und `server.key` unter `/var/lib/praxisnotruf` an, CN `praxisnotruf.local`. Der private Schlüssel hat Dateirecht 600.
2. Beim Dienststart erscheint `TLS aktiv. Fingerabdruck: …`.
3. Der Client nutzt TLS standardmäßig. Beim Koppeln speichert er den Fingerabdruck der Server-Identität. Spätere Anmeldungen ohne diesen Wert oder mit abweichendem Zertifikat werden abgelehnt.
4. Eigenes Praxiszertifikat: Dateien ablegen, in der Konfiguration `tls_cert` und `tls_key` setzen, Schlüssel dem Dienstbenutzer geben und auf 600 setzen. Danach Clients neu koppeln, weil die Identität wechselt.
5. `tls_enabled: false` nur in einem abgeschotteten Testnetz.

mDNS beantwortet `praxisnotruf.local`, wenn `mdns_enabled` wahr ist. Verbindlich bleibt eine feste IP oder eine DHCP-Reservierung. GPIO ist nicht Teil dieser Stufe.

## Installation auf dem Raspberry Pi

```bash
sudo useradd --system --home /var/lib/praxisnotruf --shell /usr/sbin/nologin praxisnotruf
sudo mkdir -p /opt/praxisnotruf /etc/praxisnotruf /var/lib/praxisnotruf
sudo cp -a praxisnotruf /opt/praxisnotruf/
sudo cp deploy/config.example.json /etc/praxisnotruf/config.json
sudo cp deploy/praxisnotruf.service /etc/systemd/system/praxisnotruf.service
sudo chown -R praxisnotruf:praxisnotruf /var/lib/praxisnotruf /etc/praxisnotruf/config.json
sudo chmod 750 /var/lib/praxisnotruf
sudo chmod 600 /etc/praxisnotruf/config.json
sudo systemctl daemon-reload
sudo systemctl enable --now praxisnotruf.service
```

Der Dienstbenutzer hat keine Login-Shell. Zustandsdatei, Schlüssel und Anzeigepasswort erhalten Dateirecht 600. In `/etc/praxisnotruf/config.json` Soll-Räume und `display_password` setzen. Die Lageanzeige lauscht auf Port 8080 im Praxis-LAN und verlangt die Anmeldung. TCP 5000 und HTTP 8080 nur intern freigeben, keine Portweiterleitung ins Internet.

## Sicherung und Wiederherstellung

Dienst vorher stoppen. Sicherung nicht offen im Netz ablegen.

```bash
sudo systemctl stop praxisnotruf.service
sudo -u praxisnotruf python3 -m praxisnotruf backup --config /etc/praxisnotruf/config.json --data-dir /var/lib/praxisnotruf --out /var/lib/praxisnotruf/backups
sudo -u praxisnotruf python3 -m praxisnotruf restore --config /etc/praxisnotruf/config.json --data-dir /var/lib/praxisnotruf --from-dir /PFAD/ZUR/SICHERUNG
sudo systemctl start praxisnotruf.service
```

Die Sicherung enthält Zustand, Konfiguration und Sollbestand. Tokens liegen darin nur als Hash.

## Windows-Client

Im Betrieb den Ordner `release/PraxisNotruf-Windows` kopieren und `Install-Client.cmd` starten. Eine eigene Python-Installation ist dafür nicht nötig. Zur Entwicklung:

```bash
py -3.12 -m praxisnotruf.client
```

1. Serveradresse eintragen (`praxisnotruf.local` oder feste IP), Raum aus dem Sollbestand wählen, Kopplungscode aus der Verwaltung eingeben. TLS bleibt an.
2. Nach der Kopplung merkt sich der Client ID, Token und Server-Identität. Der Raumname kommt danach vom Server.
3. Heartbeat alle 2 Sekunden. Ohne Verbindung keine Erfolgsmeldung, Hinweis auf den Ersatzweg.
4. Nach sichtbarer Alarmlage und gestartetem Ton sendet der Client `delivered`. Die Anzeige lautet `gesehen n/m`.
5. Bestätigen lässt den Alarm aktiv und pausiert den eigenen Ton 120 Sekunden, Restzeit sichtbar. `TON PAUSE` pausiert 5 Minuten.
6. Quittieren darf der Ursprung. Der Empfang darf quittieren, wenn der Ursprung fehlt.
7. Alarmtasten standardmäßig `F1+F10`, in den Einstellungen änderbar. Die aktuelle Kombination steht auf der Konsole. Die Tasten wirken auch bei minimiertem oder im Hintergrund liegendem Fenster.
8. Es läuft nur eine Client-Instanz. Die zweite Instanz wird abgelehnt. Beenden ist bei aktivem Alarm gesperrt. Das Fensterkreuz minimiert.

Die Bereitschaftskonsole bleibt kompakt. Die Alarmlage öffnet immer als Vollbild, zeigt den Raum als größtes Element, darunter Laufzeit, Bestätigung und `gesehen n/m`, mit großen Tasten `BESTÄTIGEN`, `TON PAUSE` und `QUITTIEREN`. Das Vollbild bleibt bis zur Quittierung. Ein neuer Alarm holt die Alarmlage wieder ins Vollbild, auch wenn die Konsole minimiert war.

Eigene WAV-Dateien liegen unter `%LOCALAPPDATA%\PraxisNotruf\Client\tones\` und hängen nicht vom Windows-Soundschema ab.

### Login-Autostart

`deploy/Autostart_Client.cmd` legt eine Verknüpfung im Autostart des **aktuell angemeldeten** Windows-Benutzers an. Der Client startet nicht vor dem Login, nicht auf dem Sperrbildschirm und nicht bei abgemeldetem Benutzer. Diese Lücke gehört zum Betriebskonzept; der Ersatzweg bleibt nötig.

Einstellungen: `%LOCALAPPDATA%\PraxisNotruf\Client\client_settings.json`. Datei enthält den Client-Token und die Server-Identität, nicht auf andere PCs kopieren.

## Lageanzeige

Nach der Anmeldung zeigt die Seite Lage, Arbeitsplatzkacheln, aktive Alarme, Laufzeit, Bestätigung und Zustellquote. Aktualisierung per Server-Sent Events, ohne Seiten-Reload. Fällt der Browser aus, läuft der Alarmdienst weiter.

Verwaltung unter `/manage`: Kopplungscode erzeugen, Client lösen. Der Code steht nicht auf der Live-Ansicht.

## Tests

```bash
python3 -m unittest discover -s tests -t . -v
```

Geprüft werden Registrierung, Präsenz, Alarm-Persistenz, Zustellrückmeldung, Lageanzeige mit Anmeldung, Client-Zustand, Hash-Speicherung und TLS mit hinterlegter Identität.

## Grenzen

GPIO ist nicht enthalten. mDNS ist Komfort, keine verbindliche Adressierung. Das System bleibt ein Entwicklungsstand und ersetzt keinen unabhängigen Ersatzalarmweg.
