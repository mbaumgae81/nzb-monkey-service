# Docker-Installation (Debian/Ubuntu, AMD64)

Diese Anleitung installiert **NZB Monkey Service** als lokalen Python-/Docker-Adapter. Sie ist für einen **AMD64-Host mit Debian 12/13 oder Ubuntu 24.04** getestet und beschreibt keine andere Plattform.

- **Standardzugriff:** nur vom Docker-Host über `http://127.0.0.1:8080/`.
- **Keine Zugangsdaten in diese Anleitung kopieren:** NNTP-, SABnzbd- und Adapter-Token bleiben auf dem Host bzw. im Browser.
- **Kein echter Usenet-Abruf wird ohne eigene NNTP-Zugangsdaten getestet.** Build, Start, Health, Authentifizierung und Persistenz sind separat prüfbar.

## 1. Voraussetzungen

Benötigt werden eine Shell mit `sudo`, Internetzugang für Docker- und GitHub-Downloads sowie ein AMD64-System mit Debian 12/13 oder Ubuntu 24.04. Nicht als Root arbeiten, außer dort, wo `sudo` steht.

### Docker Engine installieren

Wähle **genau einen** Block für die Distribution. Die Befehle folgen der offiziellen Docker-Engine-Dokumentation: [Debian](https://docs.docker.com/engine/install/debian/) bzw. [Ubuntu](https://docs.docker.com/engine/install/ubuntu/).

**Debian 12/13:**

```sh
sudo apt-get update
sudo apt-get install -y ca-certificates curl git
sudo install -m 0755 -d /etc/apt/keyrings
sudo curl -fsSL https://download.docker.com/linux/debian/gpg -o /etc/apt/keyrings/docker.asc
sudo chmod a+r /etc/apt/keyrings/docker.asc
printf '%s\n' \
  "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/debian $(. /etc/os-release && echo "$VERSION_CODENAME") stable" | \
  sudo tee /etc/apt/sources.list.d/docker.list > /dev/null
sudo apt-get update
sudo apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
```

**Ubuntu 24.04:**

```sh
sudo apt-get update
sudo apt-get install -y ca-certificates curl git
sudo install -m 0755 -d /etc/apt/keyrings
sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
sudo chmod a+r /etc/apt/keyrings/docker.asc
printf '%s\n' \
  "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo "$VERSION_CODENAME") stable" | \
  sudo tee /etc/apt/sources.list.d/docker.list > /dev/null
sudo apt-get update
sudo apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
```

Optional, damit Docker anschließend ohne `sudo` verwendet werden kann (danach ab- und wieder anmelden):

```sh
sudo usermod -aG docker "$USER"
```

Prüfen:

```sh
docker --version
docker compose version
```

## 2. Quellcode holen und starten

```sh
git clone https://github.com/mbaumgae81/nzb-monkey-service.git
cd nzb-monkey-service
docker compose up --build -d
```

Der Standard in `compose.yaml` bindet absichtlich `127.0.0.1:8080:8080`; der Dienst ist damit nicht aus dem LAN erreichbar.

Start und Health prüfen:

```sh
docker compose ps
until curl --fail --silent --show-error http://127.0.0.1:8080/healthz; do sleep 2; done
```

Erwartete Health-Antwort:

```json
{"status":"ok"}
```

Den beim ersten Start erzeugten Adapter-Token **nur auf dem Docker-Host** auslesen:

```sh
docker compose exec nzb-monkey cat /data/api-token
```

Er wird absichtlich weder im Containerlog noch in dieser Dokumentation ausgegeben.

## 3. Weboberfläche und Token

1. Auf dem Docker-Host `http://127.0.0.1:8080/` öffnen.
2. Den eben ausgelesenen **Adapter-Token** einfügen und verbinden.
3. Unter **Konfiguration** die NNTP-Daten speichern: Host, Port, TLS, Benutzername, Passwort und Verbindungen.
4. Seite neu laden: Der erfolgreich validierte Adapter-Token wird pro Origin im Browser-`localStorage` gespeichert und die Einstellungen werden danach wieder geladen.
5. Auf gemeinsam genutzten Geräten abmelden. Das entfernt nur den Browser-Token; Server-Einstellungen bleiben erhalten.

Der Adapter-Token ist nicht der NNTP-Login und nicht der SABnzbd-API-Key. Eine `401 Unauthorized` beim Speichern betrifft die Adapter-Authentifizierung, nicht automatisch die NNTP-Zugangsdaten.

API-Authentifizierung ohne Token-Ausgabe testen (Token in die eigene Shell einsetzen, nicht in Shell-Historien oder Tickets):

```sh
read -r -s TOKEN
printf '\n'
curl --fail --silent --show-error \
  -H "Authorization: Bearer $TOKEN" \
  http://127.0.0.1:8080/api/settings
unset TOKEN
```

`/healthz` ist absichtlich nicht authentifiziert. Alle `/api/*`-Endpunkte benötigen `Authorization: Bearer <Adapter-Token>`.

## 4. Zugriff von einem anderen Rechner

### Empfohlen: SSH-Tunnel

Der Server bleibt auf Loopback gebunden. Auf dem Client ausführen und `<docker-host>` durch den Namen oder die IP des Docker-Hosts ersetzen:

```sh
ssh -N -L 8080:127.0.0.1:8080 <benutzer>@<docker-host>
```

Dann auf dem Client `http://127.0.0.1:8080/` öffnen. Den Tunnel bei Nichtgebrauch beenden.

### LAN-Bindung (nur bewusst und abgesichert)

Für einen bewussten LAN-Betrieb `compose.yaml` nicht unkontrolliert öffentlich machen. Eine lokale Override-Datei anlegen:

```sh
cat > compose.lan.yaml <<'EOF'
services:
  nzb-monkey:
    ports:
      - "0.0.0.0:8080:8080"
EOF
docker compose -f compose.yaml -f compose.lan.yaml up --build -d
```

Damit ist die Oberfläche mitsamt Token-Eingabe im erreichbaren Netz verfügbar. Setze davor mindestens Firewall-Regeln für vertrauenswürdige Quellnetze; für Zugriff außerhalb eines vertrauenswürdigen LANs einen HTTPS-Reverse-Proxy mit Zugriffsschutz einsetzen. Den Port nicht direkt ins Internet weiterleiten. Die konkrete Proxy-/Firewall-Konfiguration hängt von der eigenen Infrastruktur ab und ist nicht Teil dieser Anleitung.

## 5. NZBDonkey-Erweiterung: getrennte Konfiguration

Die Browser-Erweiterung und die Weboberfläche teilen keinen Token-Speicher. Der in der Weboberfläche gespeicherte Token wird **nicht** automatisch von NZBDonkey übernommen.

### Erweiterung aus dem Fork bauen (Chrome oder Brave)

Die Installation baut die Erweiterung lokal; sie installiert keinen Produktionsbrowser.

```sh
git clone https://github.com/mbaumgae81/NZBDonkey.git
cd NZBDonkey
npm ci
npm run compile
npm run build
```

WXT erzeugt für Chromium die entpackte Erweiterung unter `.output/chrome-mv3/`. Dort muss `manifest.json` liegen:

```sh
test -f .output/chrome-mv3/manifest.json
```

In Chrome `chrome://extensions` bzw. in Brave `brave://extensions` öffnen, **Entwicklermodus** aktivieren, **Entpackte Erweiterung laden** wählen und den Ordner `.output/chrome-mv3/` auswählen — nicht die ZIP-Datei und nicht die einzelne `manifest.json`.

Bei einem Update Dateien im gleichen Ordner ersetzen und die vorhandene Erweiterung neu laden; nicht entfernen, damit ihre lokale Konfiguration erhalten bleibt. Eine parallel aktive Original-Erweiterung deaktivieren, damit Links nicht doppelt verarbeitet werden.

### Adapter in NZBDonkey einrichten

In NZBDonkey **General Settings → NZB-Monkey-Adapter** öffnen und dort Basis-URL und **rohen Adapter-Token ohne `Bearer `-Präfix** eintragen. SABnzbd verwendet dagegen seinen eigenen Key und wird bei den Download-Zielen konfiguriert.

Modi:

- **direct** ist der Standard: vollständige `nzblnk://`-Links gehen direkt an den Adapter.
- **search-engines-first**: eine normale Suchmaschine wird zuerst versucht. Gibt sie keine verwendbare NZB zurück oder scheitert sie gewöhnlich, wird genau einmal der vollständige Link an die Server-Queue übergeben. Bei Abbruch gibt es keinen Fallback.
- Sobald die Server-Queue akzeptiert, endet die Browser-Verarbeitung. Kein zusätzlicher Browser-Download und kein zweiter SABnzbd-Upload.

Für die NNTP-Direktsuche muss ein vollständiger NZBLNK mindestens Header/Betreff (`h`), Newsgroup(s) (`g`) und Datum (`d`) enthalten. Der Adapter kann keine fehlenden Gruppen oder Daten aus einem bloßen Suchbegriff erfinden.

## 6. Daten, Backup und Wiederherstellung

Der Bind-Mount `./data:/data` enthält Konfiguration, Adapter-Token, SQLite-Queue, erzeugte NZBs und rotierende bereinigte Anwendungslogs. Die Dateien enthalten Geheimnisse oder Suchdaten und gehören nicht in Git.

Vor Update oder Umzug den gestoppten Dienst sichern:

```sh
docker compose down
mkdir -p ../nzb-monkey-backup
tar -C . -czf ../nzb-monkey-backup/data-$(date +%F-%H%M%S).tgz data
docker compose up -d
```

Wiederherstellung in einem frischen oder vorhandenen Checkout: Dienst stoppen, den vorhandenen `data/`-Ordner durch das gesicherte Verzeichnis ersetzen, dann starten. Vorher die Sicherung in einen temporären Ordner entpacken und Berechtigungen nicht lockern:

```sh
docker compose down
mv data data.before-restore
tar -xzf ../nzb-monkey-backup/data-YYYY-MM-DD-HHMMSS.tgz
# kontrollieren, dass ./data wieder existiert
docker compose up -d
```

## 7. Update und Rollback

Keine Updates während einer laufenden Suche oder einer aktiven SABnzbd-Übergabe erzwingen. In der Weboberfläche zunächst den Job-Status prüfen; laufende/übertragende Aufträge beenden lassen oder bewusst warten.

```sh
git fetch origin
git pull --ff-only origin main
docker compose build
docker compose up -d
curl --fail --silent --show-error http://127.0.0.1:8080/healthz
```

Vor einem Update den aktuell funktionierenden Commit notieren und ein Backup gemäß Abschnitt 6 anlegen:

```sh
git rev-parse HEAD
```

Rollback auf diesen Commit:

```sh
git checkout <bekannter-commit>
docker compose up --build -d
curl --fail --silent --show-error http://127.0.0.1:8080/healthz
```

## 8. Deinstallation

Standardmäßig werden keine Daten gelöscht:

```sh
docker compose down
```

Erst nach eigener Sicherung und bewusster Entscheidung Daten löschen:

```sh
rm -rf data
```

## 9. Fehlersuche

| Symptom | Prüfung / Behebung |
| --- | --- |
| Seite nicht erreichbar | `docker compose ps`, danach `curl http://127.0.0.1:8080/healthz`; bei Fernzugriff SSH-Tunnel oder bewusst konfigurierte LAN-Bindung prüfen. |
| `401 Unauthorized` | In der Weboberfläche bzw. Erweiterung den **Adapter-Token** prüfen. Web-UI- und Erweiterungs-Token-Speicher sind getrennt. Kein NNTP-Passwort als Ersatz eingeben. |
| Token nach Reload nicht vorhanden | Browser-`localStorage` kann gelöscht oder blockiert sein; Token erneut verbinden. Auf Shared Devices bewusst abmelden. |
| NNTP-Formular leer | Erst Adapter-Token verbinden. Unauthentifizierte Felder beweisen nicht, dass die Server-Einstellungen verloren sind. |
| Suche startet nicht | Vollständigen NZBLNK mit `h`, `g`, `d` verwenden und NNTP-Konfiguration prüfen. Ein echter Abruf erfordert eigene Provider-Zugangsdaten. |
| Erweiterung kann nicht verbinden | URL/Scheme/Port prüfen (HTTP vs. HTTPS), den rohen Adapter-Token ohne `Bearer ` verwenden und Browser-Erweiterungsrechte/Netzweg prüfen. |
| Docker-Kommandos ohne Berechtigung | Mit `sudo docker ...` starten oder nach `sudo usermod -aG docker "$USER"` neu anmelden. |

## Urheber, Komponenten und Lizenzen

Dieses Repository ist ein **eigenständiger Python-Docker-Adapter und eine Integrationsarbeit**. Es ist nicht das Originalprojekt von Tensai75 und behauptet keine Urheberschaft an den eingebundenen Upstream-Komponenten.

- **Originalanwendung `nzb-monkey-go`:** [Tensai75/nzb-monkey-go](https://github.com/Tensai75/nzb-monkey-go), im Build als `monkey/` aus Commit `149551416b1c7f87f3a7d456ba33dcaf71072f47`; die mitgelieferte [`monkey/LICENSE`](monkey/LICENSE) nennt Copyright © 2023 Tensai und die MIT-Lizenz.
- **Originalanwendung/Browser-Erweiterung `NZBDonkey`:** [Tensai75/NZBDonkey](https://github.com/Tensai75/NZBDonkey). Der hier verlinkte Fork `mbaumgae81/NZBDonkey` enthält die Adapter-Integration; er ersetzt die Urheberschaft des Originalprojekts nicht. Lizenz und Hinweise stehen im jeweiligen Erweiterungsrepository.
- **NNTP-Bibliothek:** eingebunden als `libs/nntp`, Upstream `github.com/Tensai75/nntp` v0.1.5, Commit `72813847e87fe715db79680a7de7f37847a79f25`; [`libs/nntp/LICENSE`](libs/nntp/LICENSE) nennt die nntp-go-Autoren und die dortigen BSD-artigen Bedingungen.
- **NNTP-Pool:** eingebunden als `libs/nntpPool`, Upstream `github.com/Tensai75/nntpPool` v0.1.3, Commit `5df6e0158ad60a41e88dbb8311636b6ef1f0cb0f`; [`libs/nntpPool/LICENSE`](libs/nntpPool/LICENSE) nennt Copyright © 2023 Tensai und die MIT-Lizenz.

Die vollständigen, jeweils maßgeblichen Lizenztexte bleiben in den genannten Quellverzeichnissen. Weitere Herkunft und lokale technische Änderungen dokumentiert [UPSTREAM.md](UPSTREAM.md). Architektur und Abgrenzung von Browser, Adapter, Queue, Go-Binary und SABnzbd: [docs/architecture.svg](docs/architecture.svg), editierbare Quelle [docs/architecture.puml](docs/architecture.puml) und [docs/architecture.md](docs/architecture.md).
