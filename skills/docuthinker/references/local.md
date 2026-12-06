# Local document tools

The host LLM discovers fields, plans intent and answers. The CLI makes no model
calls. Responses are JSON `{ok,result}` or `{ok:false,error}`. `--workspace` goes
before the subcommand. Use absolute paths for CLI, workspace and input files.

## Ingestion

```bash
python3 "$CLI" --workspace "$WORKSPACE" init --kb research
python3 "$CLI" --workspace "$WORKSPACE" ingest /absolute/document.md --kb research
python3 "$CLI" --workspace "$WORKSPACE" ingest /absolute/source.pdf --kb research --mineru-url http://127.0.0.1:8000
python3 "$CLI" --workspace "$WORKSPACE" documents --kb research
python3 "$CLI" --workspace "$WORKSPACE" chunks DOC_ID --kb research --offset 0 --limit 10
```

Accept UTF-8 `.txt`/`.md`; JSON `{"pages":[{"page":1,"text":"Original page text"}]}`;
or saved MinerU single-document `/file_parse` JSON. Plain text uses unknown page 0.
MinerU zero-based `page_idx` becomes one-based page. Images are not indexed;
inspect them with the host's file/vision tools when necessary. MinerU runs
separately; the helper does not install it. Use loopback/tunneled URLs or HTTPS.
The adapter refuses redirects.

Before the first PDF upload, or after a connection error, check the exact API
from the same terminal that runs the helper:

```bash
python3 "$CLI" mineru-check --mineru-url http://127.0.0.1:8000
```

This sends only GET `/openapi.json`, with a 10-second socket timeout; it does not
upload files, initialize a workspace or validate the pipeline/model cache.
Require the advertised POST `/file_parse` route before claiming compatibility.
If OpenAPI is disabled, confirm the endpoint from the service's actual docs;
a missing OpenAPI endpoint alone does not prove the parsing API is absent.

Service failures keep exit code 2 and add `diagnostic.code`, elapsed seconds and
the configured socket timeout when a request failed. Distinguish
`CONNECTION_REFUSED`, `DNS_ERROR`, `TIMEOUT`, `HTTP_ERROR` and TLS errors. The PDF
socket timeout is already 1800 seconds; it is not a total execution deadline.
A timeout does not prove the server stopped processing. Do not blindly repeat
uploads. Inspect the service terminal and confirm readiness first. Do not infer
GPU/cache failure from a network error. When the API runs on Windows and the
helper in WSL, verify both sides: their loopback addresses may differ in NAT
mode. Use an existing local tunnel or mirrored networking; keep endpoint and
certificate validation enabled. Do not substitute author JSON for a failed PDF
parse without explicitly switching the test path and reporting it.

Input is limited to 50 MiB; extracted text to 20 million characters. Chunks use
1,000 characters with 160-character overlap within page boundaries. Duplicate
content+filename+KB is idempotent. Changed content becomes a new document; select
the intended version explicitly. Keep original PDFs/images: local storage
retains extracted text and Metadata, not every source artifact.

## LLM Metadata output

Read chunk pages using `next_offset` until empty. Process sources needed for the
task; state which remain unexamined. Use keys discovered from the current content,
not a predefined domain dictionary. Write a proposal with the host's file tool:

```json
{
  "expected_revision": "COPY_CURRENT_REVISION",
  "fields": [{
    "key": "department",
    "label": "部门",
    "description": "当前片段明确提及的部门；不表示用户权限",
    "evidence": [{
      "value": "研发部",
      "chunk_id": "COPY_ACTUAL_CHUNK_ID",
      "page": 1,
      "quote": "COPY_A_CONTIGUOUS_ORIGINAL_QUOTE"
    }]
  }]
}
```

```bash
python3 "$CLI" --workspace "$WORKSPACE" metadata DOC_ID --kb research --input /absolute/proposal.json
python3 "$CLI" --workspace "$WORKSPACE" catalog --kb research
```

Use generic snake_case keys and string values. Unknown values are omitted.
Quotes must exist in that chunk/page; only existing whitespace runs may differ.
Do not splice quotes or rewrite tables. Code validates source location/types;
the model must check whether the quote supports the value's meaning.
Successful updates return a new revision: use it for the next proposal.
Each cited chunk/key's values are replaced; uncited keys/chunks remain unchanged.
Any invalid evidence rejects the whole proposal atomically. Access-related keys
are reserved and cannot be supplied by the model.

## Intent and retrieval

Read the current catalog's fields, descriptions, operators and known values.
Use the question + relevant history to identify objects, needed evidence and
explicit scope. Local identity is the OS user, not an LLM-inferred department.
Clarify only if missing scope materially changes the answer.

```bash
python3 "$CLI" --workspace "$WORKSPACE" run-start --kb research --kind comparison
python3 "$CLI" --workspace "$WORKSPACE" catalog --kb research --run RUN_ID
python3 "$CLI" --workspace "$WORKSPACE" search 'retrieval wording' --kb research --run RUN_ID --limit 8
```

For a catalog-backed constraint supported by the query/context, write:

```json
{"logic":"and","conditions":[
  {"field":"attributes.department","operator":"contains_any","values":["研发部"]}
]}
```

```bash
python3 "$CLI" --workspace "$WORKSPACE" search 'retrieval wording' --kb research --filters /absolute/filters.json --run RUN_ID
```

Attributes support `contains_any`/`contains_all`; `metadata.source_file` supports
`eq`/`in`. Filters execute before top-k. Values are SQL parameters; unknown
fields/operators fail. Explicit constraints are never automatically relaxed.
Chinese bigrams and normalized words use FTS5/BM25; lower scores rank earlier.
These are lexical scores, not embedding similarity scores.

The supported run kinds are `lookup`, `comparison`, `calculation`, and `analysis`;
use `lookup` for material-list questions rather than inventing a domain-specific kind.

## Citation verification

Use IDs returned by tracked search and write:

```json
{"claims":[{"text":"A supported conclusion.","evidence":[
  {"chunk_id":"COPY_RETRIEVED_ID","page":1,"quote":"COPY_ORIGINAL_QUOTE"}
]}]}
```

```bash
python3 "$CLI" --workspace "$WORKSPACE" verify --run RUN_ID --input /absolute/claims.json
python3 "$CLI" --workspace "$WORKSPACE" trace --run RUN_ID
```

Success closes the run as `verified`. Rejection leaves it open for correction.
The checker requires retrieval in this run, unchanged revisions, matching pages
and original quotes. It does not prove entailment, applicability or arithmetic;
check those yourself. If unanswerable, `run-fail --run RUN_ID` and state the gap.
