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

Auf dem Windows-PC ist **kein** extra Python nötig. Verwendet wird der Ordner `PraxisNotruf-Windows`. Darin liegen die Programme `PraxisNotruf-Server.exe` und `PraxisNotruf-Client.exe`. Python und alles, was das Programm braucht, stecken in diesen Ordnern.

1. Den Ordner `release/PraxisNotruf-Windows` aus dem Projekt auf den PC kopieren, zum Beispiel nach `C:\PraxisNotruf-Windows`. Den ganzen Ordner kopieren, nicht nur die EXE-Datei.
2. `Install-Server.cmd` mit Rechtsklick **Als Administrator ausführen**.
3. In `C:\ProgramData\PraxisNotruf\Server\config.json` die Raumnamen eintragen.
4. Falls der Server schon läuft, das Serverfenster schließen. `Start-Server.cmd` startet ihn neu.
5. Im Browser öffnen: `http://FESTE-IP:8080/`
6. Passwort liegt in `C:\ProgramData\PraxisNotruf\Server\data\display_password.txt`, wenn in der Konfiguration keines steht.

Daten und Konfiguration liegen zusammen unter `C:\ProgramData\PraxisNotruf\Server`. Nach einem Absturz startet das Startskript den Server neu. Nach dem Einschalten startet der Autostart.

Der Ordner muss zusammenbleiben. Die EXE allein reicht nicht, weil die mitgelieferten Dateien daneben liegen.

## Windows-Client

1. Denselben Ordner `PraxisNotruf-Windows` auf den Arbeitsplatz kopieren. Wieder den ganzen Ordner, nicht nur die EXE.
2. `Install-Client.cmd` doppelklicken.
3. Auf dem Desktop erscheint die Verknüpfung **PraxisNotruf**. Darüber den Client später erneut starten.
4. In den Einstellungen die feste Serveradresse eintragen, den Raum wählen und den Kopplungscode aus der Verwaltung eingeben.
5. Unten auf der Konsole steht die aktuelle Alarm-Tastenkombination. Standard ist **F1+F10**.
6. Die Kombination lässt sich in den Einstellungen ändern, zum Beispiel `F1+F10` oder `Strg+F12`. Mindestens zwei Tasten. Speichern übernimmt die neue Kombination sofort.

Die Alarmtasten wirken auch, wenn das Clientfenster minimiert oder im Hintergrund ist. Der Autostart nach der Windows-Anmeldung bleibt bestehen. Vor der Anmeldung und bei gesperrtem Bildschirm empfängt der Client keine Alarme.

## Raspberry Pi als Client

1. Den PraxisNotruf-Ordner auf den Pi mit Bildschirm kopieren.
2. Ausführen:

```bash
sudo bash deploy/install-pi-client.sh
```

3. Auf dem Desktop liegt die Verknüpfung **PraxisNotruf**. Zusätzlich startet der Client nach der Anmeldung von selbst.
4. Einmal neu anmelden, damit die Alarmtasten auch bei minimiertem Fenster ankommen.
5. In den Einstellungen die feste Serveradresse eintragen, Raum wählen, Kopplungscode eingeben. Die aktuelle Tastenkombination steht unten auf der Konsole und lässt sich dort ändern. Standard bleibt **F1+F10**.

Der Pi-Client meldet sich am Server an, sendet den Herzschlag, spielt eigene Töne und öffnet die Alarmlage als Vollbild. Er startet nach der Anmeldung am Desktop.

## Koppeln

1. Lageanzeige öffnen und anmelden.
2. Verwaltung öffnen, Raum wählen, Code erzeugen.
3. Code am Client eingeben. Der Code gilt nur kurz und nur einmal.
4. Wenn alle Pflichtplätze da sind, zeigt die Lage **BEREIT**.

## Wenn etwas ausfällt

Server neu starten. Der letzte Alarmzustand wird wieder geladen. Fehlt ein Pflichtplatz, wird die Lage **GESTÖRT**. Ohne Verbindung zum Server den Ersatzalarmweg nutzen.
