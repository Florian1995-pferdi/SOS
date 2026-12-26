# PraxisNotruf installieren

Kurzanleitung für den Praxisbetrieb. Kein geprüftes medizinisches Alarmgerät. Ein unabhängiger Ersatzalarmweg bleibt Pflicht.

Es gibt genau einen Server: entweder einen Raspberry Pi oder einen Windows-PC. Die Arbeitsplätze sind Clients, ebenfalls Windows oder Raspberry Pi mit Bildschirm.

## Vorher im Netz

Dem Server im Router eine **feste Adresse** geben, am besten als **DHCP-Reservierung**. Die Clients tragen diese Adresse in den Einstellungen ein. `praxisnotruf.local` ist nur eine Hilfe, keine verlässliche Adresse.

Ports 5000 und 8080 nur im Praxisnetz lassen, nicht ins Internet weiterleiten.

## Raspberry Pi als Server

1. Den Ordner PraxisNotruf auf den Pi kopieren.
2. Terminal öffnen und ausführen:

```bash
sudo bash deploy/install-pi-server.sh
```

3. In `/etc/praxisnotruf/config.json` die Raumnamen der Praxis eintragen und speichern.
4. Dienst neu starten: `sudo systemctl restart praxisnotruf.service`
5. Am Empfang im Browser öffnen: `http://FESTE-IP:8080/`
6. Passwort steht in der Konfiguration. Ist es leer, liegt es in `/var/lib/praxisnotruf/display_password.txt`.

Der Dienst startet beim Einschalten und nach einem Absturz neu. Aktive Alarme bleiben gespeichert.

## Windows-PC als Server

1. Den Ordner PraxisNotruf auf den PC kopieren, zum Beispiel nach `C:\PraxisNotruf`.
2. `deploy\windows\Install-Server.cmd` mit Rechtsklick **Als Administrator ausführen**.
3. In `C:\ProgramData\PraxisNotruf\Server\config.json` die Raumnamen eintragen.
4. Falls der Server schon läuft, das Serverfenster schließen. `Start-Server.cmd` startet ihn neu.
5. Im Browser öffnen: `http://FESTE-IP:8080/`
6. Passwort liegt in `C:\ProgramData\PraxisNotruf\Server\data\display_password.txt`, wenn in der Konfiguration keines steht.

Daten und Konfiguration liegen zusammen unter `C:\ProgramData\PraxisNotruf\Server`. Fehlt Python, lädt das Installationsskript eine portable Laufzeit. Nach einem Absturz startet das Startskript den Server neu. Nach dem Einschalten startet der Autostart.

## Windows-Client

1. Denselben PraxisNotruf-Ordner auf den Arbeitsplatz kopieren.
2. `deploy\windows\Install-Client.cmd` doppelklicken.
3. In den Einstellungen die feste Serveradresse eintragen, den Raum wählen und den Kopplungscode aus der Verwaltung eingeben.

Der Client startet nach der Windows-Anmeldung. Vor der Anmeldung und bei gesperrtem Bildschirm empfängt er keine Alarme.

## Raspberry Pi als Client

1. Den PraxisNotruf-Ordner auf den Pi mit Bildschirm kopieren.
2. Ausführen:

```bash
sudo bash deploy/install-pi-client.sh
```

3. `praxisnotruf-client` starten oder den Pi neu anmelden.
4. In den Einstellungen die feste Serveradresse eintragen, Raum wählen, Kopplungscode eingeben.

Der Pi-Client meldet sich am Server an, sendet den Herzschlag, spielt eigene Töne und öffnet die Alarmlage als Vollbild. Er startet nach der Anmeldung am Desktop.

## Koppeln

1. Lageanzeige öffnen und anmelden.
2. Verwaltung öffnen, Raum wählen, Code erzeugen.
3. Code am Client eingeben. Der Code gilt nur kurz und nur einmal.
4. Wenn alle Pflichtplätze da sind, zeigt die Lage **BEREIT**.

## Wenn etwas ausfällt

Server neu starten. Der letzte Alarmzustand wird wieder geladen. Fehlt ein Pflichtplatz, wird die Lage **GESTÖRT**. Ohne Verbindung zum Server den Ersatzalarmweg nutzen.
