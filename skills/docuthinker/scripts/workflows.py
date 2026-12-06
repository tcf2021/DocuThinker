"""Versioned procedural memory, authored by the host LLM from verified task traces."""

import json
import re
from pathlib import Path

from storage import SkillError, bounded, encode


def definition_valid(draft, observed):
    required = {"name", "description", "triggers", "steps", "pitfalls", "verification"}
    if not isinstance(draft, dict) or set(draft) != required:
        raise SkillError(
            "Workflow needs name, description, triggers, steps, pitfalls, verification"
        )
    if not isinstance(draft["name"], str) or not re.fullmatch(
        r"[a-z][a-z0-9-]{0,59}", draft["name"]
    ):
        raise SkillError("Workflow name must use lowercase letters, digits and hyphens")
    description = bounded(draft["description"], "description", 60)
    if not description.endswith(".") or "\n" in description:
        raise SkillError("Use a one-sentence description ending in a period")
    for key in ("triggers", "pitfalls", "verification"):
        values = draft[key]
        if not isinstance(values, list) or not 1 <= len(values) <= 12:
            raise SkillError(f"{key} needs 1–12 concise items")
        for value in values:
            bounded(value, key, 500)
    steps = draft["steps"]
    if not isinstance(steps, list) or not 2 <= len(steps) <= 12:
        raise SkillError("A reusable workflow needs 2–12 steps")
    allowed = {"catalog", "search", "chunks", "verify", "documents"}
    for step in steps:
        if not isinstance(step, dict) or set(step) != {"action", "instruction"}:
            raise SkillError("Each step needs action and instruction")
        if (
            not isinstance(step["action"], str)
            or step["action"] not in allowed & observed
        ):
            raise SkillError(
                "Workflow steps must refer to successful observed operations"
            )
        bounded(step["instruction"], "instruction", 800)
    actions = {step["action"] for step in steps}
    if not {"search", "verify"} <= actions:
        raise SkillError("Workflow must retain retrieval and source verification")
    # Content is still a model draft, not executable code or trusted source data.
    text = encode(draft)
    if re.search(
        r"(?i)bearer\s+\S+|sk-(?:or-v1-)?[a-z0-9_-]{12,}|gh[pousr]_[a-z0-9]{12,}", text
    ):
        raise SkillError("Remove credentials from the workflow draft")
    return draft


def learn(store, run_id, draft, expected_version=0):
    run = store.run(run_id)
    if run["status"] != "verified":
        raise SkillError("Learn only from a run whose citations passed verification")
    if store.con.execute(
        "SELECT 1 FROM feedback WHERE run=? AND outcome='failure'", (run_id,)
    ).fetchone():
        raise SkillError(
            "This run has failure feedback; validate the correction in a new run"
        )
    observed = {
        e["action"]
        for e in store.trace(run_id)["events"]
        if not e["detail"].get("error")
    }
    definition = definition_valid(draft, observed)
    with store.con:
        store.con.execute("BEGIN IMMEDIATE")
        latest = (
            store.con.execute(
                "SELECT MAX(version) FROM workflows WHERE name=?", (draft["name"],)
            ).fetchone()[0]
            or 0
        )
        if latest != expected_version:
            raise SkillError(
                "Workflow version changed; review the current version before updating"
            )
        if latest and (run["workflow"] != draft["name"] or run["version"] != latest):
            raise SkillError(
                "Update from a verified run that explicitly reused the current version"
            )
        version = latest + 1
        store.con.execute(
            "INSERT INTO workflows VALUES(?,?,?,?)",
            (draft["name"], version, encode(definition), run_id),
        )
    return {
        "name": draft["name"],
        "version": version,
        "status": "stored locally",
        "notice": "Not automatically installed. Review the generalized procedure before export.",
    }


def show(store, name, version=None):
    row = store.con.execute(
        "SELECT * FROM workflows WHERE name=? AND (? IS NULL OR version=?) ORDER BY version DESC LIMIT 1",
        (name, version, version),
    ).fetchone()
    if not row:
        raise SkillError("Unknown workflow version")
    notes = [
        dict(r)
        for r in store.con.execute(
            "SELECT outcome,lesson FROM feedback WHERE name=? AND version=? ORDER BY rowid DESC LIMIT 20",
            (row["name"], row["version"]),
        )
    ]
    return {
        "name": row["name"],
        "version": row["version"],
        "definition": json.loads(row["definition"]),
        "feedback": notes,
    }


def listing(store):
    return [
        dict(r)
        for r in store.con.execute(
            "SELECT w.name,w.version,COUNT(f.run) AS feedback_count,"
            "SUM(CASE WHEN f.outcome='success' THEN 1 ELSE 0 END) AS successful_reuses "
            "FROM workflows w LEFT JOIN feedback f ON w.name=f.name AND w.version=f.version "
            "GROUP BY w.name,w.version ORDER BY w.name,w.version"
        )
    ]


def feedback(store, run_id, outcome, lesson):
    run = store.run(run_id)
    if not run["workflow"]:
        raise SkillError("Feedback needs a run started with an exact workflow version")
    if outcome not in {"success", "failure"}:
        raise SkillError("Outcome must be success or failure")
    if (outcome == "success" and run["status"] != "verified") or (
        outcome == "failure" and run["status"] == "running"
    ):
        raise SkillError(
            "Verify successful citations or close a failed run before feedback"
        )
    lesson = bounded(lesson, "generalizable lesson", 800)
    with store.con:
        store.con.execute(
            "INSERT INTO feedback VALUES(?,?,?,?,?) ON CONFLICT(run) DO UPDATE SET outcome=excluded.outcome,lesson=excluded.lesson",
            (run_id, run["workflow"], run["version"], outcome, lesson),
        )
    return {"name": run["workflow"], "version": run["version"], "outcome": outcome}


def render_skill(workflow):
    d = workflow["definition"]
    lines = [
        "---",
        "name: " + d["name"],
        "description: " + json.dumps(d["description"], ensure_ascii=False),
        "---",
        "",
        "# " + d["name"],
        "",
        "## When to Use",
        "",
    ]
    lines.extend("- " + t for t in d["triggers"])
    lines.extend(
        [
            "",
            "## Procedure",
            "",
            "Load the `docuthinker` skill with `skill_view` first. Use its bundled CLI through `terminal`.",
            "Use the current user's workspace, knowledge base and request; never reuse a previous answer or access scope.",
            f"This procedure is version {workflow['version']}. Start a new tracked run with this exact workflow version if it is registered locally.",
            "",
            *[
                f"{i}. **{s['action']}**: {s['instruction']}"
                for i, s in enumerate(d["steps"], 1)
            ],
            "",
            "## Pitfalls",
            "",
            *["- " + t for t in d["pitfalls"]],
            "",
            "## Verification",
            "",
            *["- " + t for t in d["verification"]],
            "- Check citation correspondence with `verify`, then check semantic support separately.",
            "- Record reuse feedback. Improve a new version only after another verified run.",
            "",
        ]
    )
    return "\n".join(lines)


def export(store, name, version, output):
    workflow = show(store, name, version)
    # Feedback is workspace-private context, not part of a portable skill package.
    workflow.pop("feedback", None)
    target = Path(output).expanduser().resolve() / name
    target.mkdir(parents=True, exist_ok=False)
    (target / "SKILL.md").write_text(render_skill(workflow), encoding="utf-8")
    (target / "workflow.json").write_text(encode(workflow) + "\n", encoding="utf-8")
    return {
        "directory": str(target),
        "name": name,
        "version": workflow["version"],
        "notice": "Reviewed export only; installing into Hermes is a separate operation.",
    }
