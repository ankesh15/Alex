# ALEX — AI Knowledge & Research Assistant

**Research your documents. Continue the conversation. Return to your work.**

ALEX combines document-grounded question answering with persistent conversations in a
React interface. Upload research material, ask follow-up questions, inspect retrieved
sources, and reopen earlier chats with their existing context. A FastAPI backend uses
LangGraph, Google Gemini, and PostgreSQL with pgvector to coordinate retrieval,
generation, authentication, and history.

[![CI](https://github.com/ankesh15/Alex/actions/workflows/ci.yml/badge.svg)](https://github.com/ankesh15/Alex/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![React](https://img.shields.io/badge/React-18-61DAFB?logo=react&logoColor=black)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-pgvector-4169E1?logo=postgresql&logoColor=white)

[Getting started](#getting-started) · [Architecture](#architecture) ·
[API reference](#api-reference) · [Testing](#testing) · [Deployment](#deployment) ·
[Roadmap](#roadmap)

## Features

| Capability | What you can do |
| --- | --- |
| Document research | Search a workspace's documents or focus on a specific file. |
| Streaming chat | Read model answers as they arrive, stop or retry generation, and regenerate the latest saved answer. |
| Deep Research | Plan a multi-step investigation, review gaps and conflicting evidence, and save a cited report. |
| Research workspaces | Organize conversations, documents, notes, and reports. Export reports as Markdown or PDF. |
| Public web research | Opt in to a configured search provider and inspect cited pages and retrieval dates. |
| Conversation memory | Ask follow-up questions using bounded, scope-specific dialogue context. |
| Persistent history | Create, rename, reopen, and delete conversations from a responsive sidebar. |
| Source references | Open inline citations to see the evidence excerpt, section, and cited PDF page with highlights when available. |
| Document ingestion | Queue PDF, DOCX, and UTF-8 TXT files, watch progress, and retry or re-index documents. |
| Hybrid retrieval | Search by meaning and keywords, with document and metadata filters. |
| Authentication | Sign up, sign in, and sign out using revocable server-side cookie sessions. |
| User isolation | Access only your own conversations, exchanges, and documents. |

Conversation lists and message history are paginated. Switching chats guards against
late responses appearing in the wrong conversation. Starting a new chat retains
previous messages and attached documents.

## Architecture

```mermaid
flowchart TD
    Browser[React · Vite · Tailwind CSS] --> API[FastAPI · Authentication · Ownership checks]
    API --> History[Conversation and memory services]
    History --> DB[(PostgreSQL + pgvector)]
    API --> DB
    DB --> Upload[Document worker · extraction and chunking]
    Upload --> Embed[FastEmbed · Local embeddings]
    Embed --> DB
    Upload --> Files[Persistent document storage]
    API --> Graph[LangGraph RAG workflow]
    Graph --> DB
    Graph --> Gemini[Google Gemini]
    API --> General[General chat with scoped memory]
    General --> Gemini
```

### Document question answering

1. The ingestion worker extracts sections, headings, and file metadata from PDF, DOCX, and UTF-8 text.
   Chunks respect section and PDF page boundaries. FastEmbed embeds them in batches. PDF passages
   can carry normalized page coordinates for complete lines available from the text layer.
2. LangGraph uses scoped conversation history to resolve follow-up questions. It asks for clarification
   when the reference is ambiguous and falls back to the original question if rewriting fails.
3. PostgreSQL searches the same authorized documents with pgvector cosine distance and weighted
   English full-text search. Reciprocal Rank Fusion combines their ranked results. An optional
   local FastEmbed cross-encoder reranks the highest candidates. The selector removes redundant
   passages and fits the evidence into an estimated token budget.
4. Gemini receives numbered excerpts as untrusted evidence. The server filters out unknown
   citation labels and gives an insufficient-evidence response when there are no selected passages
   or when the generated answer contains no valid citations. Citation validation verifies the
   source mapping. It cannot determine whether a passage logically supports every claim.
5. The server streams answer text over SSE and commits the completed exchange with its filters,
   citations, and token usage. Revision checks, retry receipts, and regeneration are preserved.

### Memory and history

The existing `conversations` and `conversation_turns` tables are the single source of
truth for both memory and displayed history. General chat, all-document research, and
specific-document research have separate memory scopes. Research history keeps clarification
exchanges so the next message can resolve the earlier question. Prompt history is bounded by
turn count and character budget; full completed exchanges remain stored until deletion.

The frontend restores the last selected conversation by a per-user ID preference.
Messages are fetched from the authenticated API rather than stored in browser storage.
Chat requests without a `chat_id` remain stateless for conversation memory and still
require authentication.

### Technology stack

| Layer | Technologies |
| --- | --- |
| Frontend | React 18, Vite 5, Tailwind CSS 3, Lucide |
| API and validation | Python 3.11+, FastAPI, Pydantic, Uvicorn |
| AI orchestration | Google Gemini, LangGraph, LangChain |
| Embeddings | FastEmbed, `BAAI/bge-small-en-v1.5`, 384 dimensions by default |
| Data and storage | PostgreSQL 16, pgvector, SQLAlchemy, psycopg2, filesystem storage |
| Document processing | PyMuPDF, python-docx, LangChain text splitters |
| Infrastructure | Docker, Docker Compose, GitHub Actions, Railway and Vercel configuration |

The ingestion worker claims queued rows in PostgreSQL and runs in a separate thread in each enabled
API process. File storage and the queue are durable across process restarts. Expired leases can be
reclaimed, and completed chunks and vectors become searchable in one transaction.

## Getting started

### Prerequisites

- Python 3.11 or newer.
- Node.js 22 and npm.
- Docker with Docker Compose v2, or an existing PostgreSQL instance with pgvector.
- A Google Gemini API key for live answers.

The first embedding request may download the FastEmbed model. Subsequent requests
reuse its local cache.

### 1. Clone and install the backend

```bash
git clone https://github.com/ankesh15/Alex.git
cd Alex
python3 -m venv venv
source venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
```

On Windows, activate the virtual environment with `venv\Scripts\Activate.ps1` in PowerShell.

Edit `.env` for your environment. For the local Docker database and an HTTP frontend:

```dotenv
GOOGLE_API_KEY=your_google_api_key
DATABASE_URL=postgresql+psycopg2://postgres:postgrespassword@localhost:5432/alex_db
APP_ENV=development
SESSION_COOKIE_SECURE=false
SESSION_COOKIE_SAMESITE=lax
ALLOWED_ORIGINS=http://localhost:5173
FRONTEND_URL=http://localhost:5173
STORAGE_DIR=storage/documents
```

The database credentials above match the Compose development defaults. Use your own
credentials for a shared or production environment. Keep `.env` out of version control.

### 2. Start PostgreSQL and apply migrations

```bash
docker compose up -d postgres
docker compose ps
```

Wait for PostgreSQL to report healthy, then run:

```bash
python -m app.core.migrate
uvicorn app.api.main:app --host 127.0.0.1 --port 8000 --reload
```

The migration command applies migrations 001–005 and the additive workspace table migration. Run it before starting an upgraded
installation. API startup rejects a partially migrated schema.

### 3. Start the frontend

In a separate terminal, from the repository root:

```bash
cd frontend
npm ci
cp .env.example .env
npm run dev
```

The frontend example uses Vite’s local `/api` proxy. If you set `VITE_API_URL` directly,
use one hostname consistently in the frontend URL, API URL, and allowed origins for local cookies.

| Service | Local address |
| --- | --- |
| Application | [localhost:5173](http://localhost:5173) |
| API documentation | [localhost:8000/docs](http://localhost:8000/docs) |
| Alternative API documentation | [localhost:8000/redoc](http://localhost:8000/redoc) |
| Liveness endpoint | [localhost:8000/health](http://localhost:8000/health) |

Create an account and start a conversation in **Ask Alex**. Use the composer to switch between
General Chat, Document Research, and a specific indexed file. Open **Research** inside a workspace
to run Deep Research and **Workspaces** to manage notes and preview or export reports.
Search conversation titles from the sidebar or press **Ctrl/⌘+K**. The **Sources** panel
opens evidence and file previews beside your chat. The account menu opens Settings, where
you can choose a light, dark, or system theme.

## Configuration

The complete backend and frontend templates are in [.env.example](.env.example) and
[frontend/.env.example](frontend/.env.example). Frontend `VITE_` values are public
build-time settings; keep Gemini and database credentials on the backend.

| Setting | Default or purpose |
| --- | --- |
| `GOOGLE_API_KEY` | Required for live Gemini generation. |
| `GEMINI_MODEL` | `gemini-2.5-flash` |
| `DATABASE_URL` | PostgreSQL connection string; use your deployment's credentials. |
| `STORAGE_DIR` | `storage/documents`; use persistent storage in production. |
| `MAX_UPLOAD_SIZE_MB` | `20`; document listing advertises this limit to the frontend. |
| `DOCUMENT_WORKER_ENABLED` | `true`; enable processing in this API process. |
| `DOCUMENT_LEASE_SECONDS` | `900`; an interrupted job can be reclaimed after this lease expires. |
| `DOCUMENT_MAX_TEXT_CHARS` | `4000000`; maximum text extracted from a document before indexing. |
| `CHAT_STREAM_TIMEOUT_SECONDS` | `180`; time limit for a chat stream. |
| `ALLOWED_ORIGINS` | Explicit, comma-separated frontend origins. |
| `FRONTEND_URL` | Optional frontend origin added to the CORS allowlist. |
| `VITE_API_URL` | Frontend API origin, such as `http://localhost:8000`, without `/api/v1`. |

Plain `postgres://` and `postgresql://` URLs explicitly select the installed
`psycopg2-binary` driver. URLs that name another driver are preserved and require
that driver's package. CI also uses `postgresql+psycopg2://` explicitly.

### Retrieval and memory

| Setting | Default |
| --- | --- |
| `EMBEDDING_MODEL` / `EMBEDDING_DIMENSION` | `BAAI/bge-small-en-v1.5` / `384` |
| `CHUNK_SIZE` / `CHUNK_OVERLAP` | `1000` / `150` characters |
| `RAG_TOP_K` | `5` |
| `RAG_SIMILARITY_THRESHOLD` | `0.48` maximum cosine distance; lower is closer. |
| `RAG_RETRIEVAL_MODE` | `hybrid`; set `vector` to use semantic retrieval only. |
| `RAG_VECTOR_CANDIDATES` / `RAG_TEXT_CANDIDATES` | `20` / `20` candidates per search arm. |
| `RAG_RRF_K` | `60` rank-fusion constant. |
| `RAG_CONTEXT_TOKENS` | `1800` estimated tokens for the serialized evidence passages. |
| `RAG_RERANK_MODEL` / `RAG_RERANK_CANDIDATES` | Disabled / `12`. A missing or unavailable model falls back to fused ranks. |
| `MEMORY_MAX_TURNS` | `8` successful exchanges per conversation and scope. |
| `MEMORY_MAX_CHARS` | `12000` characters; not an exact token limit. |

To enable cross-encoder reranking, pre-cache a supported FastEmbed model in the runtime
cache and set `RAG_RERANK_MODEL`. For example, download the model once in the deployment environment
with `python -c 'from fastembed.rerank.cross_encoder import TextCrossEncoder; TextCrossEncoder("Xenova/ms-marco-MiniLM-L-6-v2")'`.
Requests use the local cache only. Benchmark latency on the target hardware before enabling it.

### Sessions and authentication

| Setting | Default |
| --- | --- |
| `APP_ENV` | `development`; use `production` for deployment. |
| `SESSION_COOKIE_SECURE` | `true`; the local HTTP template explicitly sets `false`. |
| `SESSION_COOKIE_SAMESITE` | `lax`; `none` requires Secure cookies. |
| `SESSION_MAX_AGE_SECONDS` / `SESSION_IDLE_SECONDS` | `604800` / `43200` |
| `AUTH_RATE_MAX_ATTEMPTS` / `AUTH_RATE_WINDOW_SECONDS` | `20` attempts / `300` seconds. |

## API reference

The API prefix is `/api/v1`. Interactive request and response schemas are available
at `/docs` when the backend is running.

Protected routes require the session cookie. Protected mutations also require the
session's `X-CSRF-Token`; `/auth/me` restores the token for an active session.
Login and signup establish sessions and enforce origin and rate-limit checks.

| Area | Method and route | Purpose |
| --- | --- | --- |
| Authentication | `POST /auth/signup` | Create an account and session. |
| Authentication | `POST /auth/login` | Start a new session. |
| Authentication | `GET /auth/me` | Retrieve the current user and CSRF token. |
| Authentication | `POST /auth/logout` | Revoke the current session. |
| Chat | `POST /chat` | Query authorized documents. |
| Chat | `POST /chat/general` | Chat without document retrieval. |
| Chat | `POST /chat/stream` | Stream a new answer or regenerate the latest saved answer. |
| History | `POST /conversations` | Create a conversation with an optional title. |
| History | `GET /conversations` | List owned conversations with cursor pagination. |
| History | `GET /conversations/{id}` | Retrieve metadata and the last saved scope. |
| History | `PATCH /conversations/{id}` | Rename a conversation. |
| History | `DELETE /conversations/{id}` | Delete a conversation and its attached content. |
| History | `GET /conversations/{id}/messages` | Retrieve paginated user/assistant exchanges. |
| History | `GET /chat/{chat_id}/history` | Retrieve the compatible turn-based history view. |
| Documents | `POST /documents/upload` | Create a queued document with an optional `chat_id`. |
| Documents | `GET /documents` | List owned documents, optionally filtered by `chat_id`. |
| Documents | `GET /documents/{document_id}` | Retrieve document details. |
| Documents | `POST /documents/{document_id}/retry` | Queue an owned failed document again. |
| Documents | `POST /documents/{document_id}/reindex` | Queue a replacement index for an owned ready document. |
| Documents | `GET /documents/{document_id}/pages/{page_number}` | Render a page of an owned PDF as a private PNG. |
| Documents | `DELETE /documents/{document_id}` | Delete a document and its chunks. |
| Documents | `DELETE /documents/chat/{chat_id}` | Delete a conversation's attached documents only. |

Conversation lists accept `limit` and `cursor`, returning `next_cursor`. Message
history accepts `limit`, `before_turn`, and `through_turn`. Its limit counts complete
exchanges, so 25 exchanges can return 50 individual messages. Use `next_before_turn`
for the next page and preserve the initial `through_turn` upper bound. Both pagination
limits range from 1 to 100.

A document-chat request can include:

```json
{
  "question": "What evidence supports the conclusion?",
  "chat_id": "your_conversation_id",
  "document_id": null,
  "top_k": 5
}
```

Conversation and document IDs select resources; the server independently verifies
ownership. Missing, foreign, quarantined, or deleted conversation IDs return 404 for
management/history operations. The existing chat endpoints can create a previously
unknown ID for the authenticated owner; they cannot claim an existing foreign,
unowned, or deleted ID.

### Streaming chat

Create or open an owned conversation first. Send its current `revision` as
`expected_revision` with the authenticated `POST /chat/stream` request. The server
also requires the session cookie and `X-CSRF-Token`.

```json
{
  "chat_id": "your_conversation_id",
  "request_id": "6d40459b-4764-48a8-aff8-f66486844e3b",
  "expected_revision": 0,
  "question": "Summarize my research notes",
  "scope": "all"
}
```

Use `general` for Gemini chat, `all` for the conversation's ready documents, or
`document` with a `document_id`. To regenerate, send `regenerate_turn_id` from the
latest assistant message with `chat_id`, `request_id`, and `expected_revision`.
The server uses the stored question, scope, and filters for regeneration.

For document research, `POST /chat/stream` and `POST /chat` accept an optional
`retrieval_filters` object with `document_ids`, `file_types`, `filename`, `section`,
`author`, `page_from`, and `page_to`. Filters narrow the authenticated user's scope.
The composer exposes file type, filename, and section filters.

The stream emits `start`, `delta` text events, then `done` with the committed
messages and revision, or `error`. Keep-alive comments can arrive between events.
An interrupted stream can be retried with the **same request body and request ID**.
If the result committed before the connection dropped, retry returns its saved
receipt. If the conversation has moved on and the result was superseded, reload
history before starting another request. Closing the connection cancels generation.
A database commit already in progress can finish, and retry recovers its receipt.
The existing JSON chat endpoints remain available.

### Document processing

Upload returns HTTP 201 as soon as the file and queue record are saved. Reuploading
identical bytes within the same account and conversation returns the existing record
with HTTP 200 and `duplicate: true`. `GET /documents` exposes `status`,
`processing_progress`, and `max_upload_size_mb`. The states are `PENDING`,
`PROCESSING`, `READY` (completed), and `FAILED`. Failed jobs expose a safe error
message and can be queued again with `POST /documents/{document_id}/retry`.

Use **Re-index** in the document list or call the re-index endpoint after
changing chunk settings. The worker keeps the current index searchable while building
the replacement and swaps it in one transaction. A failure keeps the prior index
and exposes the separate `reindex_status` and error. Re-indexing requires the original
file in persistent storage. Old saved citations retain their excerpts and page numbers.
PDF previews require a readable original file. Scanned pages without a text layer
have no OCR-derived evidence or highlights.

## Security and data lifecycle

- Passwords use salted scrypt hashing. Opaque session tokens are stored as hashes in
  PostgreSQL, with absolute/idle expiration and logout revocation.
- Cookies are HttpOnly. Secure mode uses the `__Host-alex_session` cookie name.
  Mutation requests validate CSRF and origins; credentialed CORS uses explicit origins.
- Queries enforce authenticated ownership. PostgreSQL composite foreign keys also
  constrain conversation/message and conversation/document owner relationships.
- Legacy records without owners remain quarantined and cannot be claimed by presenting an ID.
- Uploads check file size, extension, PDF headers, DOCX archive structure and expanded size,
  or valid UTF-8 text. UUID storage names and resolved path checks protect filesystem boundaries.

**New Chat preserves earlier work.** Confirmed conversation deletion removes its
exchanges, document text, vector chunks, and attached files. File cleanup failures
leave inaccessible cleanup records and support retry through the same owner's DELETE
request. A minimal conversation tombstone prevents late requests from recreating it.
Unattached documents and other conversations are unaffected.

Linked RAG audit question/answer text is scrubbed during conversation deletion.
Stateless RAG requests store only operational metrics. Older audit rows without a reliable conversation link
and backup copies require a separate operational retention policy. See the
[history design and deletion semantics](docs/feature5-history.md) for details.

## Testing

Run backend checks from the repository root with the virtual environment active:

```bash
python -m pip install pytest pytest-cov flake8 httpx
python -m pytest tests/ -v --cov=app --cov-report=term-missing
python -m flake8 app --jobs=1 --count --select=E9,F63,F7,F82 --show-source --statistics
```

Most tests use SQLite with mocked Gemini calls. Embedding tests require a cached or
downloadable FastEmbed model. PostgreSQL-specific tests skip unless
`MEMORY_TEST_DATABASE_URL` points to a **disposable database named `alex_memory_test*`**.
Never point it at an application database.

After setting that variable securely in your shell:

```bash
python -m pytest tests/test_memory_postgres.py tests/test_auth_postgres.py tests/test_history_postgres.py tests/test_phase2_retrieval.py -v
```

Frontend checks, from `frontend/`:

```bash
npm test
npm run lint
npm run build
```

The browser suite exercises real cookie sessions, SSE cancellation, ingestion, citations,
report export, and cross-user access against local PostgreSQL and a deterministic model.
Set `ALEX_E2E_DATABASE_URL` to a disposable `alex_memory_test*` database and activate the
backend Python environment. Run these commands from `frontend/`.

```bash
npx playwright install chromium
npm run test:e2e
```

### RAG evaluation

Set `ALEX_EVAL_DATABASE_URL` to a disposable pgvector database named `alex_memory_test*`
with permission to create schemas. The runner ingests only the synthetic fixture in
`evaluation/rag_cases.json`, warms retrieval, and measures Recall@K, MRR, abstention on
unanswerable queries, and retrieval latency. `--answers` calls Gemini with synthetic data
and measures answer-term coverage, lexical faithfulness, citation correctness against the
gold passages, and provider-reported usage. Answer scores are lexical proxies.

```bash
PYTHONPATH=. python evaluation/run_rag.py --label phase2-hybrid --output /tmp/alex-phase2.json
PYTHONPATH=. python evaluation/explain_indexes.py
```

To compare with the Phase 1 implementation, extract the original backend into a temporary
directory and run the same evaluator with that directory on the Python path.

```bash
baseline_dir=$(mktemp -d)
git archive de0aae4 app | tar -x -C "$baseline_dir"
PYTHONPATH="$baseline_dir" python evaluation/run_rag.py --label phase1-vector --output /tmp/alex-phase1.json
```

The local PostgreSQL 16 run used FastEmbed, 12 synthetic questions, and 60 warm retrieval
samples per configuration. Ten questions had labeled evidence. The other two measured
whether retrieval returned any candidate.

| Metric | Phase 1 vector | Phase 2 hybrid | Phase 2 with local reranker |
| --- | ---: | ---: | ---: |
| Recall@5 | 1.00 | 1.00 | 1.00 |
| MRR | 1.00 | 1.00 | 1.00 |
| Unanswerable questions with no candidates | 0/2 | 1/2 | 1/2 |
| Retrieval p50 | 10.9 ms | 13.5 ms | 90.3 ms |
| Retrieval p95 | 16.2 ms | 23.4 ms | 138.4 ms |

After `VACUUM (ANALYZE)`, the selective hybrid query in the 41,568-chunk PostgreSQL
plan fixture used both new indexes. Median SQL execution time was 10.0 ms with the
indexes and 242.9 ms without them. The benchmark is a controlled comparison of one
query shape. Production results depend on query selectivity, table size, and index maintenance.
Gemini denied the live generation requests in this run. The evaluation recorded one
local Phase 2 abstention without a model call. Live answer-quality and token-usage
comparisons remain unmeasured.

## Deployment

### Backend

The [Dockerfile](Dockerfile) builds the FastAPI service, and [railway.json](railway.json)
configures Railway database migrations, startup, and liveness checks. Provision
PostgreSQL with pgvector and a persistent document-storage volume.

Before rolling out an upgraded backend:

1. Back up the database and document storage using your operational procedures.
2. Configure the intended database credentials and persistent `STORAGE_DIR`.
3. Railway runs `python -m app.core.migrate` as a pre-deploy command before starting
   the new API. For other hosts, run the command in the release environment yourself.
4. Set `APP_ENV=production`, `SESSION_COOKIE_SECURE=true`, trusted frontend origins,
   and HTTPS. The container listens on the supplied `PORT` (default `8000`).

Migrations 001–005 are additive and repeatable. Migration 005 adds document index
versions, fingerprints, model names, source metadata, and re-index status. It adds
chunk sections, locations, and versions, plus persisted filters and filter keys for
conversation turns. It creates a weighted full-text GIN index and a partial index for
ready documents by owner and conversation. Index creation can block writes on populated
tables. Schedule the migration accordingly. Existing owned documents stay searchable as
version 0. Re-index them to populate structure, metadata, deterministic chunk IDs, and
PDF locations. Legacy vectors without a recorded model are assumed to use the deployment's
existing embedding model. Changing the model at the same dimension requires re-indexing
legacy documents. Changing the vector dimension requires a separate schema migration.
Phase 3 creates three workspace tables without altering existing conversation or document
rows. See the workspace migration and provider setup in the [Phase 3 guide](docs/phase3-research.md).

Docker Compose is a development stack with bind mounts and a reload-enabled web
service. If running its API container, configure `DATABASE_URL` to use the `postgres`
service hostname rather than `localhost`.
Run the migration command inside the configured web image before starting the API.

Run at least one ingestion-enabled API process. Replicas that process or serve the same
documents need access to the same persistent `STORAGE_DIR`. Configure any reverse proxy
to forward SSE without buffering and allow connections up to the chat stream timeout.

### Frontend

For Vercel, use `frontend` as the project root, `npm run build` as the build command,
and `dist` as the output directory. Set `VITE_API_URL` to the backend's public origin.
[frontend/vercel.json](frontend/vercel.json) contains SPA rewrites.

Prefer same-site custom domains or a same-origin API proxy for cookie authentication.
Cross-site deployments require `SESSION_COOKIE_SAMESITE=none` and Secure cookies;
browser third-party-cookie policies may still block sessions.

`GET /health` is a liveness endpoint, not a continuous database-readiness check.

## Project structure

```text
Alex/
├── app/
│   ├── agents/                # LangGraph workflow and state
│   ├── api/                   # FastAPI schemas, dependencies, and v1 endpoints
│   ├── config.py              # Environment-backed settings
│   ├── core/                  # Database, migrations, authentication, and Gemini client
│   ├── models/                # Users, sessions, conversations, turns, documents, and audit
│   └── services/              # Memory, history, authorization, ingestion, and retrieval
├── frontend/
│   ├── src/auth/              # Authentication provider and screens
│   ├── src/components/        # Chat, history sidebar, documents, and citations
│   ├── src/services/          # Credentialed API client
│   ├── src/state/             # Conversation workspace controller and React hook
│   └── tests/                 # API and workspace regression tests
├── migrations/                # Additive SQL migrations 001–005
├── evaluation/                # Gold cases, RAG metrics, and PostgreSQL plan benchmark
├── tests/                     # Backend unit and integration tests
├── docs/                      # Architecture decisions and implementation reports
├── .github/workflows/         # CI checks
├── .env.example               # Backend configuration template
├── docker-compose.yml         # Local PostgreSQL and API with ingestion worker
├── Dockerfile
└── requirements.txt
```

## Roadmap

- Email verification, account recovery, and additional identity protections.
- Scheduled cleanup retries, storage quotas, and operational retention tooling.

Current limitations include manual recovery after a tab is closed, no cross-tab live
synchronization, and no published production-scale retrieval or answer-quality benchmarks.

## Documentation and contributing

- [Repository review and upgrade plan](docs/upgrade-plan.md)
- [Conversation memory](docs/feature1-memory.md)
- [Phase 3 research architecture, workspace migration, and provider setup](docs/phase3-research.md)
- [Authentication and authorization](docs/feature4-authentication.md)
- [Persistent history, migrations, and deletion behavior](docs/feature5-history.md)

For contributions, open an issue describing the problem or proposed change, keep pull
requests focused, add regression coverage for behavior changes, and run the relevant
checks above. Update configuration examples and migration documentation when needed.
Do not include API keys, database credentials, uploaded files, or local database artifacts.
