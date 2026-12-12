# Build only reviewed local sources and regression-test patched dependencies.
FROM golang:1.25.0-bookworm AS build
COPY libs /src/libs
COPY monkey /src/monkey
RUN cd /src/libs/nntp && go test -race -count=10 -run '^TestAbort' ./... \
 && cd /src/libs/nntpPool && go test -race -count=10 ./... \
 && cd /src/monkey && CGO_ENABLED=0 go build -trimpath -ldflags='-s -w -X main.appVersion=local-indexer-first-fix1' -o /out/nzb-monkey-go .
FROM python:3.14.0-slim-bookworm
RUN useradd --system --uid 10001 --create-home app
COPY --from=build /out/nzb-monkey-go /usr/local/bin/nzb-monkey-go
COPY indexer_first.py indexer_ui.py parameter_snapshot.py search_fallback.py app.py diagnostics.py progress.py jobs.py queue_store.py sab.py queue_ui.py dashboard_ui.py service_logs.py logs_ui.py /app/
COPY entrypoint.sh /usr/local/bin/entrypoint
RUN chmod 755 /usr/local/bin/entrypoint && mkdir /data && chown app:app /app /data && chmod 700 /data
ENV DATA_DIR=/data PORT=8080 PYTHONDONTWRITEBYTECODE=1
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 CMD python3 -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/healthz', timeout=2)"
ENTRYPOINT ["/usr/local/bin/entrypoint"]
