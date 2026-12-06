"""Hermes-friendly JSON CLI. No hidden LLM calls, daemons or pip dependencies."""

import argparse
import getpass
import json
import os
import sqlite3
import sys
from pathlib import Path

import workflows
from adapters import (
    ServiceError,
    endpoint,
    file_bytes,
    mineru_check,
    platform,
    read_pages,
    request,
)
from storage import SkillError, Store, digest, encode


def json_file(path):
    try:
        return json.loads(file_bytes(path).decode("utf-8-sig"))
    except (ValueError, UnicodeDecodeError):
        raise SkillError("Input file must be valid UTF-8 JSON") from None


def parser():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--workspace", default=os.environ.get("DOCUTHINKER_WORKSPACE", ".docuthinker")
    )
    subs = p.add_subparsers(dest="command", required=True)
    cmd = subs.add_parser("mineru-check")
    cmd.add_argument(
        "--mineru-url", default=os.environ.get("MINERU_URL") or "http://127.0.0.1:8000"
    )
    for name in ("init", "documents", "catalog"):
        cmd = subs.add_parser(name)
        cmd.add_argument("--kb", default="default")
        if name != "init":
            cmd.add_argument("--run")
    cmd = subs.add_parser("ingest")
    cmd.add_argument("file")
    cmd.add_argument("--kb", default="default")
    cmd.add_argument("--mineru-url", default=os.environ.get("MINERU_URL"))
    cmd = subs.add_parser("chunks")
    cmd.add_argument("doc")
    cmd.add_argument("--kb", default="default")
    cmd.add_argument("--offset", type=int, default=0)
    cmd.add_argument("--limit", type=int, default=10)
    cmd.add_argument("--run")
    cmd = subs.add_parser("metadata")
    cmd.add_argument("doc")
    cmd.add_argument("--kb", default="default")
    cmd.add_argument("--input", required=True)
    cmd = subs.add_parser("search")
    cmd.add_argument("query")
    cmd.add_argument("--kb", default="default")
    cmd.add_argument("--filters")
    cmd.add_argument("--limit", type=int, default=8)
    cmd.add_argument("--run")
    cmd = subs.add_parser("run-start")
    cmd.add_argument("--kb", default="default")
    cmd.add_argument(
        "--kind",
        default="lookup",
        choices=["lookup", "comparison", "calculation", "analysis"],
    )
    cmd.add_argument("--workflow")
    cmd.add_argument("--version", type=int)
    for name in ("trace", "run-fail", "verify", "learn", "feedback"):
        cmd = subs.add_parser(name)
        cmd.add_argument("--run", required=True)
        if name in {"verify", "learn"}:
            cmd.add_argument("--input", required=True)
        if name == "learn":
            cmd.add_argument("--expected-version", type=int, default=0)
        if name == "feedback":
            cmd.add_argument("--outcome", choices=["success", "failure"], required=True)
            cmd.add_argument("--lesson", required=True)
    subs.add_parser("workflows")
    for name in ("workflow", "export-skill"):
        cmd = subs.add_parser(name)
        cmd.add_argument("name")
        cmd.add_argument("--version", type=int)
        if name == "export-skill":
            cmd.add_argument("--output", required=True)
    cmd = subs.add_parser("platform-login")
    cmd.add_argument(
        "--url", default=os.environ.get("DOCUTHINKER_URL", "http://127.0.0.1:8020")
    )
    cmd.add_argument("--username")
    cmd = subs.add_parser("platform")
    cmd.add_argument(
        "action",
        choices=[
            "health",
            "kbs",
            "schema",
            "catalog",
            "documents",
            "document",
            "search",
            "ask",
            "intent",
            "upload",
            "propose",
        ],
    )
    cmd.add_argument(
        "--url", default=os.environ.get("DOCUTHINKER_URL", "http://127.0.0.1:8020")
    )
    cmd.add_argument("--kb")
    cmd.add_argument("--doc")
    cmd.add_argument("--question")
    cmd.add_argument("--filters")
    cmd.add_argument("--file")
    return p


def session_path(store, base):
    return store.root / ("session-" + digest(endpoint(base))[:16] + ".json")


def run_command(store, args):
    command = args.command
    run_id = getattr(args, "run", None)
    if run_id and command in {"catalog", "documents", "chunks", "search"}:
        store.run(run_id, args.kb, running=True)
    if command == "init":
        return store.init(args.kb)
    if command == "ingest":
        store.require_kb(args.kb)
        return store.ingest(
            args.kb, Path(args.file).name, read_pages(args.file, args.mineru_url)
        )
    if command == "documents":
        result = store.documents(args.kb)
    elif command == "catalog":
        result = store.catalog(args.kb)
    elif command == "chunks":
        result = store.chunks(args.kb, args.doc, args.offset, args.limit)
    elif command == "metadata":
        return store.metadata(args.kb, args.doc, json_file(args.input))
    elif command == "search":
        filters = json_file(args.filters) if args.filters else {}
        result = store.search(args.kb, args.query, filters, args.limit)
        if run_id:
            store.event(
                run_id,
                "search",
                {
                    "query_sha256": digest(args.query),
                    "filter_fields": [
                        p["field"] for p in filters.get("conditions", [])
                    ],
                    "hits": len(result["evidence"]),
                    "revisions": {r["id"]: r["revision"] for r in result["evidence"]},
                },
            )
        return result
    elif command == "run-start":
        return store.start(args.kb, args.kind, args.workflow, args.version)
    elif command == "run-fail":
        return store.fail(run_id)
    elif command == "trace":
        return store.trace(run_id)
    elif command == "verify":
        return store.verify(run_id, json_file(args.input))
    elif command == "learn":
        return workflows.learn(
            store, run_id, json_file(args.input), args.expected_version
        )
    elif command == "workflows":
        return workflows.listing(store)
    elif command == "workflow":
        return workflows.show(store, args.name, args.version)
    elif command == "feedback":
        return workflows.feedback(store, run_id, args.outcome, args.lesson)
    elif command == "export-skill":
        return workflows.export(store, args.name, args.version, args.output)
    elif command == "platform-login":
        username = args.username or input("DocuThinker username: ")
        password = getpass.getpass("DocuThinker password: ")
        response = request(
            args.url, "/api/login", "POST", {"username": username, "password": password}
        )
        if (
            not isinstance(response, dict)
            or not isinstance(response.get("token"), str)
            or not response["token"]
        ):
            raise SkillError("Login response did not contain a session token")
        target = session_path(store, args.url)
        # O_EXCL prevents following an existing symlink. Replacement is atomic.
        temp = target.with_suffix(".tmp-" + os.urandom(8).hex())
        fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(
                encode({"url": endpoint(args.url), "token": response["token"]})
            )
        temp.replace(target)
        return {
            "logged_in": True,
            "expires_in": response.get("expires_in"),
            "token": "saved locally; not displayed",
        }
    elif command == "platform":
        path = session_path(store, args.url)
        session = json_file(path) if path.exists() else {}
        token = (
            session.get("token") if session.get("url") == endpoint(args.url) else None
        )
        if args.action == "upload" and not args.file:
            raise SkillError("Platform upload requires --file")
        return platform(
            args.action,
            base=args.url,
            kb=args.kb,
            doc=args.doc,
            question=args.question,
            payload=json_file(args.filters) if args.filters else {},
            path=args.file,
            session_token=token,
        )
    else:
        raise SkillError("Unknown command")
    if run_id:
        store.event(run_id, command, {"completed": True})
    return result


def main(argv=None):
    args = parser().parse_args(argv)
    store = None
    try:
        if args.command == "mineru-check":
            result = mineru_check(args.mineru_url)
        else:
            store = Store(args.workspace)
            result = run_command(store, args)
        print(encode({"ok": True, "result": result}))
        return 0
    except (SkillError, OSError, sqlite3.Error, TypeError, KeyError) as exc:
        error = (
            str(exc)
            if isinstance(exc, SkillError)
            else type(exc).__name__ + ": operation failed; check input and local files"
        )
        run_id = getattr(args, "run", None)
        if run_id and store:
            try:
                store.run(run_id, running=True)
                store.event(run_id, args.command, {"error": type(exc).__name__})
            except (SkillError, sqlite3.Error):
                pass
        output = {"ok": False, "error": error}
        if isinstance(exc, ServiceError):
            output["diagnostic"] = exc.diagnostic
        print(encode(output))
        return 2
    finally:
        if store:
            store.close()


if __name__ == "__main__":
    sys.exit(main())
