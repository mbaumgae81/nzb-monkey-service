# NZB Monkey Service

Aktuelle Betriebsdokumentation: [SERVICE.md](SERVICE.md). Die nachfolgende ursprüngliche Adapterbeschreibung ist historisch; Queue, SABnzbd und persistente Logs wurden inzwischen ergänzt.

Kleiner, deutschsprachiger HTTP-Adapter für [Tensai75/nzb-monkey-go](https://github.com/Tensai75/nzb-monkey-go), gebaut aus dem fest gepinnten Upstream-Commit `149551416b1c7f87f3a7d456ba33dcaf71072f47`.

## Betrieb

```sh
docker compose up --build -d
# Token ist absichtlich nicht im Log; auf dem Docker-Host lesen:
docker compose exec nzb-monkey cat /data/api-token
authority='Bearer <TOKEN>'
```

Danach `http://127.0.0.1:8080/` öffnen, Token eingeben und NNTP-Zugang einrichten. Der Token bleibt nur im Browser-Formularspeicher und wird nicht in Local Storage geschrieben. Alternativ kann der Betreiber beim Start ein starkes `API_TOKEN` als Compose-Umgebungsvariable setzen; dieser wird nicht auf die Platte geschrieben.

`GET /healthz` ist absichtlich nicht authentifiziert und meldet nur `{"status":"ok"}`. Alle `/api/*`-Endpunkte verlangen `Authorization: Bearer <TOKEN>`.

## Verhalten und Grenzen

- Akzeptiert nur vollständige `nzblnk://`-Links und prüft `h`, `g` und `d`; `d` ist `TT.MM.JJJJ` oder zehnstelliger Unix-Zeitstempel. NZB Monkey Go benötigt `g` und `d` für Directsearch.
- Schreibt eine temporäre, private Monkey-Konfiguration, in der **nur** `directsearch = 1` aktiviert ist. `nzbindex`, `nzbking`, `binsearch` und `easynews` sind 0.
- Speichert die erzeugte NZB ausschließlich unter `data/output/`; es gibt keinen Download-Client und keinen externen Indexer.
- NNTP-Zugangsdaten stehen in `data/settings.json` mit Modus `0600`; die API liefert niemals das Passwort zurück. `api-token`, Monkey-Konfiguration und Such-Ausgaben sind ebenfalls nicht gruppen-/weltlesbar. Der Entry-Point korrigiert Eigentümer und Berechtigung des bind-gemounteten `./data` vor dem nichtprivilegierten Serverstart.
- Höchstens eine Suche gleichzeitig, maximal 900 Sekunden. Der Aufruf verwendet eine Argumentliste (`subprocess.run`, kein Shell), Standardausgabe/-fehler werden verworfen und der pro-Suche-Temporärordner wird bereinigt.
- Der Container bindet im Beispiel nur Loopback. Für Zugriff durch ein Reverse Proxy gezielt dessen Netz/Authentifizierung konfigurieren.

## API

```sh
curl -H "Authorization: Bearer $TOKEN" http://127.0.0.1:8080/api/settings
curl -X POST -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"host":"news.example","port":563,"ssl":true,"username":"me","password":"secret","connections":2}' \
  http://127.0.0.1:8080/api/settings
curl -X POST -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"nzblnk":"nzblnk://?h=Example&g=alt.binaries.example&d=01.01.2024"}' \
  http://127.0.0.1:8080/api/search
```

Keine echten NNTP-Zugangsdaten sind enthalten. Ein echter Search-Test erfordert Zugangsdaten und einen bekannten vollständigen NZBLNK.

## Tests

```sh
python3 -m unittest discover -s tests -v
python3 -m py_compile app.py
```

Die automatisierten Tests sind lokale Unit-Tests ohne NNTP. Sie prüfen Link-Validierung, `0600`-Persistenz, Passwort-Nicht-Rückgabe, directsearch-only-Konfiguration und Bearer-Auth.

## NZBDonkey-Kompatibilität

Untersucht wurde NZBDonkey Upstream `301ccfecf9dff5956d632f790c2c723d2bcd4768`. Eine eigene Suchmaschine ist möglich: Der Typ `defaultEngine` nimmt `searchURL`, `responseType`, `searchPattern`, `searchGroup` und `downloadURL` entgegen. Das ist aber ein Indexer-HTTP-Adapter: `src/services/searchengines/defaultEngine/functions.ts` sucht nach Header und erwartet anschließend eine NZB-Download-URL. Es kann nicht `nzblnk` mit Gruppen/Datum an diesen Dienst senden und nicht eine asynchrone Directsearch-NZB-Antwort verarbeiten. Daher ist eine direkte NZBDonkey-Engine mit diesem Adapter **nicht** als konfigurierte Integration ausgeliefert. Eine Browser-Erweiterung müsste stattdessen den NZBLNK selbst per HTTP an `/api/search` senden oder NZBDonkey müsste um einen neuen Engine-Typ erweitert werden.
