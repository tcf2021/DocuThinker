# Optional existing platform

Use when the user requests an existing DocuThinker/Milvus KB. FastAPI, MinerU,
MinIO and models run as before. This client uses stdlib HTTP, not their libraries.

## Connection and identity

Default URL is `http://127.0.0.1:8020`; override with `--url` or `DOCUTHINKER_URL`.
The terminal must reach it. Use HTTPS for remote services, or a loopback SSH tunnel.

Have the user run this in their own interactive terminal:

```bash
python3 "$CLI" --workspace "$WORKSPACE" platform-login --username cf
```

Password entry uses `getpass`, never arguments or model-visible output. A session
file is saved with mode 0600 on Unix and bound to the exact base URL. Default
server sessions last 12 hours; log in again on HTTP 401. `DOCUTHINKER_TOKEN` can
supply an existing session for automation. Never print secrets or request them
in chat. Keep session files outside the repository/skill. On Windows use a
private OS-user directory and its access controls.

## Calls

```bash
python3 "$CLI" --workspace "$WORKSPACE" platform health
python3 "$CLI" --workspace "$WORKSPACE" platform kbs
python3 "$CLI" --workspace "$WORKSPACE" platform schema
python3 "$CLI" --workspace "$WORKSPACE" platform catalog --kb KB_ID
python3 "$CLI" --workspace "$WORKSPACE" platform documents --kb KB_ID
python3 "$CLI" --workspace "$WORKSPACE" platform document --doc DOC_ID
python3 "$CLI" --workspace "$WORKSPACE" platform search --kb KB_ID --question 'Question' --filters /absolute/filters.json
python3 "$CLI" --workspace "$WORKSPACE" platform intent --kb KB_ID --question 'Question'
python3 "$CLI" --workspace "$WORKSPACE" platform ask --kb KB_ID --question 'Question'
python3 "$CLI" --workspace "$WORKSPACE" platform upload --kb KB_ID --file /absolute/source.pdf
python3 "$CLI" --workspace "$WORKSPACE" platform propose --doc DOC_ID
```

`search` uses server manual planner + search-only mode. Hermes selects filters
from the actual catalog; the backend does Embedding, Milvus filtering, retrieval
and reranking. Hermes answers. Server Intent/answer LLMs are not invoked. Read
`schema` for actual platform filters rather than assuming local storage is identical.

`intent`, `ask`, PDF upload and `propose` retain existing model behavior/cost.
`propose` is a draft; review/save in the web UI for version checking/index publishing.

Server authentication determines owner, KB and active revision. The client has
no identity override. A department mentioned in a query is not an access grant.
The platform isolates accounts; do not claim organization-wide RBAC exists.

Do not silently fall back to a local KB on a platform error. Local run/verify/learn
records apply to local sources. The server returns its own trace/citations;
use those and host review when distilling platform workflows via `skill_manage`.
