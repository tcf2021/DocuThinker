"""Offline integration tests for the installable skill, using only unittest/stdlib."""

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "skills/docuthinker/scripts"
sys.path.insert(0, str(SCRIPTS))

import adapters
import docuthinker
import workflows
from storage import SkillError, Store, source_quote

sys.path.insert(0, str(ROOT / "scripts"))
import install_skill


class SkillTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.tmp.name) / "workspace")
        self.store.init("demo")
        self.store.init("other")
        self.doc = self.store.ingest(
            "demo",
            "policy.json",
            [
                {"page": 1, "text": "研发部差旅报销需要发票和审批单。档案保留 30 天。"},
                {"page": 2, "text": "财务部培训报销需要收据。档案保留 90 天。"},
            ],
        )
        self.chunks = self.store.chunks("demo", self.doc["doc"])["chunks"]

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def proposal(self, value="研发部", chunk=None):
        chunk = chunk or self.chunks[0]
        return {
            "expected_revision": self.store.document("demo", self.doc["doc"])[
                "revision"
            ],
            "fields": [
                {
                    "key": "department",
                    "label": "部门",
                    "description": "本段明确提及的部门，不代表权限",
                    "evidence": [
                        {
                            "value": value,
                            "chunk_id": chunk["id"],
                            "page": chunk["page"],
                            "quote": chunk["text"],
                        }
                    ],
                }
            ],
        }

    def cli(self, *args):
        stream = io.StringIO()
        with contextlib.redirect_stdout(stream):
            code = docuthinker.main(["--workspace", str(self.store.root), *args])
        return code, json.loads(stream.getvalue())

    def verified_run(self, workflow=None, version=None):
        run = self.store.start("demo", workflow=workflow, version=version)["run"]
        code, output = self.cli("catalog", "--kb", "demo", "--run", run)
        self.assertEqual(code, 0, output)
        code, output = self.cli(
            "search", "研发部差旅发票", "--kb", "demo", "--run", run
        )
        self.assertEqual(code, 0, output)
        row = output["result"]["evidence"][0]
        proof = {
            "claims": [
                {
                    "text": "需要发票。",
                    "evidence": [
                        {
                            "chunk_id": row["id"],
                            "page": row["page"],
                            "quote": row["text"],
                        }
                    ],
                }
            ]
        }
        self.store.verify(run, proof)
        return run, proof

    @staticmethod
    def draft():
        return {
            "name": "policy-materials",
            "description": "Find policy requirements with checked citations.",
            "triggers": ["A user asks which supporting materials a policy requires."],
            "steps": [
                {
                    "action": "catalog",
                    "instruction": "Inspect the current field catalog.",
                },
                {
                    "action": "search",
                    "instruction": "Retrieve the requested entity and applicable policy separately.",
                },
                {
                    "action": "verify",
                    "instruction": "Check every conclusion against its original evidence.",
                },
            ],
            "pitfalls": ["A mention is not proof of applicability."],
            "verification": ["Check the policy scope and all source locations."],
        }

    def test_chinese_search_pages_and_duplicate(self):
        result = self.store.search("demo", "差旅报销材料 发票")
        self.assertEqual(result["evidence"][0]["page"], 1)
        self.assertEqual(result["backend"], "sqlite-fts5")
        duplicate = self.store.ingest(
            "demo",
            "policy.json",
            [{"page": x["page"], "text": x["text"]} for x in self.chunks],
        )
        self.assertTrue(duplicate["duplicate"])

    def test_unknown_page_is_not_invented(self):
        doc = self.store.ingest(
            "demo", "notes.md", [{"page": 0, "text": "独特术语 ZetaBeacon"}]
        )
        self.assertEqual(self.store.chunks("demo", doc["doc"])["chunks"][0]["page"], 0)

    def test_metadata_is_chunk_scoped(self):
        self.store.metadata("demo", self.doc["doc"], self.proposal())
        filters = {
            "conditions": [
                {
                    "field": "attributes.department",
                    "operator": "contains_any",
                    "values": ["研发部"],
                }
            ]
        }
        results = self.store.search("demo", "报销 档案", filters)["evidence"]
        self.assertEqual([r["page"] for r in results], [1])
        self.assertIn(
            "attributes.department",
            [x["field"] for x in self.store.catalog("demo")["fields"]],
        )
        self.assertNotIn(
            "attributes.department",
            [x["field"] for x in self.store.catalog("other")["fields"]],
        )

    def test_metadata_atomic_failure_and_stale_revision(self):
        proposal = self.proposal()
        bad = json.loads(json.dumps(proposal))
        bad["fields"][0]["evidence"].append(
            {
                "value": "财务部",
                "chunk_id": self.chunks[1]["id"],
                "page": 2,
                "quote": "不存在的文字",
            }
        )
        with self.assertRaises(SkillError):
            self.store.metadata("demo", self.doc["doc"], bad)
        self.assertEqual(len(self.store.catalog("demo")["fields"]), 1)
        self.store.metadata("demo", self.doc["doc"], proposal)
        with self.assertRaises(SkillError):
            self.store.metadata("demo", self.doc["doc"], proposal)

    def test_metadata_rejects_reserved_and_cross_document(self):
        for key in ("owner", "permissions", 'x"] OR 1=1 --'):
            p = self.proposal()
            p["fields"][0]["key"] = key
            with self.assertRaises(SkillError):
                self.store.metadata("demo", self.doc["doc"], p)
        foreign = self.store.ingest(
            "other", "private.txt", [{"page": 1, "text": "研发部"}]
        )
        p = self.proposal(chunk=self.store.chunks("other", foreign["doc"])["chunks"][0])
        with self.assertRaises(SkillError):
            self.store.metadata("demo", self.doc["doc"], p)

    def test_source_quote_only_relaxes_whitespace(self):
        self.assertEqual(source_quote("保留 30 天", "保留\n30\t天"), "保留\n30\t天")
        self.assertIsNone(source_quote("保留 90 天", "保留 30 天"))
        self.assertIsNone(source_quote("保留30天", "保留 30 天"))

    def test_filters_parameters_and_explicit_empty_results(self):
        self.store.metadata("demo", self.doc["doc"], self.proposal())
        for value in ['研发部") OR 1=1 --', "不存在的部门"]:
            filters = {
                "conditions": [
                    {
                        "field": "attributes.department",
                        "operator": "contains_any",
                        "values": [value],
                    }
                ]
            }
            self.assertEqual(self.store.search("demo", "档案", filters)["evidence"], [])
        with self.assertRaises(SkillError):
            self.store.search("demo", "档案", {"sql": "1=1"})
        with self.assertRaises(SkillError):
            self.store.search(
                "demo",
                "档案",
                {
                    "conditions": [
                        {"field": "owner", "operator": "eq", "values": ["other"]}
                    ]
                },
            )

    def test_filter_happens_before_top_k(self):
        self.store.metadata(
            "demo", self.doc["doc"], self.proposal("财务部", self.chunks[1])
        )
        filters = {
            "conditions": [
                {
                    "field": "attributes.department",
                    "operator": "contains_all",
                    "values": ["财务部"],
                }
            ]
        }
        rows = self.store.search("demo", "研发部差旅发票档案", filters, 1)["evidence"]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["page"], 2)

    def test_knowledge_base_isolation(self):
        self.store.ingest(
            "other", "private.md", [{"page": 1, "text": "发票 topsecret"}]
        )
        self.assertEqual(self.store.search("demo", "topsecret")["evidence"], [])
        with self.assertRaises(SkillError):
            self.store.chunks("other", self.doc["doc"])
        run = self.store.start("other")["run"]
        code, output = self.cli("search", "发票", "--kb", "demo", "--run", run)
        self.assertEqual(code, 2, output)

    def test_verified_trace_contains_no_document_text(self):
        run, _ = self.verified_run()
        trace = self.store.trace(run)
        self.assertEqual(trace["status"], "verified")
        self.assertNotIn("发票", json.dumps(trace, ensure_ascii=False))
        self.assertEqual(
            [e["action"] for e in trace["events"]], ["catalog", "search", "verify"]
        )

    def test_verify_rejects_unretrieved_or_changed_sources(self):
        run = self.store.start("demo")["run"]
        e = {
            "chunk_id": self.chunks[0]["id"],
            "page": 1,
            "quote": self.chunks[0]["text"],
        }
        proof = {"claims": [{"text": "需要发票", "evidence": [e]}]}
        with self.assertRaises(SkillError):
            self.store.verify(run, proof)
        self.cli("search", "发票", "--kb", "demo", "--run", run)
        self.store.metadata("demo", self.doc["doc"], self.proposal())
        with self.assertRaises(SkillError):
            self.store.verify(run, proof)

    def test_verify_wrong_page_and_fake_quote(self):
        run = self.store.start("demo")["run"]
        self.cli("search", "发票", "--kb", "demo", "--run", run)
        for page, quote in [(99, self.chunks[0]["text"]), (1, "这不是原文")]:
            with self.assertRaises(SkillError):
                self.store.verify(
                    run,
                    {
                        "claims": [
                            {
                                "text": "需要发票",
                                "evidence": [
                                    {
                                        "chunk_id": self.chunks[0]["id"],
                                        "page": page,
                                        "quote": quote,
                                    }
                                ],
                            }
                        ]
                    },
                )
        self.assertEqual(self.store.run(run)["status"], "running")

    def test_learn_reuse_feedback_and_versioned_improvement(self):
        run, _ = self.verified_run()
        self.assertEqual(workflows.learn(self.store, run, self.draft())["version"], 1)
        reused, _ = self.verified_run("policy-materials", 1)
        workflows.feedback(
            self.store,
            reused,
            "success",
            "Keep separate searches for object facts and policies.",
        )
        updated = self.draft()
        updated["pitfalls"].append("Check effective dates separately from event dates.")
        self.assertEqual(workflows.learn(self.store, reused, updated, 1)["version"], 2)
        self.assertEqual(
            len(
                workflows.show(self.store, "policy-materials", 1)["definition"][
                    "pitfalls"
                ]
            ),
            1,
        )
        self.assertEqual(workflows.listing(self.store)[0]["successful_reuses"], 1)
        exported = workflows.export(
            self.store, "policy-materials", 2, Path(self.tmp.name) / "exports"
        )
        text = (Path(exported["directory"]) / "SKILL.md").read_text()
        self.assertIn("## Verification", text)
        self.assertNotIn(self.chunks[0]["text"], text)
        with self.assertRaises(FileExistsError):
            workflows.export(
                self.store, "policy-materials", 2, Path(self.tmp.name) / "exports"
            )

    def test_failed_or_unobserved_procedures_are_not_learned(self):
        run = self.store.start("demo")["run"]
        self.store.fail(run)
        with self.assertRaises(SkillError):
            workflows.learn(self.store, run, self.draft())
        verified, _ = self.verified_run()
        draft = self.draft()
        draft["steps"].insert(
            0, {"action": "shell", "instruction": "Execute arbitrary shell text"}
        )
        with self.assertRaises(SkillError):
            workflows.learn(self.store, verified, draft)

    def test_failed_feedback_visible_and_blocks_learning_from_that_run(self):
        first, _ = self.verified_run()
        workflows.learn(self.store, first, self.draft())
        second, _ = self.verified_run("policy-materials", 1)
        workflows.feedback(
            self.store,
            second,
            "failure",
            "Check the exception clause before answering.",
        )
        self.assertEqual(
            workflows.show(self.store, "policy-materials")["feedback"][0]["outcome"],
            "failure",
        )
        with self.assertRaises(SkillError):
            workflows.learn(self.store, second, self.draft(), 1)

    def test_metadata_correction_replaces_only_cited_chunk_values(self):
        self.store.metadata("demo", self.doc["doc"], self.proposal())
        correction = self.proposal("研发部门")
        self.store.metadata("demo", self.doc["doc"], correction)
        values = next(
            f["values"]
            for f in self.store.catalog("demo")["fields"]
            if f["field"] == "attributes.department"
        )
        self.assertEqual(values, ["研发部门"])

    def test_install_is_self_contained_and_update_backs_up(self):
        target = Path(self.tmp.name) / "profile/skills/docuthinker"
        installed, backup = install_skill.install(target)
        self.assertIsNone(backup)
        with self.assertRaises(ValueError):
            install_skill.install(target)
        (target / "custom-note.txt").write_text("local customization")
        installed, backup = install_skill.install(target, update=True)
        self.assertTrue((backup / "custom-note.txt").exists())
        self.assertFalse((installed / "custom-note.txt").exists())
        self.assertNotEqual(backup.parent, target.parent)
        result = subprocess.run(
            [sys.executable, "-S", str(installed / "scripts/docuthinker.py"), "--help"],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_skill_has_progressive_references_and_no_optional_imports(self):
        skill = (ROOT / "skills/docuthinker/SKILL.md").read_text(encoding="utf-8")
        for heading in (
            "## When to Use",
            "## Procedure",
            "## Pitfalls",
            "## Verification",
        ):
            self.assertIn(heading, skill)
        for name in ("local.md", "learning.md", "platform.md"):
            self.assertTrue((ROOT / "skills/docuthinker/references" / name).is_file())
        self.assertNotIn("TODO", skill)

    def test_cli_stdlib_only_subprocess(self):
        result = subprocess.run(
            [
                sys.executable,
                "-S",
                str(SCRIPTS / "docuthinker.py"),
                "--workspace",
                str(self.store.root),
                "search",
                "差旅发票",
                "--kb",
                "demo",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(json.loads(result.stdout)["result"]["evidence"])

    def test_platform_payload_uses_server_auth_and_manual_search(self):
        with (
            patch.dict(os.environ, {"DOCUTHINKER_TOKEN": "session-secret"}),
            patch.object(adapters, "request", return_value={"ok": True}) as call,
        ):
            adapters.platform("search", kb="kb1", question="requirements")
            args = call.call_args.args
            self.assertEqual(args[3]["planner"], "manual")
            self.assertEqual(args[3]["mode"], "search")
            self.assertNotIn("owner", args[3])
            self.assertEqual(args[4], "session-secret")

    def test_mineru_pages_keep_tables_and_page_numbers(self):
        data = {
            "results": {
                "document": {
                    "content_list": json.dumps(
                        [
                            {"page_idx": 0, "type": "text", "text": "档案规则"},
                            {
                                "page_idx": 1,
                                "type": "table",
                                "table_body": "<table><tr><td>校准数据</td><td>75 天</td></tr></table>",
                            },
                        ]
                    )
                }
            }
        }
        pages = adapters.mineru_pages(data)
        self.assertEqual([p["page"] for p in pages], [1, 2])
        self.assertIn("校准数据 | 75 天", pages[1]["text"])

    def test_pdf_needs_explicit_mineru_endpoint(self):
        path = Path(self.tmp.name) / "source.pdf"
        path.write_bytes(b"%PDF-1.7 demo")
        with self.assertRaises(SkillError):
            adapters.read_pages(path)
        with patch.object(
            adapters, "request", return_value={"results": {"x": {"md_content": "test"}}}
        ) as call:
            pages = adapters.read_pages(path, "http://127.0.0.1:8000")
            self.assertEqual(pages[0]["page"], 0)
            self.assertIn(b"pipeline", call.call_args.args[3])

    def test_cross_origin_redirect_never_forwards_credentials(self):
        seen = []

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                seen.append(self.path)
                self.send_response(302)
                self.send_header("Location", "/stolen")
                self.end_headers()

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            with self.assertRaisesRegex(SkillError, "HTTP 302"):
                adapters.request(
                    f"http://127.0.0.1:{server.server_port}", "/health", token="secret"
                )
        finally:
            server.shutdown()
            server.server_close()
            worker.join()
        self.assertEqual(seen, ["/health"])


if __name__ == "__main__":
    unittest.main()
