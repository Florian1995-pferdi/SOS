# PraxisNotruf Protokoll 2

Stand: zweite Ausbaustufe, 26.12.2026  
Status: festgeschrieben für Server und spätere Clients. Protokoll 1 aus Fassung 2.0 ist nicht kompatibel. Server und alle Clients werden gemeinsam umgestellt.

Transport: UTF-8, eine JSON-Nachricht pro Zeile, höchstens 64 KiB, TCP-Port 5000. Im Praxisnetz mit TLS 1.2 oder neuer. Der Client prüft die beim Koppeln gespeicherte Server-Identität (SHA-256 des Zertifikats). Unverschlüsselter Betrieb nur im abgeschotteten Testnetz.

## Nachrichten

### Client → Server

| Typ | Pflichtfelder | Zweck |
| --- | --- | --- |
| `hello` | `protocol` = 2, `room` | Erstkopplung mit `pairing_code` oder Wiederanmeldung mit `client_id` und `token` |
| `heartbeat` | optional `client_time`, `ui_ready`, `audio_ready` | Lebenszeichen; `last_seen` folgt dem Serverzeitpunkt |
| `alarm` | `request_id` (UUID, zugleich Alarm-ID) | Notruf auslösen |
| `confirm` | `request_id`, `alarm_id` | Bestätigen; Alarm bleibt aktiv |
| `ack` | `request_id`, `alarm_id`, optional `takeover` | Quittieren |
| `delivered` | `alarm_id` | Client hat den neuen Alarm angezeigt und den Ton gestartet |

### Server → Client

| Typ | Inhalt |
| --- | --- |
| `welcome` | zugewiesener Raum, Rolle, Pflicht, Serverzeit, Revision, `server_fingerprint`; bei Erstkopplung zusätzlich `client_id` und `token` |
| `error` | Ablehnung der Anmeldung |
| `heartbeat_ack` | Serverzeit |
| `state` | vollständiger Schnappschuss mit Revision |
| `result` | Erfolg oder Ablehnung zu einer `request_id` |

## Schnappschuss `state`

- `revision`: monoton steigend; Clients übernehmen nur gleiche oder höhere Revision
- `system_state`: `BEREIT` \| `GESTÖRT` \| `ALARM`
- `server_time`: UTC
- `roster[]`: Raum, Rolle, Pflicht, `client_id`, Präsenz, `last_seen`, `ui_ready`, `audio_ready`
- `required_present` / `required_total`
- `active[]`: ID, Ursprung, Raum, erzeugt, Bestätigungsliste, `delivered_by`, `seen_count`, `present_count`, `seen_rooms`, `missing_delivery`

Zustellquote: `gesehen seen_count/present_count` zählt verbundene Arbeitsplätze mit Präsenz `PRESENT` oder `STALE`. Ein Client sendet `delivered`, nachdem die Alarmlage sichtbar ist und der eigene Alarmton gestartet wurde.

## Sollbestand und Registrierung

Der Sollbestand steht in der Serverkonfiguration. Jeder Eintrag hat Raumname, Rolle `arbeitsplatz` oder `empfang` und Pflichtkennzeichen.

1. Erstkopplung nur mit zeitlich begrenztem, einmaligem Code für genau diesen Raum.
2. Der Server vergibt `client_id` und Token, speichert nur den Token-Hash, bindet den Client an den Soll-Eintrag.
3. Wiederanmeldung nur mit ID und Token. Der Raumname kommt aus dem Servereintrag.
4. Doppelte Raumnamen und eine zweite gleichzeitige Instanz derselben ID werden abgelehnt.
5. Ein Raum, der schon gekoppelt ist, nimmt keinen zweiten PC auf, bis der Eintrag gelöst wird.

## Präsenz

| Wert | Bedeutung |
| --- | --- |
| `PRESENT` | Sitzung aktiv, Heartbeat innerhalb von `stale_after` |
| `STALE` | Sitzung offen, Heartbeat älter als `stale_after`, Timeout noch nicht erreicht |
| `MISSING` | Pflichtplatz ohne lebende Sitzung oder nach `missing_after` |
| `UNPAIRED` | Pflichtplatz im Sollbestand, noch nie erfolgreich gekoppelt |
| `OPTIONAL_OFF` | optionaler Platz gerade nicht präsent |

Ausgangswerte: Heartbeat alle 2 s, `STALE` nach 6 s, `MISSING` nach 10 s. Ein einzelner ausbleibender Heartbeat innerhalb von `stale_after` lässt den Platz `PRESENT`.

Der Wächter läuft im Dienstprozess, unabhängig von der Statusseite.

## Systemlage

- `ALARM`: mindestens ein aktiver Notruf
- `GESTÖRT`: kein aktiver Notruf, aber mindestens ein Pflichtplatz nicht bereit (`PRESENT` plus UI- und Tonbereitschaft), oder Speicherfehler
- `BEREIT`: kein aktiver Notruf und jeder Pflichtplatz bereit

Ein nie gekoppelter Pflichtplatz bleibt `UNPAIRED` und verhindert `BEREIT`. Nach Dienststart sind gekoppelte Plätze zunächst `MISSING`, bis sie sich neu melden. Optionale Plätze lösen bei Abwesenheit keine Störung aus.

## Alarmregeln

- Zuerst atomar speichern, dann verteilen. Speicherfehler: `result` mit `ok=false`.
- Dieselbe `request_id` wird als bereits verarbeitet bestätigt.
- Pro Ursprung höchstens ein aktiver Alarm. Höchstens 30 aktive Alarme.
- Jeder verbundene Client darf bestätigen. Bestätigung beendet den Alarm nicht. Bestätigungen werden als Liste geführt.
- Quittieren darf der Ursprung. Die Rolle `empfang` darf quittieren, wenn der Ursprung `MISSING` oder `UNPAIRED` ist, oder mit `takeover=true` bewusst übernimmt. Jede Quittierung speichert Raum, Rolle und Zeit.
- Aktive Alarme überleben den Dienstneustart.
