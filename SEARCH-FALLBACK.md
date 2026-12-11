# Einmalige Vortag-Suche

Jede neue oder manuell neu gestartete Suche beginnt mit dem unveränderten NZBLNK und dem konfigurierten Zeitfenster (12 Stunden rückwärts/vorwärts, bei Datum ohne Uhrzeit zusätzlich der ganze Tag).

Beendet Monkey einen regulären direkten Scan ohne NZB und ohne Gruppenfehler, liefert die lokale Go-Version Exit-Code 4. Nur dann startet der Adapter genau einen zweiten Lauf mit `d` einen Tag früher. Bei Kalenderdatum wird ein Kalendertag abgezogen, bei Unix-Zeitstempel 86400 Sekunden. Das bisherige Zeitfenster wird verschoben, nicht vergrößert; bei reinen Datumsangaben können sich beide Fenster überlappen.

Alle anderen NZBLNK-Parameter bleiben in ihrer ursprünglichen Kodierung erhalten, insbesondere Header, Gruppen, Titel und Extraktionspasswort. Die Queue behält den ursprünglichen Link und dessen Deduplizierungsschlüssel; der Fallback erzeugt keinen weiteren Queue-Eintrag. Logs melden den Vortag-Versuch ohne Link oder Passwort.

Kein Fallback bei Verbindungs-/Authentifizierungsfehlern, Gruppenfehlern, Panic, Zeitüberschreitung, fehlender Ausgabedatei trotz Exit-Code 0 oder mehrdeutigen Ausgabedateien. Bleibt auch der Vortag ohne Ergebnis, endet der Auftrag als fehlgeschlagen. Es gibt keine endlose tagweise Rückwärtssuche und keinen zeitgesteuerten erneuten Suchlauf.

Das Suchzeitlimit von 12 Stunden gilt je Lauf; zwei vollständige Läufe können damit zusammen bis zu 24 Stunden dauern. Ein Containerneustart während der Suche beginnt den Queue-Auftrag wieder am ursprünglichen Datum; der Zwischenfortschritt wird nicht wiederaufgenommen.

Die Zwei-Stunden-Nachsende-Queue für fertige NZBs bleibt unabhängig davon unverändert. Tests decken Datum-/Jahres-/Schaltjahrgrenzen, Metadaten-Erhalt, genau zwei leere Versuche, Erfolg ohne zweiten Versuch und Fehler ohne Datumsverschiebung ab. Der Container-Build prüft weiterhin die NNTP-Race-Regressionen.
