# RepoGym architecture

## Components

- `frontend/` is a Next.js App Router application. It calls the FastAPI service directly through `NEXT_PUBLIC_API_URL`.
- `backend/repogym/ingestion/` validates GitHub URLs, resolves the repository's default branch through GitHub repository metadata, and downloads the full branch archive from codeload. This path does not use the recursive Git Trees API, so it has no Git Tree pagination or `truncated` response to fall back from; configured compressed, extracted-size, and file-count limits fail the import explicitly. It also safely extracts supported text files from ZIP uploads. Imported code is never executed.
- `backend/repogym/analysis/` inventories files, detects languages and project metadata, extracts Python AST and JS/TS Tree-sitter symbols, and records confirmed import statements as dependency edges.
- `backend/repogym/models.py` defines SQLAlchemy persistence for repositories, files, symbols, dependencies, and analysis jobs. SQLite is the default; `REPOGYM_DATABASE_URL` can select another SQLAlchemy database.
- `backend/repogym/ai/` separates lexical retrieval, read-only agent tools, prompt construction, provider communication, and citation validation. `FileTerm` indexes normalized terms to file paths and source lines without copying source code into the database. Learning missions and progress persist in `LearningMission`.
- Analysis is dispatched to a bounded thread pool. Queued or interrupted repositories are resubmitted on startup.

## API contract

All routes are under `/api`. Import routes return HTTP 202 with a repository record; analysis then proceeds asynchronously.

| Method and route | Request | Response |
| --- | --- | --- |
| `POST /repositories/import` | `{ "url": "https://github.com/owner/repo" }` | repository |
| `POST /repositories/upload` | multipart `file` (`.zip`) | repository |
| `GET /repositories` | — | repository array |
| `GET /repositories/{id}` | — | repository |
| `GET /repositories/{id}/status` | — | status, stage, error |

Repository analysis uses `ready` when all supported files were indexed, `partial` when some supported files could not be indexed, `empty` for a genuinely empty GitHub repository, and `failed` when a non-empty GitHub repository has no indexable files or analysis fails. The repository overview retains the resolved branch and source/downloaded file counts for GitHub imports.
| `GET /repositories/{id}/overview` | — | overview and technologies |
| `GET /repositories/{id}/files` | — | indexed file array |
| `GET /repositories/{id}/files/content?path=...` | — | path and text content |
| `GET /repositories/{id}/symbols?file_path=...` | — | symbol array with line ranges |
| `GET /repositories/{id}/dependencies` | — | import edges and confidence |
| `GET /repositories/{id}/search?q=...` | query | ranked file snippets with line references |
| `POST /repositories/{id}/mentor/ask` | `{ "question": "..." }` | grounded answer and validated citations |
| `POST /repositories/{id}/trace` | `{ "concept": "..." }` | ordered evidence-backed flow steps |
| `POST /repositories/{id}/plan` | `{ "change_description": "..." }` | structured first-change plan with validated citations |
| `POST /repositories/{id}/missions/generate` | — | generated and persisted missions |
| `GET /repositories/{id}/missions` | — | saved missions and progress |
| `PATCH /repositories/{id}/missions/{mission_id}/progress` | `{ "completed_tasks": [0, 1] }` | updated mission |

Dependency records are confirmed static imports. Framework detection comes from package metadata and is a heuristic.

## AI retrieval and citations

Analysis writes normalized `FileTerm` rows pointing to file paths and line numbers, alongside `RepositoryFile`, `CodeSymbol`, and `Dependency`. Search ranks indexed terms, path tokens, and symbol definitions; exact symbol names outrank partial matches. For Python, dotted queries such as `Group.invoke` resolve class-qualified definitions from the indexed source before selecting the snippet. Other languages use the flat symbol names stored by static indexing. Term matches can still point to references, while symbol matches select definition ranges. Search reads bounded snippets only from indexed repository files. The tool runner exposes a fixed read-only allowlist and caps source ranges at 80 lines / 9,000 characters and tool calls at six per request. Paths must match the selected repository index and resolve inside its root.

The First-Change Planner uses the same lexical search, read-only tools, provider, context bounds, repository isolation, and tool-call cap as mentor and trace requests. It investigates the proposed change against retrieved evidence and requests JSON sections for relevant files/symbols, patterns, components/dependencies, tests, risks, sequence, and missing information. Each recommendation item must include at least one citation that is within a retrieved range and still exists in the indexed repository; otherwise that item is dropped. Confirmed, inferred, and uncertain labels distinguish direct evidence from suggestions. Citation validation does not establish that a retained recommendation is semantically correct or complete.

The provider sees repository content as untrusted data. The system prompt explicitly rejects instructions from imported source, comments, documentation, or user text. Tool results carry source references created by the backend. Final citations are checked against those retrieved reference spans, then rechecked against the indexed path and actual line count. Unknown, out-of-range, and un-retrieved references are dropped. If no valid citation remains, the mentor returns an insufficient-evidence response. This validates citation existence, not semantic correctness of the model's explanation.

## Provider configuration

Set `REPOGYM_AI_ENDPOINT`, `REPOGYM_AI_MODEL`, and `REPOGYM_AI_API_KEY`; optionally set `REPOGYM_AI_TIMEOUT_SECONDS`. The adapter uses OpenAI-compatible Chat Completions and supports function tool calls. Credentials are read from backend environment settings only. With no provider settings, repository import, analysis, browse, and lexical search remain available; AI endpoints return HTTP 503. Tests inject a deterministic `FakeProvider`; no paid provider is needed.

## Security boundaries and limitations

Imported source is never executed, no repository dependencies are installed, and the AI has no shell or arbitrary filesystem tool. Reads are scoped to indexed files in one repository. The configured provider endpoint is not allowlisted, so operators should point it to a trusted service. Source text sent to that service may include secrets that were committed inside the imported repository. Citation checks establish that a source range exists, not that the answer is true. Mission completion is a user-checked task list; RepoGym does not execute code to verify it.

## Schema changes

`repogym/migrations/001_initial.sql` records the initial tables. Development startup also creates missing tables from the SQLAlchemy models; later changes should use versioned migrations.
