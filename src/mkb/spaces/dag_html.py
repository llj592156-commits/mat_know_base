"""Render a Research-as-Repo DAG as a standalone HTML explorer."""

import json
import re
from html import escape
from pathlib import Path
from typing import Any


MKB_INTERNAL_KEYS = {"source_project_id", "is_core_study_data"}
VALID_TIERS = {
    "T0_CPU_SECONDS",
    "T1_WORKSTATION_MINUTES",
    "T2_WORKSTATION_HOURS",
    "T3_CLUSTER_HOURS",
    "T4_HPC_DAYS",
}
TEMPLATE_PATH = Path(__file__).resolve().with_name("dag_explorer_template.html")


def strip_mkb_metadata(obj: Any) -> Any:
    """Recursively remove MKB provenance fields added by projection storage."""
    if isinstance(obj, list):
        return [strip_mkb_metadata(x) for x in obj]
    if isinstance(obj, dict):
        return {
            k: strip_mkb_metadata(v)
            for k, v in obj.items()
            if k not in MKB_INTERNAL_KEYS
        }
    return obj


def audit_dag(data: dict[str, Any]) -> dict[str, Any]:
    """Run deterministic structural checks on a Research-as-Repo DAG payload."""
    commits = data.get("commit_dag") or []
    debugs = data.get("side_branch_debugging_cases") or []
    c0 = (data.get("global_objective_mode3") or {}).get("initial_state_C0") or {}

    ids = {"C0"}
    invalid_tiers: list[str] = []
    tbd_hits: list[str] = []
    missing_parents: list[str] = []

    for c in commits:
        cid = c.get("commit_id", "?")
        ids.add(cid)
        dc = c.get("difficulty_and_compute") or {}
        if dc.get("self_compute_tier") not in VALID_TIERS:
            invalid_tiers.append(f"{cid}.self={dc.get('self_compute_tier')}")
        if dc.get("cumulative_compute_tier_from_C0") not in VALID_TIERS:
            invalid_tiers.append(f"{cid}.cum={dc.get('cumulative_compute_tier_from_C0')}")
        if re.search(r"\bTBD\b", json.dumps(c.get("verification_assertions") or {}), re.I):
            tbd_hits.append(cid)

    adj: dict[str, list[str]] = {c.get("commit_id", ""): [] for c in commits}
    indeg: dict[str, int] = {c.get("commit_id", ""): 0 for c in commits}
    for c in commits:
        cid = c.get("commit_id", "")
        for p in c.get("parent_commits") or []:
            if p not in ids:
                missing_parents.append(f"{cid}->{p}")
            elif p in adj:
                adj[p].append(cid)
                indeg[cid] += 1

    queue = [k for k, v in indeg.items() if v == 0]
    visited = 0
    while queue:
        u = queue.pop(0)
        visited += 1
        for v in adj[u]:
            indeg[v] -= 1
            if indeg[v] == 0:
                queue.append(v)

    is_acyclic = visited == len(commits)
    c0_files = c0.get("files") or []
    phantom_exts = (".npz", ".dcd", ".xtc", "xdatcar", "outcar", "vasprun.xml", "dump")
    phantom_files = [
        f for f in c0_files if any(ext in str(f).lower() for ext in phantom_exts)
    ]

    return {
        "is_acyclic": is_acyclic,
        "missing_parents": missing_parents,
        "invalid_tiers": invalid_tiers,
        "tbd_hits": tbd_hits,
        "phantom_c0_files": phantom_files,
        "commit_count": len(commits),
        "debug_count": len(debugs),
        "all_passed": (
            is_acyclic
            and not missing_parents
            and not invalid_tiers
            and not tbd_hits
            and not phantom_files
            and len(commits) > 0
        ),
    }


def render_html(raw_data: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    clean_data = strip_mkb_metadata(raw_data)
    audit = audit_dag(clean_data)
    title = (clean_data.get("repo_metadata") or {}).get("repo_id") or "Research-as-Repo"
    dag_json = json.dumps(clean_data, ensure_ascii=False).replace("</", "<\\/")
    audit_json = json.dumps(audit, ensure_ascii=False).replace("</", "<\\/")
    template = TEMPLATE_PATH.read_text(encoding="utf-8")
    replacements = {
        "__PAGE_TITLE__": escape(title),
        "__DAG_JSON__": dag_json,
        "__AUDIT_JSON__": audit_json,
    }
    html = re.sub(r"__PAGE_TITLE__|__DAG_JSON__|__AUDIT_JSON__", lambda m: replacements[m[0]], template)
    return html, audit
