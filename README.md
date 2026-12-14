# NZB Monkey Service

Ein lokaler Docker-Dienst zwischen Browser/NZBDonkey, **NZB Monkey Go** und optional SABnzbd. Er nimmt vollständige NZBLNKs an, führt die Suche serverseitig aus und speichert Queue, Einstellungen, Token und erzeugte NZBs dauerhaft unter `data/`.

> Dieses Projekt ist ein eigenständiger Adapter und keine Originalveröffentlichung von [Tensai75](https://github.com/Tensai75). Die enthaltene Basis von [Tensai75/nzb-monkey-go](https://github.com/Tensai75/nzb-monkey-go) und ihre Lizenz bleiben erhalten.

![Architektur des Dienstes](docs/architecture.svg)

## Schnellstart

**Voraussetzungen:** Git sowie Docker Engine mit dem Compose-Plugin (`docker compose`). Die ausführlich unterstützte Installation für Debian/Ubuntu AMD64 steht in [INSTALLATION.DE.md](INSTALLATION.DE.md).

```sh
git clone https://github.com/mbaumgae81/nzb-monkey-service.git
cd nzb-monkey-service
docker compose up --build -d
```

Der Standard bindet bewusst nur an `127.0.0.1:8080`. Warten, bis der Dienst bereit ist:

```sh
until curl --fail --silent --show-error http://127.0.0.1:8080/healthz; do sleep 2; done
```

Den beim ersten Start erzeugten Adapter-Token **auf dem Docker-Host** auslesen:

```sh
docker compose exec nzb-monkey cat /data/api-token
```

Danach auf dem Docker-Host `http://localhost:8080/` öffnen, den Token einmal eingeben und die NNTP-Daten unter **Konfiguration** speichern. Der Browser speichert einen erfolgreich validierten Token lokal; abmelden entfernt nur diesen Browser-Token, nicht die Serverdaten.

### Zugriff von einem anderen Rechner

Der Dienst ist wegen der Loopback-Bindung nicht direkt aus dem LAN erreichbar. Stattdessen auf dem **Client** einen SSH-Tunnel öffnen und `user@server` durch den eigenen SSH-Benutzer und Server ersetzen:

```sh
ssh -N -L 8080:127.0.0.1:8080 user@server
```

Dann auf diesem Client `http://localhost:8080/` öffnen. Hinweise für eine bewusst abgesicherte LAN- oder Proxy-Installation stehen in [INSTALLATION.DE.md](INSTALLATION.DE.md).

## Erweiterung und Betriebsarten

Die Weboberfläche und die NZBDonkey-Erweiterung haben getrennte Token-Speicher. In der Erweiterung unter **General Settings → NZB-Monkey-Adapter** die Service-URL und den **rohen** Adapter-Token (ohne `Bearer `) eintragen. NNTP-Zugangsdaten und der SABnzbd-Key sind davon getrennt.

- **direct** ist der Standard: vollständige NZBLNKs werden direkt an den Dienst übergeben.
- **search-engines-first** probiert zuerst normale Suchmaschinen; ohne verwertbare NZB wird genau einmal die Server-Queue verwendet.
- Eine Queue-Antwort `202 Accepted` bedeutet nur, dass der Auftrag dauerhaft angenommen wurde — nicht, dass die Suche oder die SABnzbd-Zustellung bereits erfolgreich war. Status und Ergebnis stehen in der Weboberfläche.

Für die Direktsuche muss der NZBLNK mindestens Betreff (`h`), Newsgroup(s) (`g`) und Datum (`d`) enthalten.

## Daten, Updates und Releases

`./data` ist ein persistenter Bind-Mount für Einstellungen, Adapter-Token, SQLite-Queue, erzeugte NZBs und bereinigte Logs. `docker compose down` löscht diese Daten nicht. Vor Updates oder Umzügen sichern; detaillierte Backup-, Update-, Rollback- und Deinstallationsschritte stehen in [INSTALLATION.DE.md](INSTALLATION.DE.md).

Für die Erweiterung eine veröffentlichte Version aus dem [neuesten GitHub-Release](https://github.com/mbaumgae81/NZBDonkey/releases/latest) verwenden. Für die normale Nutzung ist **kein** lokaler npm-Build erforderlich.

## Dokumentation und Tests

- [Vollständige Docker-Installation](INSTALLATION.DE.md)
- [Betrieb und Architektur](SERVICE.md)
- [Architekturdiagramm (SVG)](docs/architecture.svg) · [Quelle (PlantUML)](docs/architecture.puml) · [Ablaufbeschreibung](docs/architecture.md)
- [Indexer-first](INDEXER-FIRST.md) · [Zustellqueue](DELIVERY-QUEUE.md) · [Such-Fallback](SEARCH-FALLBACK.md) · [Suchparameter](SEARCH-PARAMETERS.md) · [Suchzeiten](SEARCH-TIMING.md)
- [Komponentenherkunft](UPSTREAM.md)
- [Historischer Prototyp](docs/HISTORISCHER-PROTOTYP.md) — nicht als aktuelle Anleitung verwenden.

Lokale Tests ohne echte NNTP-Zugangsdaten:

```sh
python3 -m unittest discover -s tests -v
python3 -m py_compile app.py
```

Ein bestandener Testlauf belegt keine echte Usenet-Suche oder SABnzbd-Zustellung; dafür werden eigene Zugangsdaten und ein vollständiger NZBLNK benötigt.
