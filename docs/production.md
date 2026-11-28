# ALEX production operations

## Runtime and trust boundaries

```mermaid
flowchart LR
    Browser["Browser and static frontend"] -->|"HTTPS · session cookie · CSRF"| API["FastAPI and SSE"]
    API -->|"Owner-scoped queries"| DB[("PostgreSQL + pgvector")]
    API -->|"Enqueue and read progress"| DB
    DB -->|"Leases · SKIP LOCKED · retries"| Worker["Document worker"]
    API --> Files[("Persistent document volume")]
    Worker --> Files
    Worker --> Parser["Resource-limited PDF/DOCX process"]
    Worker -->|"FastEmbed · batched indexing"| DB
    API --> Graph["LangGraph supervisor"]
    Graph -->|"Hybrid document retrieval"| DB
    Graph -->|"Answer or research synthesis"| Model["Gemini or compatible model"]
    Graph -->|"Explicit web opt-in"| Web["Brave and public HTTPS pages"]
    API --> Monitor["Structured logs · metrics · optional OTel"]
    Worker --> Monitor
```

PostgreSQL is the source of truth for sessions, access controls, chat, research
workspaces, and the document queue. A worker claims a document with a durable lease.
A crashed process leaves the claim reclaimable after expiration. Transient failures
retry with a persisted exponential delay. Invalid files fail without repeated retries.
Re-indexing retains the previous searchable version until the replacement commits.
Duplicate uploads converge on the existing owner-and-conversation record.

The API and worker require the same document filesystem. PostgreSQL locking supports
multiple workers, but attaching unrelated volumes results in missing uploads. Railway's
default layout uses one API replica with its embedded worker. Compose runs a separate
worker on the same named volume. Additional replicas require shared storage, end-to-end
testing, and a PostgreSQL connection budget. Each process can open up to
`DB_POOL_SIZE + DB_MAX_OVERFLOW` database connections.

When upgrading from the older bind-mounted Compose layout, preserve
`storage/documents` and copy those files into the new document volume with the API
and worker stopped. Alternatively, keep running the native API against the existing
storage path. Back up the matching PostgreSQL data before switching layouts.

Query embeddings are cached in process, keyed by an HMAC of owner, model, dimension,
and query with a short TTL and a memory cap. Retrieval results and private documents
are never put in a shared cache. The production audit measured both inference and
PostgreSQL query cost before choosing this cache and retaining the existing database
queue. Redis would add an extra failure mode and has no measured benefit for this
workload yet.

## Release checklist

1. Provision PostgreSQL 16 with pgvector and an application database. The production
   API verifies its schema at startup and does not create or alter tables. Limit the
   runtime role to its database and schema, table DML, and required database/sequence
   permissions. If the release uses a migration role, set `MIGRATION_DATABASE_URL` in
   the migration environment only. Use TLS for database connections across untrusted
   networks.
2. Set values from [the production environment template](../.env.production.example)
   and supply credentials through the host's secret manager. Configure explicit HTTPS
   frontend origins, `SESSION_COOKIE_SECURE=true`, and `SESSION_COOKIE_SAMESITE=lax`
   for same-site frontend and API domains. Keep `VITE_API_URL` public. Put no secrets
   in Vite variables, build args, images, or Git. Keep search disabled unless users
   should be able to submit opt-in searches to the configured provider.
3. Provision durable writable storage at `/app/storage/documents`. The image runs as
   UID/GID 10001. Verify the mounted directory with that UID, including after mounting
   an existing volume, and provision its ownership or a suitable group ACL in advance.
   Preserve and back up existing files when switching volumes. Keep at least one
   worker enabled. Warm or persist `FASTEMBED_CACHE_PATH` where cold starts cannot
   download the model.
4. Back up the database and document volume. Pause writes or arrange a coordinated
   snapshot before a migration on a populated system. Run
   `python -m app.core.migrate` with the release image against the intended database,
   then start the API using the Docker image's default command.
5. Check `/ready` and `/health`. Sign in through the actual frontend origin. Upload a
   small synthetic document, wait for it to become ready, send and cancel a streamed
   answer, and verify workspace isolation with a second account. Confirm the proxy
   forwards SSE with buffering off and an idle timeout above the heartbeat interval.
   Deployment requires a verified rollback image and tested access to the backups.

### Railway and Vercel

Point Railway at the repository root. [railway.json](../railway.json) builds the
Dockerfile, migrates during pre-deploy, and waits on `/ready`. Pre-deploy needs database
credentials and no mounted document volume. Verify that the chosen Railway volume can
be provisioned for UID 10001. Railway mounts a volume when starting the application,
so image directory permissions alone do not verify volume access. [Railway volume documentation](https://docs.railway.com/volumes)

Point Vercel at `frontend`, use Node.js 22, and set `VITE_API_URL` to the HTTPS API
origin. The static config adds a Content Security Policy and SPA fallback. Same-site
custom domains such as `alex.example.com` and `api.example.com` support host-only
`SameSite=Lax` cookies. If unrelated domains are required, configure `SameSite=None`
with Secure cookies and test browser third-party cookie policy. Test the actual
production origins and TLS routing in staging. [Vercel static configuration](https://vercel.com/docs/project-configuration/vercel-json)

### Migrations and recovery

The migration command bootstraps an empty pgvector database and upgrades earlier
schemas. Migration 006 adds an index to the rate-limit cleanup column and a partial
document-queue index. Existing rows need no rewrite or re-index. Migrations are
repeatable and serialized per transaction. Table-lock acquisition has a five-second
limit. Index builds can still hold locks while running, so schedule large upgrades
during a low-traffic period. Use the existing Phase 2 re-index process only when
upgrading legacy document metadata or changing an embedding model. Changing vector
dimensions requires a separate migration.

- Back up PostgreSQL with managed snapshots and point-in-time recovery or a private,
  encrypted `pg_dump --format=custom` archive. Take a matching encrypted volume
  snapshot or archive while upload, deletion, and indexing writes are paused. Capture
  the release image digest and migration version. Store backups outside the runtime
  database and document volume and test retention against your recovery objectives.
- Restore to a fresh, isolated PostgreSQL database and an empty volume with UID 10001
  access. Apply the release's migration command, verify schema and `/ready`, and
  cross-check the document records and files. Exercise sign-in, history, retrieval, and
  PDF rendering on test accounts before switching production traffic. A database
  rollback alone cannot restore files deleted or written since a snapshot.
- An interrupted upload can leave a file if the database commit result was unknown.
  During reconciliation, compare storage filenames against committed
  `documents.stored_filename` values on a coordinated snapshot. Investigate mismatches
  before removing anything. Existing `DELETING` records can be retried through the
  conversation/workspace cleanup interface. Production cleanup expires old throttle
  buckets and sessions in bounded batches. It does not prune conversation history.
- New audit rows retain identifiers, status, and token counts without prompt or answer
  copies. Old audit rows may still contain private content. Restrict access and decide
  on retention separately before purging any historical records.

## Configuration and debugging

| Setting | Purpose |
| --- | --- |
| `ALLOWED_ORIGINS`, `FRONTEND_URL`, `SESSION_COOKIE_*` | Exact browser origins and production cookie transport. |
| `MAX_UPLOAD_SIZE_MB`, `REQUEST_MAX_JSON_BYTES`, `REQUEST_BODY_TIMEOUT_SECONDS` | Actual body caps, including chunked requests, and a deadline for receiving bodies. Multipart uploads get a bounded allowance for form metadata. |
| `MAX_ACTIVE_CHATS`, `MAX_ACTIVE_UPLOADS` | Immediate per-process admission limits. Busy responses include `Retry-After`. |
| `CHAT_REQUESTS_PER_MINUTE`, `DOCUMENT_REQUESTS_PER_MINUTE`, `PDF_REQUESTS_PER_MINUTE` | PostgreSQL-backed, per-account operation quotas. Authentication has a separate peer throttle. Trust proxy-provided client addresses only from known proxy peers. |
| `CHAT_MAX_OUTPUT_TOKENS`, `CHAT_STREAM_TIMEOUT_SECONDS`, `RESEARCH_*` | Model output bounds, SSE deadline, and deep-research budgets. |
| `DOCUMENT_PARSE_*`, `DOCUMENT_MAX_PARSER_PROCESSES`, `DOCUMENT_MAX_PDF_PAGES` | Native parse/render deadlines, per-process memory, maximum concurrency, and PDF ingestion page limit. Production defaults enable subprocess processing. |
| `DOCUMENT_LEASE_SECONDS`, `DOCUMENT_RETRY_LIMIT`, `DOCUMENT_RETRY_BASE_SECONDS` | Crash-recovery lease and retry schedule. Use a lease longer than the longest supported stage. |
| `METRICS_TOKEN` | Optional shared scraper secret of at least 24 characters. Unconfigured or unauthorized requests get 404. |
| `EMBEDDING_CACHE_ENTRIES`, `EMBEDDING_CACHE_TTL_SECONDS` | Local query embedding cache. Set entries to 0 to disable during benchmark comparisons. |

- **Readiness fails** — check PostgreSQL reachability and TLS, migration completion,
  volume mount and permissions, and available disk. `/health` stays available during
  dependency outages. It only checks that the API process is serving requests.
- **Sign-in works in curl and fails in the browser** — compare the frontend's actual
  origin to the CORS settings, check TLS and browser cookie policy, and use one
  hostname consistently in local development. The API uses revocable host-only
  cookies and an in-memory CSRF value. Keep CSRF validation enabled.
- **Public signup** — duplicate signup returns a distinct response, so a client can
  infer that an address is registered. Login uses a common error for unknown users
  and wrong passwords. If registration status is sensitive, restrict signup at the
  edge or use an invitation or email verification flow before opening registration.
- **Uploads remain pending** — verify a worker is running on the same storage and has
  a usable model cache. Look for retry and failure events. On Railway, also inspect
  volume space. Repeating an upload does not reset a permanently failed job. Use Retry.
- **SSE is delayed or drops** — check proxy buffering, timeouts, first-byte latency,
  and provider latency. A completed receipt can be replayed without another model
  call. A disconnected request at the commit boundary may have saved an answer.
- **Web research is blocked** — the fetcher allows public HTTPS with IPv4 DNS
  resolution, checks each redirect, pins the validated IP, verifies the original TLS
  name, and limits response types and bytes. Use network egress controls to block
  infrastructure/private addresses as defense in depth. Never add private ranges to
  make web research work.
- **Document trust boundary** — subprocesses receive a limited environment and CPU,
  memory, output, and time caps. They run as the application's UID. Treat this as
  resource isolation. For public untrusted uploads at scale, isolate native parsing
  in a service/container with filesystem and network restrictions, and provision an
  ingress quota and storage capacity policy.

## Monitoring

Send structured stdout/stderr logs to a restricted destination. Use `request_id` and
the usual trace/span IDs for individual requests, and `job_id` for queued document
events. The enqueue event includes both request and job IDs. Logs omit bodies, raw
URLs, secrets, and provider exception messages. Limit retention for logs and traces.
The OpenTelemetry API accepts W3C trace context and emits request and retrieval spans
when a deployment initializes an SDK/exporter. By default no external backend is
contacted. Application spans use low-cardinality attributes. If adding automatic
instrumentation, keep header/body capture disabled. [W3C Trace Context](https://www.w3.org/TR/trace-context/)

Scrape `/metrics` over a trusted connection with `Authorization: Bearer <token>`.
Scrape each API process separately. API histograms distinguish time to headers from
total stream duration. The embedded worker publishes job counters and duration
histograms via the HTTP process. For a separate foreground worker, collect its
structured job events and query the queue from a restricted monitoring role. Token
counters reflect usage supplied by the provider. Some cancelled or interrupted
requests do not return final usage.

Tune these initial alerts after collecting representative production traffic.

| Signal | Initial alert and response |
| --- | --- |
| Readiness | Three consecutive failed probes. Check PostgreSQL, storage availability, and recent migrations. |
| HTTP errors | More than 2% of requests are 5xx for five minutes at meaningful traffic. Separate 429 quotas and capacity 503s in dashboards. |
| Streaming | First-header p95 above 2 seconds or stream failures above 5% for ten minutes, excluding user cancellations. Compare storage, retrieval, and upstream provider timings. |
| Retrieval | p95 above 250 ms for ten minutes. Use a disposable restore for `EXPLAIN (ANALYZE, BUFFERS)` before changing indexes. |
| Ingestion | Oldest pending job exceeds five minutes or failures rise for ten minutes. Check worker logs, model/cache availability, backend errors, and free storage. |
| Storage and DB | Disk exceeds 80% used or pool/database connections approach their configured cap. Verify capacity and connection budget before scaling replicas. |
| Provider usage | Daily reported tokens exceed budget or historical baseline. Investigate tool iterations, provider retries, and rate-limit pressure. |
