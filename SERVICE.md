# Betrieb und Architektur

Docker-Service mit NNTP-Direktsuche, privater SQLite-Warteschlange und direkter SABnzbd-Übergabe. `docker compose up --build -d` bindet das Beispiel auf Loopback. Die vorhandene produktive Compose-Datei enthält LAN-Adresse und Reverse-Proxy-Labels, keine Zugangsdaten.

Konfiguration, API-Token, SQLite und Logs liegen unter `data/`, sind vom Git ausgeschlossen und müssen gesichert sowie vertraulich behandelt werden. Token anzeigen: `docker compose exec nzb-monkey cat /data/api-token`. Die Oberfläche merkt ihn pro Browserprofil. NNTP-Passwort und SAB-API-Key sind dateirechtlich geschützt, nicht zusätzlich verschlüsselt.

POST /api/queue verlangt Bearer-Authentifizierung und vollständigen NZBLNK (h,g,d), bestätigt nach dauerhaftem Commit. Ein Worker sucht; doppelte Links werden erkannt. SAB erhält den Titel t (sonst h) und das Passwort p. Optional priority=-2: zunächst pausierte eigene SAB-Aufträge nach abgeschlossenem Stapel freigeben. Maximal 60s/20 Aufträge pro Stapel; keine globale SAB-Pause. Unklare Uploadannahmen werden nicht automatisch wiederholt.

Status, Konfiguration, Logs und Löschen/Wiederholen werden im Web angeboten. Dienstneustart nur bei inaktiven Such-/Übertragungsaufträgen; Docker restart:unless-stopped startet den Prozess wieder. Logs sind bereinigt und rotieren; keine Host-/Docker-Daemonlogs.

`monkey/` enthält NZB Monkey Go Basiscommit 149551416b1c7f87f3a7d456ba33dcaf71072f47 samt Lizenz. Lokale Bibliothekskorrekturen liegen unter `libs/`; keine eingebetteten Submodule. Build und Regressionstests verwenden feste lokale Quellen. Tests: Python unittest discovery, Go test -race mit lokalem NNTP-Testserver. Ein bestandener Mocktest ist keine echte Usenet-Retrievalbestätigung.
