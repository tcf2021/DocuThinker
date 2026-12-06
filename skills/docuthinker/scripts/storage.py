"""Single-user, local evidence store. Python stdlib only; never imports the web app."""

import hashlib
import json
import re
import sqlite3
import unicodedata
import uuid
from pathlib import Path


class SkillError(ValueError):
    pass


def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def bounded(value, name, limit=2000):
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise SkillError(f"{name} must be nonempty text of at most {limit} characters")
    return value.strip()


def tokens(text):
    normalized = unicodedata.normalize("NFKC", text).lower()
    out = []
    for item in re.findall(r"[\u3400-\u9fff]+|[^\W_]+", normalized):
        if re.fullmatch(r"[\u3400-\u9fff]+", item):
            out.extend(item[i : i + 2] for i in range(max(1, len(item) - 1)))
        else:
            out.append(item)
    return list(dict.fromkeys(out))


def source_quote(quote, text):
    quote = bounded(quote, "quote", 1000)
    if quote in text:
        return quote
    pattern = r"\s+".join(re.escape(p) for p in re.split(r"\s+", quote))
    match = re.search(pattern, text)
    return match[0] if match and len(match[0]) <= 1000 else None


SCHEMA = """
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS kbs(name TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS documents(
 id TEXT PRIMARY KEY, kb TEXT NOT NULL REFERENCES kbs(name), filename TEXT NOT NULL,
 sha TEXT NOT NULL, revision TEXT NOT NULL, definitions TEXT NOT NULL DEFAULT '{}',
 UNIQUE(kb, filename, sha));
CREATE TABLE IF NOT EXISTS chunks(
 id TEXT PRIMARY KEY, doc TEXT NOT NULL REFERENCES documents(id), page INTEGER NOT NULL,
 text TEXT NOT NULL, metadata TEXT NOT NULL DEFAULT '{}', provenance TEXT NOT NULL DEFAULT '{}');
CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(id UNINDEXED, terms);
CREATE TABLE IF NOT EXISTS runs(
 id TEXT PRIMARY KEY, kb TEXT NOT NULL REFERENCES kbs(name), kind TEXT NOT NULL,
 status TEXT NOT NULL DEFAULT 'running', workflow TEXT, version INTEGER,
 created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS events(
 seq INTEGER PRIMARY KEY, run TEXT NOT NULL REFERENCES runs(id), action TEXT NOT NULL,
 detail TEXT NOT NULL, created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS workflows(
 name TEXT NOT NULL, version INTEGER NOT NULL, definition TEXT NOT NULL,
 source_run TEXT NOT NULL REFERENCES runs(id), PRIMARY KEY(name,version));
CREATE TABLE IF NOT EXISTS feedback(
 run TEXT PRIMARY KEY REFERENCES runs(id), name TEXT NOT NULL, version INTEGER NOT NULL,
 outcome TEXT NOT NULL, lesson TEXT NOT NULL);
"""


class Store:
    def __init__(self, workspace):
        self.root = Path(workspace).expanduser().resolve()
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.con = sqlite3.connect(self.root / "knowledge.sqlite", timeout=15)
        self.con.row_factory = sqlite3.Row
        try:
            self.con.executescript(SCHEMA)
        except sqlite3.OperationalError as exc:
            raise SkillError(
                "Python must include SQLite FTS5; no model download is needed"
            ) from exc

    def close(self):
        self.con.close()

    def init(self, kb):
        kb = bounded(kb, "kb", 80)
        with self.con:
            self.con.execute("INSERT OR IGNORE INTO kbs VALUES(?)", (kb,))
        return {"kb": kb, "backend": "sqlite-fts5", "access": "local OS account"}

    def require_kb(self, kb):
        if not self.con.execute("SELECT 1 FROM kbs WHERE name=?", (kb,)).fetchone():
            raise SkillError("Unknown knowledge base; run init first")

    def document(self, kb, doc):
        row = self.con.execute(
            "SELECT * FROM documents WHERE kb=? AND id=?", (kb, doc)
        ).fetchone()
        if not row:
            raise SkillError("Document does not belong to this knowledge base")
        return dict(row)

    def ingest(self, kb, filename, pages):
        self.require_kb(kb)
        filename = bounded(filename, "filename", 220)
        if not pages or len(pages) > 20000:
            raise SkillError("Need 1–20000 nonempty page records")
        for item in pages:
            if (
                not isinstance(item, dict)
                or type(item.get("page")) is not int
                or item["page"] < 0
            ):
                raise SkillError("Pages must have a nonnegative integer page and text")
            bounded(item.get("text"), "page text", 2_000_000)
        if sum(len(p["text"]) for p in pages) > 20_000_000:
            raise SkillError("Extracted text exceeds the 20 million character limit")
        sha = digest(encode(pages))
        doc_id = digest(encode([kb, filename, sha]))[:24]
        existing = self.con.execute(
            "SELECT revision FROM documents WHERE id=?", (doc_id,)
        ).fetchone()
        if existing:
            return {"doc": doc_id, "revision": existing[0], "duplicate": True}
        revision = uuid.uuid4().hex
        count = 0
        with self.con:
            self.con.execute(
                "INSERT INTO documents(id,kb,filename,sha,revision) VALUES(?,?,?,?,?)",
                (doc_id, kb, filename, sha, revision),
            )
            for page in pages:
                # Overlap stays within the source page; stored evidence is never normalized.
                for start in range(0, len(page["text"]), 840):
                    part = page["text"][start : start + 1000]
                    if not part.strip():
                        continue
                    count += 1
                    chunk_id = f"{doc_id}:{count}"
                    self.con.execute(
                        "INSERT INTO chunks(id,doc,page,text) VALUES(?,?,?,?)",
                        (chunk_id, doc_id, page["page"], part),
                    )
                    self.con.execute(
                        "INSERT INTO chunks_fts VALUES(?,?)",
                        (chunk_id, " ".join(tokens(part))),
                    )
        return {
            "doc": doc_id,
            "revision": revision,
            "chunks": count,
            "duplicate": False,
        }

    def documents(self, kb):
        self.require_kb(kb)
        return [
            dict(r)
            for r in self.con.execute(
                "SELECT id,filename,revision FROM documents WHERE kb=? ORDER BY rowid",
                (kb,),
            )
        ]

    def chunks(self, kb, doc, offset=0, limit=10):
        record = self.document(kb, doc)
        if offset < 0 or not 1 <= limit <= 30:
            raise SkillError("offset must be >=0; limit must be 1–30")
        rows = self.con.execute(
            "SELECT id,page,text FROM chunks WHERE doc=? ORDER BY rowid LIMIT ? OFFSET ?",
            (doc, limit, offset),
        ).fetchall()
        return {
            "doc": doc,
            "revision": record["revision"],
            "chunks": [dict(r) for r in rows],
            "next_offset": offset + len(rows),
            "page_zero_means": "page unknown",
        }

    def metadata(self, kb, doc, proposal):
        record = self.document(kb, doc)
        if not isinstance(proposal, dict) or set(proposal) != {
            "expected_revision",
            "fields",
        }:
            raise SkillError("Metadata needs exactly expected_revision and fields")
        if proposal["expected_revision"] != record["revision"]:
            raise SkillError("Stale document revision; reload chunks and propose again")
        fields = proposal["fields"]
        if not isinstance(fields, list) or not 1 <= len(fields) <= 24:
            raise SkillError(
                "Supply 1–24 evidenced fields; omitted fields remain unchanged"
            )
        rows = {
            r["id"]: dict(r)
            for r in self.con.execute("SELECT * FROM chunks WHERE doc=?", (doc,))
        }
        definitions = json.loads(record["definitions"])
        updates = {}
        seen = set()
        reserved = {
            "owner",
            "user_id",
            "permissions",
            "allowed_kb_ids",
            "kb",
            "doc",
            "revision",
            "role",
        }
        for field in fields:
            if not isinstance(field, dict) or set(field) != {
                "key",
                "label",
                "description",
                "evidence",
            }:
                raise SkillError(
                    "Each field needs key, label, description and evidence"
                )
            key = field["key"]
            if (
                not isinstance(key, str)
                or not re.fullmatch(r"[a-z][a-z0-9_]{0,39}", key)
                or key in reserved
                or key in seen
            ):
                raise SkillError("Invalid, reserved or repeated metadata key")
            seen.add(key)
            definitions[key] = {
                "label": bounded(field["label"], "label", 80),
                "description": bounded(field["description"], "description", 400),
            }
            evidence = field["evidence"]
            if not isinstance(evidence, list) or not 1 <= len(evidence) <= 100:
                raise SkillError("Each field needs 1–100 source evidence items")
            for e in evidence:
                if not isinstance(e, dict) or set(e) != {
                    "value",
                    "chunk_id",
                    "page",
                    "quote",
                }:
                    raise SkillError("Evidence needs value, chunk_id, page and quote")
                value = bounded(e["value"], "value", 240)
                chunk = rows.get(e["chunk_id"])
                quote = source_quote(e["quote"], chunk["text"]) if chunk else None
                if (
                    not chunk
                    or type(e["page"]) is not int
                    or e["page"] != chunk["page"]
                    or not quote
                ):
                    raise SkillError(
                        f"Invalid original evidence for {key}; no fields were saved"
                    )
                # Business metadata belongs only to the cited chunk, not the whole PDF.
                entry = updates.setdefault(e["chunk_id"], {})
                entry.setdefault(key, []).append(e | {"quote": quote, "value": value})
        revision = uuid.uuid4().hex
        with self.con:
            changed = self.con.execute(
                "UPDATE documents SET revision=?,definitions=? WHERE id=? AND revision=?",
                (revision, encode(definitions), doc, record["revision"]),
            ).rowcount
            if changed != 1:
                raise SkillError("Document changed while validating metadata")
            for chunk_id, entries in updates.items():
                meta = json.loads(rows[chunk_id]["metadata"])
                provenance = json.loads(rows[chunk_id]["provenance"])
                for key, items in entries.items():
                    meta[key] = list(dict.fromkeys(e["value"] for e in items))
                    provenance[key] = items
                self.con.execute(
                    "UPDATE chunks SET metadata=?,provenance=? WHERE id=?",
                    (encode(meta), encode(provenance), chunk_id),
                )
        return {
            "doc": doc,
            "revision": revision,
            "fields": sorted(seen),
            "scope": "cited chunks",
            "notice": "Source location checked; the host agent must check semantic support.",
        }

    def catalog(self, kb):
        self.require_kb(kb)
        fields = {
            "metadata.source_file": {
                "field": "metadata.source_file",
                "label": "Source file",
                "description": "Imported filename, not an access permission",
                "operators": ["eq", "in"],
                "values": [],
            }
        }
        rows = self.con.execute(
            "SELECT d.filename,d.definitions,c.metadata FROM chunks c JOIN documents d ON c.doc=d.id WHERE d.kb=?",
            (kb,),
        )
        for row in rows:
            if row["filename"] not in fields["metadata.source_file"]["values"]:
                fields["metadata.source_file"]["values"].append(row["filename"])
            definitions = json.loads(row["definitions"])
            for key, values in json.loads(row["metadata"]).items():
                name = "attributes." + key
                field = fields.setdefault(
                    name,
                    {
                        "field": name,
                        **definitions[key],
                        "operators": ["contains_any", "contains_all"],
                        "values": [],
                    },
                )
                field["values"] = list(dict.fromkeys(field["values"] + values))
        return {"kb": kb, "scope": "chunk", "fields": list(fields.values())}

    def filter_sql(self, kb, filters):
        if not isinstance(filters, dict) or set(filters) - {"logic", "conditions"}:
            raise SkillError("Filters accept only logic and conditions, never raw SQL")
        logic = filters.get("logic", "and")
        items = filters.get("conditions", [])
        if logic not in {"and", "or"} or not isinstance(items, list) or len(items) > 16:
            raise SkillError("Invalid filter logic or too many conditions")
        registry = {x["field"]: x for x in self.catalog(kb)["fields"]}
        parts, params = [], []
        for item in items:
            if not isinstance(item, dict) or set(item) != {
                "field",
                "operator",
                "values",
            }:
                raise SkillError("A condition needs field, operator and values")
            field, op, values = item["field"], item["operator"], item["values"]
            if (
                not isinstance(field, str)
                or field not in registry
                or op not in registry[field]["operators"]
            ):
                raise SkillError(
                    "Filter field/operator is not in this knowledge base's catalog"
                )
            if not isinstance(values, list) or not 1 <= len(values) <= 24:
                raise SkillError("Need 1–24 filter values")
            values = list(
                dict.fromkeys(bounded(v, "filter value", 240) for v in values)
            )
            if op == "eq" and len(values) != 1:
                raise SkillError("eq needs one value")
            if field == "metadata.source_file":
                parts.append("d.filename IN (" + ",".join("?" for _ in values) + ")")
                params.extend(values)
            else:
                key = field.split(".", 1)[1]
                if op == "contains_all":
                    parts.append(
                        "("
                        + " AND ".join(
                            "EXISTS(SELECT 1 FROM json_each(c.metadata,?) WHERE value=?)"
                            for _ in values
                        )
                        + ")"
                    )
                    for value in values:
                        params.extend(["$." + key, value])
                else:
                    parts.append(
                        "EXISTS(SELECT 1 FROM json_each(c.metadata,?) WHERE value IN ("
                        + ",".join("?" for _ in values)
                        + "))"
                    )
                    params.extend(["$." + key, *values])
        return ("(" + f" {logic.upper()} ".join(parts) + ")" if parts else "1"), params

    def search(self, kb, query, filters=None, limit=8):
        self.require_kb(kb)
        bounded(query, "query")
        if not 1 <= limit <= 30:
            raise SkillError("Search limit must be 1–30")
        terms = tokens(query)[:64]
        if not terms:
            raise SkillError("Query has no searchable words")
        expression, parameters = self.filter_sql(kb, filters or {})
        match = " OR ".join('"' + term.replace('"', '""') + '"' for term in terms)
        sql = (
            "SELECT c.id,c.doc,c.page,c.text,c.metadata,d.filename,d.revision,bm25(chunks_fts) AS score "
            "FROM chunks_fts JOIN chunks c ON c.id=chunks_fts.id JOIN documents d ON d.id=c.doc "
            "WHERE chunks_fts MATCH ? AND d.kb=? AND "
            + expression
            + " ORDER BY score,c.id LIMIT ?"
        )
        rows = [dict(r) for r in self.con.execute(sql, [match, kb, *parameters, limit])]
        for row in rows:
            row["metadata"] = json.loads(row["metadata"])
        return {
            "backend": "sqlite-fts5",
            "retrieval": "lexical; not vector similarity",
            "filters": filters or {},
            "evidence": rows,
        }

    def run(self, run_id, kb=None, running=False):
        row = self.con.execute("SELECT * FROM runs WHERE id=?", (run_id,)).fetchone()
        if not row or (kb is not None and row["kb"] != kb):
            raise SkillError("Run does not belong to this knowledge base")
        if running and row["status"] != "running":
            raise SkillError("Run is closed; start a new run")
        return dict(row)

    def event(self, run_id, action, detail):
        with self.con:
            self.con.execute(
                "INSERT INTO events(run,action,detail) VALUES(?,?,?)",
                (run_id, action, encode(detail)),
            )

    def start(self, kb, kind="lookup", workflow=None, version=None):
        self.require_kb(kb)
        if kind not in {"lookup", "comparison", "calculation", "analysis"}:
            raise SkillError("Unknown task kind")
        if bool(workflow) != bool(version):
            raise SkillError("Workflow reuse needs both name and exact version")
        if (
            workflow
            and not self.con.execute(
                "SELECT 1 FROM workflows WHERE name=? AND version=?",
                (workflow, version),
            ).fetchone()
        ):
            raise SkillError("Unknown workflow version")
        run_id = uuid.uuid4().hex
        with self.con:
            self.con.execute(
                "INSERT INTO runs(id,kb,kind,workflow,version) VALUES(?,?,?,?,?)",
                (run_id, kb, kind, workflow, version),
            )
        return {"run": run_id, "kb": kb, "workflow": workflow, "version": version}

    def trace(self, run_id):
        run = self.run(run_id)
        run["events"] = [
            {"seq": r["seq"], "action": r["action"], "detail": json.loads(r["detail"])}
            for r in self.con.execute(
                "SELECT * FROM events WHERE run=? ORDER BY seq", (run_id,)
            )
        ]
        return run

    def verify(self, run_id, proof):
        # Keep revisions stable until the verification result is committed.
        with self.con:
            self.con.execute("BEGIN IMMEDIATE")
            return self._verify_locked(run_id, proof)

    def _verify_locked(self, run_id, proof):
        run = self.run(run_id, running=True)
        if not isinstance(proof, dict) or set(proof) != {"claims"}:
            raise SkillError("Proof needs claims only")
        claims = proof["claims"]
        if not isinstance(claims, list) or not 1 <= len(claims) <= 30:
            raise SkillError("Supply 1–30 claims")
        retrieved = {}
        for event in self.trace(run_id)["events"]:
            if event["action"] == "search":
                retrieved.update(event["detail"].get("revisions", {}))
        checked = 0
        for claim in claims:
            if not isinstance(claim, dict) or set(claim) != {"text", "evidence"}:
                raise SkillError("Each claim needs text and evidence")
            bounded(claim["text"], "claim")
            if (
                not isinstance(claim["evidence"], list)
                or not 1 <= len(claim["evidence"]) <= 30
            ):
                raise SkillError("Every claim needs source evidence")
            for e in claim["evidence"]:
                if not isinstance(e, dict) or set(e) != {"chunk_id", "page", "quote"}:
                    raise SkillError("Citation needs chunk_id, page and quote")
                row = self.con.execute(
                    "SELECT c.*,d.revision FROM chunks c JOIN documents d ON c.doc=d.id WHERE c.id=? AND d.kb=?",
                    (e["chunk_id"], run["kb"]),
                ).fetchone()
                if not row or row["revision"] != retrieved.get(e["chunk_id"]):
                    raise SkillError(
                        "Citation was not retrieved in this run, or its revision changed"
                    )
                if (
                    type(e["page"]) is not int
                    or row["page"] != e["page"]
                    or not source_quote(e["quote"], row["text"])
                ):
                    raise SkillError("Citation does not match its source page/text")
                checked += 1
        with self.con:
            self.con.execute("UPDATE runs SET status='verified' WHERE id=?", (run_id,))
            self.con.execute(
                "INSERT INTO events(run,action,detail) VALUES(?,?,?)",
                (
                    run_id,
                    "verify",
                    encode(
                        {
                            "claims": len(claims),
                            "citations": checked,
                            "proof_sha256": digest(encode(proof)),
                        }
                    ),
                ),
            )
        return {
            "run": run_id,
            "status": "verified",
            "citations": checked,
            "meaning": "Source correspondence checked; semantic correctness is the host agent's responsibility.",
        }

    def fail(self, run_id):
        self.run(run_id, running=True)
        with self.con:
            self.con.execute("UPDATE runs SET status='failed' WHERE id=?", (run_id,))
        return {"run": run_id, "status": "failed"}
