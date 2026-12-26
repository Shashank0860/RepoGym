# RepoGym

RepoGym turns an unfamiliar repository into a navigable learning workspace. Import a public GitHub repository or ZIP, then browse indexed files, symbols, dependencies, and an architecture graph. Optional AI tools answer questions, trace evidence-backed flows, create learning missions, and plan a first change.

RepoGym addresses the early work of joining or reviewing a codebase: finding likely entry points, seeing relationships between files, and locating source evidence before editing. Imported code is analyzed as data and is never executed.

## Capabilities

- Public GitHub and ZIP imports with size, file-count, and path checks.
- Static file/language indexing, Python and JavaScript/TypeScript symbols, and import relationships.
- Search, source browsing, architecture graph, AI Mentor, feature tracing, learning missions, and First-Change Planner.
- AI citations link to indexed source lines. Unsupported citations are removed; this does not prove a retained explanation is semantically correct.
- SQLite by default. Local/self-hosted deployment only; there is no user authentication or authorization for a shared hosted service.

No screenshot is included in this repository. No real-provider answer quality or performance benchmark is claimed.

## Technology

- Python 3.12+, FastAPI, SQLAlchemy, SQLite, Tree-sitter.
- Node.js 24, Next.js, React, TypeScript, Vitest.
- Docker Compose for a production-mode local deployment.

## Run from a fresh clone

Copy `.env.example` to `.env`. It contains placeholders and local defaults only. Keep `.env` private and untracked.

### Backend

From the repository root, in PowerShell:

```powershell
py -3.12 -m pip install uv
py -3.12 -m uv sync --project backend --locked --all-extras
py -3.12 -m uv run --project backend uvicorn repogym.api:app --app-dir backend --reload --host 127.0.0.1 --port 8000
```

On macOS/Linux, run `python3.12 -m pip install uv`, then `python3.12 -m uv sync --project backend --locked --all-extras` and `python3.12 -m uv run --project backend uvicorn repogym.api:app --app-dir backend --reload --host 127.0.0.1 --port 8000`.

### Frontend

In a second terminal from the repository root:

```sh
cd frontend
npm ci
npm run dev
```

Open [http://localhost:3000](http://localhost:3000). The backend health endpoint is [http://localhost:8000/api/health](http://localhost:8000/api/health); interactive API documentation is at [http://localhost:8000/docs](http://localhost:8000/docs). SQLite data and imported repositories are written below the backend process working directory by default. Set `REPOGYM_DATABASE_URL` and `REPOGYM_REPOSITORY_ROOT` to change those locations.

## AI provider (optional)

RepoGym supports an OpenAI-compatible Chat Completions endpoint. Set these backend variables in `.env`, then restart the backend:

```dotenv
REPOGYM_AI_ENDPOINT=https://api.openai.com/v1
REPOGYM_AI_MODEL=your-model-name
REPOGYM_AI_API_KEY=replace-with-your-key
REPOGYM_AI_TIMEOUT_SECONDS=30
```

The endpoint may be a provider base URL or a full `/chat/completions` URL. The API key stays in backend configuration, is sent only as the provider authorization header, and is not returned to the browser. Do not put it in `NEXT_PUBLIC_*` variables, source files, or a URL. With no provider configured, import, browse, graph, and search work; AI endpoints report that configuration is missing. See [AI evaluation and manual validation](docs/ai-evaluation.md).

## Docker Compose

Docker Engine and the Docker Compose plugin are required. From the repository root:

```sh
docker compose up --build -d
docker compose ps
docker compose logs -f api web
docker compose down
```

The API and frontend use production startup commands, health checks, and non-root runtime users. SQLite and imported source persist in the `repogym-data` named volume. By default, ports bind to `127.0.0.1`. Set `REPOGYM_API_BIND` or `REPOGYM_WEB_BIND` to expose a port on another interface only when the network is appropriately protected. The frontend API URL is embedded at image build time; set `NEXT_PUBLIC_API_URL` before building if the browser must call a different API origin. Set `REPOGYM_CORS_ORIGINS` to a JSON array of trusted browser origins.

## Security and privacy

Repository imports are untrusted. ZIP extraction rejects traversal paths, symlinks and special entries and enforces compressed size, expanded size, and file-count limits. GitHub archives are size-limited and streamed; archive paths are checked before writes. The backend only serves indexed files inside the selected repository root. The AI has bounded read-only repository tools and imported code is never executed or installed.

AI screening excludes sensitive-looking paths and redacts common credential patterns before provider requests. Detection is heuristic: unfamiliar, encoded, split, or unlabeled secrets may pass. Prompt-injection defenses do not guarantee model resistance. Citation checks establish that a cited range was retrieved and exists; they do not prove that it supports the claim. Send only repository data permitted by your provider and organization.

This is a local/self-hosted tool for a trusted single operator. It has no account system, authentication, or per-user authorization. Do not expose it as a public multi-user service without adding and reviewing authentication, authorization, tenant isolation, rate limits, and an operational security model. CORS is not authentication. Provider endpoints are not allowlisted.

More detail is in [security limitations](docs/security.md) and [architecture/API contracts](docs/architecture.md).

## Development and verification

Backend from the repository root (the lockfile pins backend and development dependencies):

```sh
python -m pip install uv
python -m uv sync --project backend --locked --all-extras
python -m uv run --project backend python -m pytest -q backend/tests
```

Frontend from `frontend/`:

```sh
npm ci
npm run lint
npm run typecheck
npm test
npm run build
npm audit
```

Python dependency vulnerability check (install `pip-audit` as a development tool first):

```sh
python -m pip install pip-audit
pip-audit -r backend/requirements.lock
```

GitHub Actions runs backend tests, frontend lint, TypeScript checks, tests, build, and dependency audits on pushes and pull requests. See [contributing](CONTRIBUTING.md).

## License

RepoGym is released under the MIT License. See [LICENSE](LICENSE).
