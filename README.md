<p align="center">
  <img src="docs/assets/alex-mark.svg" width="64" height="64" alt="ALEX aperture mark">
</p>

<h1 align="center">ALEX</h1>

<p align="center"><strong>An AI research workspace for asking better questions and tracing answers to their sources.</strong></p>

[![CI on improvment](https://github.com/ankesh15/Alex/actions/workflows/ci.yml/badge.svg?branch=improvment)](https://github.com/ankesh15/Alex/actions/workflows/ci.yml)
![React 18](https://img.shields.io/badge/React-18-61DAFB?logo=react&logoColor=black)
![Python 3.11](https://img.shields.io/badge/Python-3.11-3776AB?logo=python&logoColor=white)
![PostgreSQL with pgvector](https://img.shields.io/badge/PostgreSQL-pgvector-4169E1?logo=postgresql&logoColor=white)

[Hosted preview](https://alex-tau-woad.vercel.app/) · [Getting started](#getting-started) · [Showcase](#showcase) · [Architecture](#architecture) · [Configuration](#configuration) · [API](#api-reference) · [Testing](#testing) · [Deployment](#deployment)

## Overview

ALEX brings document search, follow-up questions, and research reports into the same workspace. Upload source material, ask a question across a collection or within a single file, and inspect the evidence beside the answer. Return to the same conversation later with its documents and sources intact.

Use **General Chat** for open-ended conversation, **Document Research** for questions grounded in uploaded material, and **Deep Research** for objectives that need several searches and a written report. A workspace keeps conversations, their documents, notes, and reports together, so the evidence stays accessible after the chat ends.

[Research architecture](docs/phase3-research.md) · [Production operations guide](docs/production.md) · [Contributing guide](CONTRIBUTING.md)

## Features

| Area | What ALEX supports |
| --- | --- |
| AI conversations | Persistent, searchable conversations with bounded, scope-specific memory. Stream answers, stop generation, retry interruptions, or regenerate the latest saved answer. |
| Advanced RAG | Structure-aware chunks preserve headings, sections, and PDF pages. Contextual query rewriting resolves follow-ups, asks for clarification when needed, and falls back to the original question if rewriting fails. |
| Hybrid search and reranking | pgvector cosine distance and weighted PostgreSQL full-text search combine through Reciprocal Rank Fusion. Metadata filters, deduplication, an evidence budget, and an optional local cross-encoder refine the results. |
| Agentic research | Deep Research plans subquestions, retrieves evidence, reviews gaps and possible conflicts, and runs bounded follow-up searches. A timeline displays stages and retrieved passage counts. |
| Web research | An opt-in Brave Search integration can add public webpages to Deep Research. Sources retain their URL, title, and retrieval date. The run can continue with documents if web search fails. |
| Documents | Upload PDF, DOCX, and UTF-8 TXT by drag and drop. Search and filter the library, preview files, monitor background progress, retry failures, and re-index against the original file. |
| Interactive citations | Open numbered source references to inspect excerpts, document metadata, and rendered PDF pages. Text-layer coordinates enable highlights where available. |
| Research workspaces | Create, rename, or delete private workspaces. Manage their conversations, indexed documents, notes, and reports. |
| Reports | Save cited Deep Research reports with an executive summary, key findings, evidence and limitations, conclusions, and references. Preview or export them as Markdown and PDF. |
| Authentication and security | Revocable HttpOnly cookie sessions, scrypt passwords, CSRF tokens, an explicit origin allowlist, rate limits, and owner-scoped resource lookups. |
| Interface | Responsive navigation and sources panels, light and dark themes, Markdown, equations, tables, syntax-highlighted code, copy actions, and device-local feedback. Press **Ctrl/⌘+K** to focus conversation search. |

## Showcase

![Deep Research showing a completed research timeline and a report with inline source references](docs/assets/research.png)

<details>
<summary>Landing page, chat, document library, and workspace dashboard</summary>

**Landing page**

![ALEX landing page with an introduction and entry points for signing in and creating an account](docs/assets/landing.png)

**Chat**

![The ALEX chat workspace with its conversation sidebar, research prompts, and composer](docs/assets/chat.png)

**Document library**

![Document library showing two indexed sample files with search, status filtering, and file actions](docs/assets/documents.png)

**Workspace dashboard**

![Research workspace dashboard showing sample documents, a saved note, and report export actions](docs/assets/workspaces.png)

</details>

The screenshots show the current application running with synthetic documents and a local model fixture. The hosted preview serves an earlier frontend build. Use the local setup below to try the version shown here. [Hosted preview](https://alex-tau-woad.vercel.app/)

## Getting started

### Prerequisites

- Git, **Node.js 22** with npm, and **Python 3.11** if running the backend directly.
- **Docker Compose 2.24+** for the bundled database or backend, or an existing PostgreSQL 16 instance with pgvector.
- A Gemini API key or access to a trusted Chat Completions-compatible endpoint for live generation. Web search is optional. [Google AI Studio](https://aistudio.google.com/)

### 1. Clone and configure ALEX

```bash
git clone --branch improvment https://github.com/ankesh15/Alex.git
cd Alex
cp .env.example .env
```

Edit the root `.env` and set `GOOGLE_API_KEY` for Gemini. For another model endpoint, set `LLM_PROVIDER=compatible`, `COMPATIBLE_LLM_URL`, and `COMPATIBLE_LLM_MODEL`. Keep `.env` private. The template database URL matches the disposable local Compose credentials.

### 2. Start the database and API

Choose one backend setup. Run these commands from the repository root.

**Run the API in a Python virtual environment**

```bash
docker compose up -d --wait postgres
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.lock
python -m app.core.migrate
python -m uvicorn app.api.main:app --host 127.0.0.1 --port 8000 --reload
```

On Windows PowerShell, activate the environment using `.\.venv\Scripts\Activate.ps1`. If you already have PostgreSQL, skip the Docker command and set `DATABASE_URL` to your database. The migration command enables or uses the `vector` extension and prepares the schema. On managed PostgreSQL, have an administrator enable pgvector if the migration role cannot create extensions. The API runs the ingestion worker by default in this setup.

**Run the backend in Docker Compose**

```bash
docker compose up --build -d --wait --wait-timeout 180
docker compose ps
```

Compose starts PostgreSQL, applies migrations once, and starts separate API and worker containers. The API listens on local port 8000 by default. A compatible model endpoint must be reachable from inside the API container. Use `docker compose logs -f web worker` to inspect startup and indexing. Use `docker compose down` to stop the stack while keeping its named volumes. [Compose configuration](docker-compose.yml)

### 3. Start the frontend

Open a second terminal from the repository root.

```bash
cd frontend
npm ci
cp .env.example .env
npm run dev
```

Open [ALEX at localhost:5173](http://localhost:5173) and create an account. The empty `VITE_API_URL` uses Vite’s same-origin `/api` proxy to port 8000. If you change the API port, set `ALEX_VITE_PROXY_TARGET` before starting Vite. Use the same hostname consistently for the browser and configured origins.

The first indexing request can download the FastEmbed model. Once a document is **Ready**, select it in **Documents** or switch the composer to **Document Research**. To save a report, create a workspace under **Workspaces** and open **Research**.

| Local endpoint | What to check |
| --- | --- |
| [Swagger UI](http://localhost:8000/docs) | Development API schemas and examples |
| [Liveness](http://localhost:8000/health) | The API process answers HTTP requests |
| [Readiness](http://localhost:8000/ready) | PostgreSQL and writable document storage are available |

## Architecture

### System overview

```mermaid
flowchart TD
    Browser["React workspace"]
    API["FastAPI routes and ownership checks"]
    Graph["LangGraph supervisor and RAG"]
    Worker["Document ingestion worker"]
    DB[("PostgreSQL + pgvector")]
    Files[("Persistent document volume")]
    Browser -->|"JSON, uploads, and streamed chat"| API
    API --> Graph
    API -->|"Sessions, workspace records, and jobs"| DB
    API -->|"Original uploads and PDF rendering"| Files
    Worker -->|"Claim jobs and write indexes"| DB
    Worker -->|"Read uploaded files"| Files
    Graph -->|"Read scoped memory and evidence"| DB
```

### Browser and API communication

```mermaid
sequenceDiagram
    participant UI as React client
    participant API as FastAPI
    participant DB as PostgreSQL
    UI->>API: Sign in
    API->>DB: Create revocable session
    API-->>UI: HttpOnly cookie and CSRF token
    UI->>API: POST chat stream with cookie, CSRF, and revision
    API->>DB: Check owner, revision, and retry receipt
    API-->>UI: start
    alt General Chat or Document Research
        API-->>UI: Progressive delta events
    else Deep Research
        API-->>UI: Research progress events
    end
    API->>DB: Commit complete turn and request receipt
    opt Deep Research
        API-->>UI: Final validated report
    end
    API-->>UI: done with stored messages and revision
```

Stop aborts the client request and cancels active asynchronous generation. An already-running local computation or database commit can finish. Retry with the same request ID and body recovers a committed receipt if the response was lost. Regeneration updates the latest saved turn using its original scope and filters.

### Retrieval-augmented generation

```mermaid
flowchart TD
    Question["Question and scoped conversation history"]
    Rewrite["Resolve references or use the original question"]
    Question --> Rewrite
    Rewrite -->|"Ambiguous reference"| Clarify["Ask a clarifying question"]
    Rewrite -->|"Searchable query"| Scope["Apply owner, document scope, and metadata filters"]
    Scope --> Vector["Embed query and rank by cosine distance"]
    Scope -->|"Hybrid only"| Text["Rank with weighted English full-text search"]
    Vector -->|"Hybrid"| Fusion["Reciprocal Rank Fusion"]
    Text --> Fusion
    Fusion --> Select["Optional rerank, deduplicate, and fit evidence budget"]
    Vector -->|"Vector only"| Select
    Select -->|"Evidence found"| Model["Give the model numbered evidence"]
    Select -->|"Empty selection"| Abstain["Insufficient evidence"]
    Model --> Cite["Validate source labels and attach references"]
    Cite -->|"Valid references"| Answer["Return answer and cited passages"]
    Cite -->|"No valid citation"| Abstain
```

Both retrieval arms apply the authenticated owner and document scope. ALEX ships an English GIN text index and a partial ready-document lookup index. Semantic search uses exact cosine distance with a relevance threshold. Vector-only mode bypasses full-text search and fusion. Citation validation checks that a reference maps to retrieved evidence. Assess factual support by opening the cited passage.

### Document ingestion

```mermaid
flowchart TD
    Upload["Validate file and look for a scoped duplicate"]
    Upload -->|"Duplicate"| Existing["Return existing document"]
    Upload -->|"New file"| Pending["Save original and queue PENDING"]
    Pending --> Claim["Worker claims lease and marks PROCESSING"]
    Claim --> Parse["Extract text, sections, and PDF page locations"]
    Parse --> Embed["Build deterministic chunks and embed in batches"]
    Embed --> Ready["Publish index and mark READY in one transaction"]
    Parse -->|"Transient failure"| Recover["Wait for retry backoff or lease expiry"]
    Claim -->|"Interrupted worker"| Recover
    Recover -->|"Attempts remain"| Claim
    Recover -->|"Attempts exhausted"| Failed["Persist FAILED with a safe error"]
    Parse -->|"Permanent failure"| Failed
    Failed -->|"User retries"| Pending
```

The PostgreSQL queue uses row locking and expiring leases to support recovery. Re-indexing builds a replacement version while the previous ready index stays searchable, then swaps the chunks atomically. Original PDFs remain necessary for page previews. Image-only PDFs require a text layer for retrieval and highlighting.

### LangGraph research workflow

```mermaid
flowchart TD
    Router{"User-selected mode"}
    Router -->|"General Chat"| General["Prepare conversation prompt"]
    Router -->|"Document Research"| RAG["Run existing document RAG"]
    Router -->|"Deep Research"| Plan["Plan up to three subquestions"]
    Plan --> Docs["Retrieve authorized workspace documents"]
    Docs -->|"First round and web opt-in"| Web["Search and read public pages"]
    Docs -->|"Document-only or later round"| Review["Review gaps and possible conflicts"]
    Web --> Review
    Review -->|"Unsearched gaps within budget"| Revise["Revise internal document queries"]
    Revise --> Docs
    Review -->|"Finish or reach limits"| Synthesis["Prepare cited report or abstain"]
    Synthesis --> Check["Validate and save before final delivery"]
```

The server selects tools and enforces time, token, tool-call, and iteration budgets. Pages and document text enter the graph as untrusted evidence. Web search receives queries derived from the opted-in objective. Follow-up questions derived from private evidence stay within document retrieval. [Research workflow and provider details](docs/phase3-research.md)

### Persistence and external services

```mermaid
flowchart LR
    API["FastAPI application"]
    Worker["Document worker"]
    DB[("PostgreSQL: sessions, workspaces, history, jobs, and vectors")]
    API --> DB
    Worker --> DB
    API --> Files[("Original document files")]
    Worker --> Files
    API --> Local["Local FastEmbed inference"]
    Worker --> Local
    API --> LLM["Gemini or compatible model endpoint"]
    API -->|"Optional queries"| Search["Brave Search API"]
    API -->|"Read returned URLs"| Reader["Bounded HTTPS page reader"]
    Reader -->|"Public HTML or plain text"| Pages["Source websites"]
```

Workspace chats link to their documents through `workspace_conversations`. A saved report is a successful Deep Research turn in a workspace chat. This keeps reports, references, and regeneration tied to one record. The model endpoint receives prompts, bounded conversation context, and selected excerpts needed for the request. The page reader checks public IPv4 DNS results, pins the resolved connection, verifies TLS, revalidates redirects, and caps downloads. [Database models](app/models/) · [Data lifecycle](#security-policy)

## Technology stack

| Layer | Technology and purpose |
| --- | --- |
| Frontend | React 18, Vite 6, Tailwind CSS 3, Lucide, and Radix Slot build the workspace UI. React Markdown, KaTeX, and lowlight render answers. |
| Backend | Python 3.11, FastAPI, Pydantic, and Uvicorn handle API validation, HTTP, and Server-Sent Events. |
| AI providers | Gemini via LangChain Google GenAI is the default. An HTTPX adapter supports Chat Completions-compatible endpoints, including local models. |
| Orchestration | Typed LangGraph workflows route chats, retrieve evidence, and sequence Deep Research. |
| Embeddings and search | FastEmbed runs local ONNX embeddings and optional reranking. PostgreSQL text search, pgvector, and Reciprocal Rank Fusion supply candidates. |
| Database | PostgreSQL 16 with pgvector stores application and retrieval data. SQLAlchemy and psycopg2 provide database access. |
| Authentication | Salted scrypt passwords, hashed opaque session tokens, HttpOnly cookies, and CSRF and origin checks. |
| Jobs and documents | PostgreSQL-backed jobs, a standalone or embedded worker, PyMuPDF, python-docx, and persistent filesystem storage. |
| Testing | Pytest and disposable PostgreSQL verify backend paths. Node’s test runner, ESLint, and Playwright check frontend and browser workflows. |
| Infrastructure | Docker and Compose package local services. GitHub Actions runs CI. Railway and Vercel configs support split deployment. |

## Configuration

Copy the environment template for your setup. The examples below use placeholders and local defaults. `VITE_` variables are public build settings. [Backend template](.env.example) · [Frontend template](frontend/.env.example) · [Production template](.env.production.example)

| Variable | When to set it | Purpose and safe example |
| --- | --- | --- |
| `APP_ENV` | Required in production | `development` locally or `production` on a server. |
| `DATABASE_URL` | Required for native and production setups. Compose supplies it. | PostgreSQL DSN, such as `postgresql://alex:replace-me@db.example.com:5432/alex?sslmode=require`. |
| `MIGRATION_DATABASE_URL` | Optional | Separate DSN for the migration role. Leave empty to use `DATABASE_URL`. |
| `LLM_PROVIDER` | Optional | `gemini` by default, or `compatible`. |
| `GOOGLE_API_KEY` | Required for live Gemini requests | Set privately to your key. Example placeholder `replace-me`. |
| `GEMINI_MODEL` | Optional | Gemini model, default `gemini-2.5-flash`. |
| `COMPATIBLE_LLM_URL` | Required when the compatible endpoint differs from the default | Base URL ending in the API prefix, such as `http://localhost:11434/v1`. |
| `COMPATIBLE_LLM_MODEL` | Required in compatible mode | Model ID exposed by the service, such as `local-model`. |
| `COMPATIBLE_LLM_KEY` | Required only if the endpoint requires it | Server-side secret. A configured key requires HTTPS. |
| `COMPATIBLE_LLM_STREAMING`, `COMPATIBLE_LLM_STREAM_USAGE` | Optional | Both default to `true`. Turn off usage events if unsupported. The browser chat requires streaming. |
| `COMPATIBLE_LLM_TOKEN_LIMIT_FIELD` | Optional | `max_tokens` by default. Some endpoints expect `max_completion_tokens`. |
| `WEB_SEARCH_PROVIDER`, `BRAVE_SEARCH_API_KEY` | Optional provider. Key required for Brave. | Provider is `disabled` by default. Set `brave` and supply the key privately to enable opt-in search. |
| `ALLOWED_ORIGINS` | Required for the intended browser origins | Comma-separated, exact origins, such as `https://alex.example.com` in production. |
| `FRONTEND_URL` | Optional | Appends one origin to the allowlist, such as `https://alex.example.com`. |
| `SESSION_COOKIE_SECURE`, `SESSION_COOKIE_SAMESITE` | Secure required in production | `true` and `lax` for HTTPS same-site deployment. The development template sets Secure to `false` for local HTTP. |
| `SESSION_MAX_AGE_SECONDS`, `SESSION_IDLE_SECONDS` | Optional | Absolute and idle timeouts, default `604800` and `43200`. |
| `AUTH_RATE_MAX_ATTEMPTS`, `AUTH_RATE_WINDOW_SECONDS` | Optional | Authentication throttle, default `20` attempts per `300` seconds. |
| `STORAGE_DIR` | Persistent writable path required in production | `storage/documents` locally or `/app/storage/documents` in the image. |
| `DOCUMENT_WORKER_ENABLED` | Optional | `true` runs ingestion inside the API. Set `false` if running `python -m app.worker` separately. |
| `DOCUMENT_ISOLATE_PARSERS` | Optional | Parser subprocess isolation defaults to enabled in production. |
| `MAX_UPLOAD_SIZE_MB` | Optional | `20`; the API advertises the limit to the client. |
| `FASTEMBED_CACHE_PATH` | Optional | Model cache location, such as `/app/cache/fastembed` in Docker. |
| `VITE_API_URL` | Required for the configured split deployment | Public backend origin, such as `https://api.example.com`. Leave empty for the local proxy. |
| `ALEX_VITE_PROXY_TARGET` | Optional | Shell variable for Vite’s development and preview proxy, default `http://127.0.0.1:8000`. |
| `METRICS_TOKEN` | Optional | A private random bearer token of at least 24 characters. An empty value keeps `/metrics` disabled. |

<details>
<summary>Retrieval, research, and operational tuning</summary>

All variables in this table are optional overrides. Defaults are defined in [app/config.py](app/config.py).

| Variable | Purpose and safe example |
| --- | --- |
| `EMBEDDING_MODEL`, `EMBEDDING_DIMENSION` | `BAAI/bge-small-en-v1.5`, `384`. Changing the model requires re-indexing. Changing the dimension also requires a schema migration. |
| `CHUNK_SIZE`, `CHUNK_OVERLAP` | `1000` and `150` characters. Overlap must be smaller than chunk size. |
| `RAG_RETRIEVAL_MODE`, `RAG_TOP_K` | `hybrid`, `5`. Use `vector` for semantic-only retrieval. |
| `RAG_VECTOR_CANDIDATES`, `RAG_TEXT_CANDIDATES`, `RAG_RRF_K` | `20`, `20`, `60`. Candidate caps for each arm and rank-fusion constant. |
| `RAG_SIMILARITY_THRESHOLD`, `RAG_CONTEXT_TOKENS` | `0.48` maximum cosine distance and `1800` estimated context tokens. |
| `RAG_RERANK_MODEL`, `RAG_RERANK_CANDIDATES` | Empty by default, with up to `12` candidates when enabled. Pre-cache a supported model such as `Xenova/ms-marco-MiniLM-L-6-v2`. If unavailable locally, retrieval keeps its original ranks. |
| `MEMORY_MAX_TURNS`, `MEMORY_MAX_CHARS` | `8` exchanges and `12000` characters of prompt history per conversation and scope. |
| `RESEARCH_TIMEOUT_SECONDS`, `RESEARCH_MAX_ITERATIONS`, `RESEARCH_MAX_TOOL_CALLS` | `100` seconds, `2` rounds, `10` tool calls. |
| `RESEARCH_TOKEN_BUDGET`, `RESEARCH_OUTPUT_TOKENS` | `12000` total model tokens (reported or estimated) and `1800` requested report output tokens. |
| `CHAT_STREAM_TIMEOUT_SECONDS`, `CHAT_MAX_OUTPUT_TOKENS` | `180` seconds and `4096` output tokens for normal chat. |
| `DOCUMENT_LEASE_SECONDS`, `DOCUMENT_RETRY_LIMIT`, `DOCUMENT_RETRY_BASE_SECONDS` | `900` seconds for a lease, `3` for the retry limit, `15` seconds for initial retry backoff. |
| `DOCUMENT_MAX_TEXT_CHARS`, `DOCUMENT_MAX_PDF_PAGES` | `4000000` extracted characters and `1000` PDF pages. |
| `DOCUMENT_PARSE_TIMEOUT_SECONDS`, `DOCUMENT_PARSE_MEMORY_MB`, `DOCUMENT_MAX_PARSER_PROCESSES` | Isolated parser limits of `30` seconds, `768` MB, and `2` concurrent parser processes. |
| `DB_POOL_SIZE`, `DB_MAX_OVERFLOW`, `DB_POOL_TIMEOUT_SECONDS`, `DB_STATEMENT_TIMEOUT_MS` | Pool defaults `5`, `5`, `5` seconds, and `15000` milliseconds per statement. |
| `MAX_ACTIVE_CHATS`, `MAX_ACTIVE_UPLOADS` | Per-process admission limits of `16` chats and `4` uploads. |
| `CHAT_REQUESTS_PER_MINUTE`, `DOCUMENT_REQUESTS_PER_MINUTE`, `PDF_REQUESTS_PER_MINUTE` | Shared per-account quotas of `30`, `15`, and `60` respectively. |
| `REQUEST_BODY_TIMEOUT_SECONDS`, `REQUEST_MAX_JSON_BYTES` | `30` seconds to receive a body and a `131072`-byte ordinary request limit. Uploads have a separate cap. |
| `EMBEDDING_CACHE_ENTRIES`, `EMBEDDING_CACHE_TTL_SECONDS` | Per-process, owner-separated query embedding cache with `256` entries and a `300`-second TTL. Use `0` entries to disable it. |
| `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_HOST_PORT`, `ALEX_API_PORT` | Compose development overrides. Defaults are `alex_db`, `postgres`, `postgrespassword`, `5432`, and `8000`. |
| `PROJECT_NAME`, `VERSION`, `API_V1_STR` | API metadata and route prefix. Version defaults to `1.0.0`. Keep `/api/v1` for compatibility with the frontend. |
| `PORT` | Container HTTP port, default `8000`. The hosting platform may supply it. |

To warm the optional reranker, run this in the same environment and cache the API will use.

```bash
python -c 'from fastembed.rerank.cross_encoder import TextCrossEncoder; TextCrossEncoder("Xenova/ms-marco-MiniLM-L-6-v2")'
```

See the [operations guide](docs/production.md#configuration-and-debugging) for resource sizing and the [testing section](#testing) for disposable database settings.

</details>

## Project structure

```text
Alex/
├── app/
│   ├── agents/            # Typed LangGraph RAG and research workflows
│   ├── api/               # FastAPI routes, schemas, dependencies, middleware
│   ├── core/              # Auth, model adapters, database, migrations, telemetry
│   ├── models/            # Users, sessions, workspaces, conversations, documents
│   ├── services/          # Chat streams, ingestion, retrieval, web tools, citations
│   ├── config.py          # Environment-backed settings and validation
│   └── worker.py          # Standalone document worker entry point
├── frontend/
│   ├── src/               # Pages, components, session and workspace state, API client
│   ├── tests/             # Node tests and frontend regressions
│   ├── e2e/               # Playwright browser workflows
│   └── vercel.json        # SPA routing and security headers
├── migrations/            # Additive PostgreSQL SQL migrations, 001–006
├── evaluation/            # Labeled RAG cases, evaluator, and index-plan benchmark
├── tests/                 # Backend unit/integration tests and local model fixture
├── docs/
│   ├── assets/            # Application captures and the frontend brand mark
│   ├── phase3-research.md # Detailed research design and provider setup
│   └── production.md      # Deployment, observability, backup, and recovery
├── .github/workflows/     # CI, dependency checks, and image build
├── Dockerfile             # Non-root production API/worker image
├── docker-compose.yml     # Local PostgreSQL, migrator, API, and worker
├── railway.json           # Docker build, pre-deploy migration, and readiness check
└── requirements.lock     # Pinned Python runtime dependencies
```

## API reference

Application endpoints below use the `/api/v1` prefix. [Swagger UI](http://localhost:8000/docs), [ReDoc](http://localhost:8000/redoc), and the [OpenAPI schema](http://localhost:8000/openapi.json) are available on a running development server. Production disables those routes.

**Session** means an active cookie. **CSRF** means the `X-CSRF-Token` header, provided at signup or login and recoverable from `GET /auth/me`. Protected mutations validate the token and browser origin. List and detail lookups enforce ownership on the server.

| Method | Route under `/api/v1` | Purpose | Authentication |
| --- | --- | --- | --- |
| POST | `/auth/signup`, `/auth/login` | Create or authenticate an account and issue a session. These routes check origin and rate limits. | Public |
| GET | `/auth/me` | Restore the active user and CSRF token. | Session |
| POST | `/auth/logout` | Revoke the current session. | Session + CSRF |
| POST | `/chat/stream` | Start or regenerate a turn over SSE in any supported mode. | Session + CSRF |
| POST | `/chat`, `/chat/general` | Synchronous document or general chat. | Session + CSRF |
| GET | `/chat/{chat_id}/history` | Read the compatible turn-based history view. | Session |
| GET | `/conversations`, `/conversations/{chat_id}` | List owned conversations or read one conversation and its revision. | Session |
| POST | `/conversations` | Create a personal or workspace conversation. | Session + CSRF |
| GET | `/conversations/{chat_id}/messages` | Read paginated messages and citations. | Session |
| PATCH, DELETE | `/conversations/{chat_id}` | Rename a conversation or delete it and its attachments. | Session + CSRF |
| POST | `/documents/upload` | Upload a file via multipart and queue indexing. | Session + CSRF |
| GET | `/documents`, `/documents/{document_id}` | List documents and progress, or read one document with optional `?preview=true`. | Session |
| POST | `/documents/{document_id}/retry`, `/documents/{document_id}/reindex` | Retry a failed document or replace the index for a ready file. | Session + CSRF |
| GET | `/documents/{document_id}/pages/{page_number}` | Render a private PDF page as PNG. | Session |
| DELETE | `/documents/{document_id}`, `/documents/chat/{chat_id}` | Delete one document or all documents attached to a chat. | Session + CSRF |
| GET, POST | `/workspaces` | List or create owned workspaces. | Session; CSRF on POST |
| PATCH, DELETE | `/workspaces/{workspace_id}` | Rename or delete a workspace. | Session + CSRF |
| GET | `/workspaces/cleanup`, `/workspaces/{workspace_id}/documents` | List pending cleanup IDs or workspace documents. | Session |
| GET, POST | `/workspaces/{workspace_id}/notes` | List or create workspace notes. | Session; CSRF on POST |
| PATCH, DELETE | `/workspaces/{workspace_id}/notes/{note_id}` | Edit or remove a note. | Session + CSRF |
| GET | `/workspaces/{workspace_id}/reports` | List and preview reports saved from workspace conversations. | Session |
| GET | `/workspaces/{workspace_id}/reports/{report_id}` | Export with `?format=md` or `?format=pdf`. | Session |

Outside this prefix, `GET /`, `GET /health`, and `GET /ready` are public. `GET /metrics` requires the configured bearer token.

<details>
<summary>Streaming, upload, and pagination details</summary>

Create or open a conversation and send its current revision with the streaming request.

```json
{
  "chat_id": "your_conversation_id",
  "request_id": "6d40459b-4764-48a8-aff8-f66486844e3b",
  "expected_revision": 0,
  "question": "What evidence supports the conclusion?",
  "scope": "all"
}
```

- Use `general`, `all`, `document`, or `deep`. `all` searches the active workspace or, for a personal chat, files attached to that conversation. `document` requires `document_id`. `deep` requires a workspace and supports `include_web: true`.
- Document and research requests can supply `retrieval_filters` for document IDs, file types, filename, section, author, or page bounds. These narrow the authorized scope.
- The POST response is an SSE stream with `start`, `delta`, `done`, or `error`, plus `progress` for Deep Research and periodic keep-alive comments. Use a streaming HTTP client that can send a POST request. Retry network interruptions with the same request ID and body. To regenerate, send `regenerate_turn_id` with the chat ID, a new request ID, and the current revision. After a revision conflict, reload history.
- Upload returns HTTP 201 after saving the file and job. Identical bytes within the same owner and conversation return HTTP 200 with `duplicate: true`. Status is `PENDING`, `PROCESSING`, `READY`, or `FAILED`. Re-indexing has its own status and progress while the previous index stays live.
- Conversations use `limit`, `cursor`, and optional `workspace_id`. Message pages use `limit` and `before_turn`. Keep the first page's `through_turn` bound for subsequent pages. The limit counts complete exchanges.

</details>

## Testing

Run backend checks from the repository root with the virtual environment active.

```bash
python -m pip install -r requirements.lock pytest pytest-cov flake8
APP_ENV=test DATABASE_URL=sqlite:// GOOGLE_API_KEY= DOCUMENT_WORKER_ENABLED=false \
  STORAGE_DIR="$(mktemp -d)" python -m pytest tests/ -v --cov=app --cov-report=term-missing
python -m flake8 app tests evaluation --jobs=1 --count --select=E9,F63,F7,F82 --show-source --statistics
```

Most backend tests use SQLite and a synthetic or mocked model. PostgreSQL tests need `MEMORY_TEST_DATABASE_URL` pointing to a disposable **`alex_memory_test*`** database with pgvector. Leave it unset to skip those tests. FastEmbed tests need a cached or downloadable model.

With the default local Compose database running, create a separate database for tests. Existing test databases can be reused.

```bash
docker compose exec postgres createdb -U postgres alex_memory_test_local
export MEMORY_TEST_DATABASE_URL=postgresql://postgres:postgrespassword@localhost:5432/alex_memory_test_local
export ALEX_E2E_DATABASE_URL="$MEMORY_TEST_DATABASE_URL"
export ALEX_EVAL_DATABASE_URL="$MEMORY_TEST_DATABASE_URL"
```

These credentials are the local Compose defaults. Use the test database only for tests and evaluation, and run the suites sequentially if they share it.

Run these frontend checks from `frontend/` after `npm ci`.

```bash
npm test
npm run lint
npm run build
npx playwright install chromium
npm run test:e2e
```

For the last command, set `ALEX_E2E_DATABASE_URL` to a disposable **`alex_memory_test*`** database and activate the backend environment. Playwright starts the migration, API, a deterministic Chat Completions fixture, and a preview of the production build. The browser suite covers cancellation, ingestion, citations, report exports, workspace isolation, history, and the responsive UI. `ALEX_E2E_PYTHON` and `ALEX_E2E_CHROMIUM` can point to local executable paths.

CI runs PostgreSQL integration tests, frontend checks and browser tests, dependency audits, a Git secret scan, and a backend image build. [CI workflow](.github/workflows/ci.yml)

### RAG evaluation

Point `ALEX_EVAL_DATABASE_URL` at a disposable **`alex_memory_test*`** PostgreSQL database where the test role can create schemas. Run from the repository root.

```bash
PYTHONPATH=. python evaluation/run_rag.py --label hybrid --repeats 5 --output /tmp/alex-rag.json
RAG_RETRIEVAL_MODE=vector PYTHONPATH=. python evaluation/run_rag.py --label vector --repeats 5 --output /tmp/alex-vector.json
PYTHONPATH=. python evaluation/explain_indexes.py
```

The evaluator indexes the labeled synthetic documents in [rag_cases.json](evaluation/rag_cases.json), warms retrieval, and measures Recall@K, mean reciprocal rank, empty retrieval for unanswerable questions, and latency. The vector command compares retrieval modes on the same implementation. The independent index-plan fixture compares PostgreSQL query plans and execution time with and without the relevant indexes.

Add `--answers` with Gemini configured to record lexical proxies for relevance and faithfulness, citation matches against labeled passages, and provider-reported token usage. These scores depend on the model and fixture. Review the linked excerpts when judging individual claims.

**Measured local retrieval.** PostgreSQL 16, warmed FastEmbed, and no reranker. Each mode ran 12 synthetic questions with five timed retrievals per question. Ten questions had labeled evidence.

| Metric | Hybrid | Vector only |
| --- | ---: | ---: |
| Recall@5 | 1.00 | 1.00 |
| Mean reciprocal rank | 1.00 | 1.00 |
| Unanswerable questions with no retrieved passages | 1 of 2 | 1 of 2 |
| Median retrieval latency | 8.75 ms | 5.34 ms |
| p95 retrieval latency | 10.65 ms | 7.14 ms |

On the separate 41,568-chunk index fixture, PostgreSQL used both retrieval indexes for the tested query. Median SQL execution was **12.25 ms** with the indexes and **278.51 ms** with them removed in the isolated fixture. This measures one selective query shape. Live answer quality, model token use, and production load were outside these runs.

## Deployment

Start with the [production environment template](.env.production.example) and the [operations guide](docs/production.md).

- **Backend container.** Build from [Dockerfile](Dockerfile). Provision PostgreSQL 16 with pgvector and a durable document volume at `/app/storage/documents`, writable by UID/GID 10001. Run `python -m app.core.migrate` with the release image before starting the API. Keep one document worker enabled or run a separate worker with access to the same database and storage.
- **Railway.** Set the service root to the repository root. [railway.json](railway.json) uses the Dockerfile, runs the migration as a pre-deploy step, and waits for `/ready`. The migration needs database access. The document volume mounts at runtime. [Railway pre-deploy documentation](https://docs.railway.com/deployments/pre-deploy-command)
- **Vercel.** Set the project root to `frontend`, select Node.js 22, build with `npm run build`, and serve `dist`. Set `VITE_API_URL` to your HTTPS backend origin before building. [frontend/vercel.json](frontend/vercel.json) supplies SPA routing and security headers. [Vercel Vite documentation](https://vercel.com/docs/frameworks/frontend/vite)
- **Browser and proxy.** Set `APP_ENV=production`, explicit HTTPS frontend origins, and Secure cookies. Prefer same-site custom domains such as `alex.example.com` and `api.example.com` with `SameSite=Lax`. Cross-site domains require `SameSite=None; Secure` and a check against browser cookie policies. Disable SSE buffering and set the proxy idle timeout above the 10-second heartbeat interval.

Migrations `001`–`006` cover memory, authentication, history, streaming and ingestion, retrieval, and operations indexes. The migrator also creates the workspace tables using SQLAlchemy metadata. Migration 006 adds indexes without a data rewrite or re-index requirement. Back up PostgreSQL and the document volume together, rehearse restoration, and schedule upgrades with large index builds for a low-traffic window. [Migration and recovery runbook](docs/production.md#migrations-and-recovery)

Check `/health` for liveness and `/ready` for a database and storage check. The optional Prometheus-format endpoint exposes bounded metrics for API and retrieval latency, usage, and job outcomes. Structured logs include request and job correlation IDs. [Monitoring and alert guidance](docs/production.md)

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| Login succeeds, then the app asks you to sign in again | Check the browser hostname, exact origin allowlist, and cookie settings. Local HTTP needs the development template. HTTPS deployments need Secure cookies and a compatible SameSite policy. |
| API startup fails or `/ready` returns 503 | Check the database target, pgvector availability, and migration status. Verify the original document volume is mounted, writable by the runtime user, and has free space. |
| An upload stays queued or fails | Check worker logs, the uploaded format and limits, model-cache access, and write permissions. Retry failed jobs and use re-indexing when replacing chunk settings. |
| A question gets an insufficient-evidence response | Confirm that relevant documents are ready and within the current scope. Remove overly restrictive filters or try more specific wording. For scanned PDFs, upload a text-layer copy. |
| The stream stalls or stops | Confirm the provider supports streaming, the proxy forwards SSE incrementally, and idle timeouts exceed heartbeats. Retry from the UI to recover a saved receipt after an interruption. |
| Deep Research has no web citations | Check the run's public web opt-in and the backend provider setup. The reader skips pages that require authentication or client-side JavaScript. |

## Roadmap

Potential follow-ups include OCR for scanned documents, email verification and account recovery, storage quotas and retention controls, and production-scale retrieval and live-model answer evaluation. See the [historical upgrade plan](docs/upgrade-plan.md) for earlier design decisions.

## Contributing

Open a GitHub issue for reproducible bugs or feature proposals. Keep changes focused, cover the behavior with synthetic fixtures, and document schema or configuration changes. Use the [contributing guide](CONTRIBUTING.md) and the [testing instructions](#testing) before opening a pull request.

Further design notes cover [conversation memory](docs/feature1-memory.md), [authentication](docs/feature4-authentication.md), and [history and deletion](docs/feature5-history.md).

## Security policy

Report suspected vulnerabilities privately to the maintainers using an existing private contact. This repository currently has no published security intake address. Remove credentials, session cookies, and private uploads or logs from reports. [Contributing guide](CONTRIBUTING.md)

Protected API routes resolve ownership from the active session. Legacy records without owners remain quarantined. Upload checks cover file size and format, and production parsing uses bounded subprocesses. Starting a new chat preserves existing messages and files. Deleting a conversation removes its messages and attachments and keeps a minimal tombstone to prevent late requests from recreating it. Workspace deletion also removes its notes and reports. Failed original-file cleanup can be retried. Historical audit records and backups need their own retention policy. [History and deletion notes](docs/feature5-history.md) · [Production runbook](docs/production.md)

## License

This repository does not currently include a project license. Request permission from the maintainer before redistributing the code. Third-party dependencies carry their own licenses. [GitHub licensing guidance](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/licensing-a-repository)

## Acknowledgments

ALEX builds on React, FastAPI, LangGraph, PostgreSQL, pgvector, and FastEmbed. The interface uses Lucide icons and the Manrope and Instrument Serif typefaces.
