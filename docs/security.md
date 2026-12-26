# Security model and limitations

## Release scope

RepoGym is intended for a trusted local operator or a self-hosted instance behind an operator-controlled network boundary. It has no authentication, authorization, user accounts, or multi-tenant security model. Do not expose it as a public shared service. CORS does not protect API routes from non-browser clients.

## Import and source handling

- GitHub URLs must use `https://github.com/{owner}/{repository}`. The importer fetches repository metadata and a branch archive from GitHub-owned hosts, bounds response size, ignores non-regular tar entries, and writes only paths inside a unique repository directory.
- ZIP uploads are bounded by compressed bytes, regular-file count, and expanded bytes. Traversal, symlink, special-file, duplicate-path, and out-of-root entries are rejected. Files are read in bounded chunks and unsupported/binary paths are ignored.
- Repository imports are treated as source text. The application does not run code, install repository dependencies, invoke build scripts, or load repository plugins.
- API file reads require an indexed path resolving under the selected repository root. AI tools additionally exclude paths matching sensitive-file rules and are scoped to one repository.

## AI data flow

When configured, retrieved source snippets and the user's question are sent to the configured OpenAI-compatible endpoint. Content is labeled as untrusted and the model receives only bounded, read-only repository tools. Tool calls are capped at six. The provider endpoint is operator-controlled and not allowlisted; choose a trusted endpoint and follow its data-retention terms.

Sensitive path rules and credential regexes catch common `.env`, key, token, bearer, connection-string, and labeled secret forms. They are heuristic. Encoded or fragmented values, novel formats, secrets without recognizable labels, and content not retrieved by a sensitive-path rule can escape screening. A redaction count is not proof that all secrets were detected.

Prompt-injection text in READMEs or comments may still influence a model. The prompt says repository content is untrusted, the agent has no shell or arbitrary filesystem access, and citation checks discard references outside retrieved ranges. A valid citation proves only that the cited range exists in evidence retrieved for the request; it does not prove semantic support, completeness, or factual correctness.

## Operational protections and limits

- The default Compose port bindings are loopback-only, containers run as non-root, and database/repository state persists in a named volume.
- ZIP bytes, extracted bytes, import file counts, GitHub bytes, provider timeout, context size, line ranges, and tool calls are bounded.
- There is no user authentication, per-user rate limit, tenant isolation, audit log, provider endpoint allowlist, backup/restore workflow, or resource quota for a hosted service. The bounded imports do not eliminate CPU, memory, disk, or concurrency denial-of-service risks.
- Configure a small, dedicated data volume and OS-level resource limits for self-hosting. Back up the Compose volume through an operator-managed process.
- Keep `.env` out of source control and logs. Provider errors intentionally avoid returning provider response bodies or credentials.

Report security issues privately to the repository maintainers rather than posting sensitive exploit details in a public issue.
