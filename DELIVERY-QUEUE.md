# Dauerhafte SABnzbd-Nachsende-Queue

Erfolgreiche Suchen erhalten eine eigene NZB-Datei (`queue-<job-id>.nzb`, Modus 0600) im persistenten Verzeichnis `data/delivery/`. Die Datei wird vor dem Datenbankeintrag auf den Datenträger synchronisiert; weitere Suchen dürfen sie nicht überschreiben. SQLite speichert Status, nächsten Prüfzeitpunkt und Anzahl der Übergabeprüfungen.

- `delivery_pending`: NZB vorhanden, Übergabe ausstehend. Ein separater Worker arbeitet auch während langer NNTP-Suchen.
- `delivery_check`: lesende SABnzbd-Verfügbarkeitsprüfung. Nach Neustart sicher wieder `delivery_pending`.
- `submitting`: Upload gestartet. Nach unterbrochener/unklarer Bestätigung `needs_review`, niemals automatisch erneut hochladen.
- `submitted`: Bestätigung mit SABnzbd-Auftrags-IDs vorhanden.

Vor einem Upload wird SABnzbd über `mode=version` geprüft. Scheitert diese Prüfung oder lehnt SABnzbd den Upload ausdrücklich mit `status=false` ab, bleibt die NZB gespeichert. Die nächste Prüfung erfolgt frühestens 7200 Sekunden später; ein Neustart setzt den Termin nicht zurück. Im Statusbereich erscheinen Nachsende-Anzahl, nächster Prüfzeitpunkt und Versuche. „Jetzt erneut senden“ zieht die nächste Prüfung vor, ohne erneut NNTP zu durchsuchen.

Geht die Verbindung während eines POST verloren, könnte SABnzbd den Upload bereits angenommen haben. Solche Einträge bleiben mit ihrer NZB als `needs_review` erhalten und benötigen eine Prüfung in SABnzbd. Auch ältere unklare Übergaben werden nicht automatisch neu hochgeladen.

Im Modus „Erst suchen“ werden ausschließlich eigene SABnzbd-Aufträge pausiert hinzugefügt. Nach Abschluss der Suchen im jeweiligen Batch werden bestätigte eigene IDs freigegeben. Ausstehende Offline-Übergaben halten den Batch bis zur bestätigten Übergabe zurück; erst danach werden dessen bestätigte eigene IDs gemeinsam freigegeben. Fehlgeschlagene Suchen und unklare Annahmen bleiben terminale Ausnahmen, damit ein Batch nicht unbegrenzt auf einen nicht automatisch lösbaren Fehler wartet. Fremde pausierte Aufträge werden nie global fortgesetzt.

Die Queue löscht keine generierten NZBs automatisch. „Eintrag löschen“ entfernt die Queue-Zuordnung, nicht die Datei oder einen SABnzbd-Auftrag. Einstellungen und Zugangsdaten bleiben unverändert. Ein Containerwechsel darf keine laufende Suche/Übergabe unterbrechen.

Tests verwenden getrennte temporäre Datenbanken, einen lokalen Fake-SABnzbd-HTTP-Server sowie Parallelitäts-/Neustarttests. Es werden keine Test-NZBs an den produktiven SABnzbd-Server gesendet.
