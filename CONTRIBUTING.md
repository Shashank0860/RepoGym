# Contributing

Thanks for helping improve RepoGym. Keep changes focused, preserve repository isolation and citation validation, and do not execute imported repository code.

## Development setup

Use Python 3.12 or newer and Node.js 24 (see `.nvmrc`). From the repository root:

```sh
python -m pip install uv
python -m uv sync --project backend --locked --all-extras
cd frontend
npm ci
```

Copy `.env.example` to `.env` for local settings. AI credentials are optional and must not be committed or placed in frontend variables.

## Checks before opening a pull request

From the repository root:

```sh
python -m uv run --project backend python -m pytest -q backend/tests
cd frontend
npm run lint
npm run typecheck
npm test
npm run build
npm audit
```

Changes to import safety, provider requests, or citation handling should include deterministic tests. Avoid live-provider tests in the automated suite; use `FakeProvider` for deterministic behavior. If you manually validate a real provider, state the provider/model and never include credentials or sensitive repository content in the report.

## Pull request expectations

- Describe user-visible behavior and the reason for the change.
- List commands run and actual results.
- Include relevant tests and any remaining limitations.
- Do not claim model quality from mocked responses.
- Do not include secrets, imported private source, generated databases, or dependency directories.

## Security reports

See [the security model](docs/security.md). For a suspected vulnerability, contact maintainers privately instead of publishing exploit details before a fix is available.
