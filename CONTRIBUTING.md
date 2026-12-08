# Contributing to ALEX

Use Python 3.11, Node.js 22, and a local PostgreSQL with pgvector. Follow the
[setup instructions](README.md#getting-started). Use synthetic documents and fixed
model responses in tests. Keep API keys, session cookies, uploaded content, and log
exports out of issues, commits, and pull requests.

Keep changes focused. Reuse the authorization helpers and require an explicit
owner for any new workspace, chat, document, or retrieval query. Exercise new
mutations with valid, missing, and cross-user credentials and check their effect
on streaming or worker behavior. Document database changes and validate both
fresh installation and upgrade paths against disposable PostgreSQL.

Before opening a pull request, run the
[testing commands](README.md#testing) and review the [CI configuration](.github/workflows/ci.yml).
Describe verification you performed, skipped checks, schema or environment changes,
and operational effects in the pull request. Report a suspected security issue
privately to the maintainers with logs stripped of user data and credentials.
