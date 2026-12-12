# Suchzeiten pro Queue-Auftrag

`search_started_at` und `search_finished_at` werden als Unix-Zeitpunkte in SQLite gespeichert. `search_duration_seconds` wird daraus abgeleitet, während einer Suche mit aktueller Zeit als vorläufigem Ende. Die Status-Tabelle zeigt Start und Ende in Browser-Lokalzeit und die Dauer als HH:MM:SS (Stunden auch größer als 24).

Start ist die Entnahme des Auftrags zur Suche, nicht dessen Annahme in der Warteschlange. Ende wird beim Rücksprung aus der Suchfunktion gespeichert, auch bei Fehler oder Timeout. Ein eventuell ausgelöster Vortag-Suchlauf gehört zur gleichen Suchfunktion und ist damit eingeschlossen. Dateisicherung und SABnzbd-Übertragung/-Wartezeit liegen nach dem Suchende und verlängern die Suchdauer nicht.

Alte Aufträge ohne gemessene Zeiten zeigen einen Strich; es werden keine historischen Startzeiten aus created_at/updated_at erfunden. Abgeschlossene Zeitmessungen überleben einen Neustart. Bei manueller neuer Suche oder unterbrochener Suche nach Containerneustart werden die Zeitfelder zurückgesetzt: sie beziehen sich auf den aktuellen vollständigen Suchversuch, nicht auf die Summe früherer abgebrochener Versuche. Kein vorgetäuschtes Ende für einen abrupt abgebrochenen Prozess.
