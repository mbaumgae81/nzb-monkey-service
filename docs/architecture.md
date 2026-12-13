# Architecture

![NZB Monkey Service architecture](architecture.svg)

The SVG is the primary readable overview. [`architecture.puml`](architecture.puml) is the editable UML source and is designed to be rendered locally (not through a public PlantUML service).

## Runtime boundaries

- A complete `nzblnk://` link begins in the browser. The NZBDonkey extension has three routes: **disabled**, **direct** (the default), and **search-engines-first**.
- In direct and search-engines-first routing, ordinary search engines remain the first browser-side path. A usable result follows the configured browser target. No usable result is an authenticated `POST /api/queue` carrying the full original link.
- Queue acceptance is durable before the extension receives success. The extension must not also download or dispatch a generated NZB in service-managed mode; the service owns SABnzbd delivery.
- The Python service persists queue state and run history in private SQLite data, then a single worker executes the search. The optional **indexer-first** setting is independent from the extension mode: selected indexers are bounded and tried in order before direct NNTP search.
- The local Go binary performs directsearch against NNTP. Only a clean, empty direct scan can make exactly one preceding-day attempt. Abort cancels; timeout, authentication, connection, group, output, and other operational failures are not interpreted as clean empty results.
- A single fresh NZB becomes a durable artifact. SABnzbd submission is confirmed before completion; failed delivery can retry from the artifact while ambiguous acceptance is retained for review.
- The Web UI uses the authenticated API for status, settings, and redacted application logs. Its token store is separate from extension configuration.

## Build versus runtime

`monkey/` (the Go fork) and `libs/` (bundled patched libraries) are **build-time inputs** to the Docker multi-stage build. The resulting local Go binary is a **runtime subprocess** of the Python worker, not a separate network service. This distinction is represented by violet dashed arrows in the SVG.

The extension behavior represented here was inspected against NZBDonkey commit [`82b790ce4c754edbd328569932413911b3b30092`](https://github.com/mbaumgae81/NZBDonkey/commit/82b790ce4c754edbd328569932413911b3b30092). It has separate modes and English/German README material. Re-check extension behavior on upgrades rather than treating this integration boundary as permanent.

## Queue handoff sequence

```mermaid
sequenceDiagram
    participant B as Browser / NZBLNK
    participant E as NZBDonkey extension
    participant N as Normal engines
    participant A as Python API
    participant Q as SQLite queue
    participant W as Worker
    participant I as Optional indexers
    participant G as Go directsearch
    participant S as SABnzbd

    B->>E: open full NZBLNK
    alt disabled
        E->>N: do not intercept
    else direct (default) or search-engines-first
        E->>N: use normal engine route
    end
    alt usable result
        N-->>E: usable NZB
        E-->>B: configured browser target
    else no usable result
        E->>A: POST /api/queue (Bearer, full link)
        A->>Q: durable commit
        A-->>E: accepted
        W->>Q: claim job
        opt indexer-first enabled
            W->>I: selected indexers, sequential and bounded
            I-->>W: hit, or no hit/error/timeout
        end
        W->>G: directsearch if still unresolved
        alt clean empty direct scan
            W->>G: one retry with preceding-day date
        else abort or operational error
            G-->>W: cancelled or failed; no empty fallback
        end
        G-->>W: exactly one generated NZB
        W->>S: submit durable artifact
        S-->>W: confirmed acceptance
        W->>Q: submitted state
    end
```

## Safety boundaries

This documentation intentionally contains no credentials, API token values, internal addresses, or deployment domains. Runtime configuration and persistent queue data remain outside the repository.
