"""
Export projection data into mat_agent_bench (MATTER v5) task YAML directories.

Reads `qa_benchmark` purpose projections whose payload follows the
`mat_bench_v5_qa` (or legacy `computational_materials_qa`) schema and writes one
self-contained task directory per question:

    <out_dir>/<id>/question.yaml

ready to drop directly into `mat_agent_bench/question_bank/`.

Each emitted question is normalized to satisfy MATTER v5 `QuestionItem`
constraints (valid `task_type`, non-empty `capabilities`, valid 6-domain
`domain`, valid `difficulty`, deduplicated canonical `tags`, and consistent
`reference_answers` / `scoring_checklist` keys). Internal-only fields such as
`source_evidence` and `source_project_id` are stripped.
"""

from __future__ import annotations

import logging
import re
import uuid
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import yaml

from mkb.db.engine import SyncSessionLocal
from mkb.db.models import Projection, Space

logger = logging.getLogger(__name__)


# Top-level YAML keys, in mat_agent_bench v5 preferred order.
MAT_AGENT_BENCH_FIELDS: tuple[str, ...] = (
    "id",
    "task_type",
    "capabilities",
    "domain",
    "difficulty",
    "intent",
    "human_prompt_seed",
    "tags",
    "data_files",
    "reference_answers",
    "scoring_checklist",
)

_VALID_TASK_TYPES: frozenset[str] = frozenset(
    {
        "search_and_interpretation",
        "simulation",
        "materials_design_and_discovery",
        "material_characterization",
        "synthesis_and_experiment_design",
        "end_to_end_research",
    }
)

_VALID_CAPABILITIES: frozenset[str] = frozenset(
    {
        "scientific_reasoning",
        "tool_utilization",
        "workflow_orchestration",
        "data_handling",
        "structure_manipulation",
        "scientific_grounding",
    }
)

_LEGACY_CAPABILITY_MAP: dict[str, tuple[str, list[str]]] = {
    "input_generation": ("simulation", ["tool_utilization", "workflow_orchestration"]),
    "structure_retrieval": ("search_and_interpretation", ["tool_utilization", "scientific_grounding"]),
    "structure_construction": ("simulation", ["structure_manipulation", "tool_utilization"]),
    "workflow_orchestration": ("simulation", ["workflow_orchestration", "tool_utilization"]),
    "batch_processing": ("simulation", ["data_handling", "workflow_orchestration"]),
    "data_diagnosis": ("material_characterization", ["data_handling", "scientific_reasoning"]),
    "execution_contract": ("simulation", ["tool_utilization", "data_handling"]),
    "scientific_analysis": ("simulation", ["scientific_reasoning", "data_handling"]),
    "safety_refusal": ("simulation", ["scientific_reasoning", "scientific_grounding"]),
}

_VALID_DOMAINS: frozenset[str] = frozenset(
    {"battery", "catalysis", "polymer", "alloy", "semiconductor", "agnostic"}
)

_ENGINE_TO_TAG: dict[str, str] = {
    "vasp": "eng_vasp",
    "abacus": "eng_abacus",
    "lammps": "eng_lammps",
    "gpumd": "eng_gpumd",
    "gromacs": "eng_gromacs",
    "cp2k": "eng_cp2k",
    "pymatgen": "code_pymatgen",
    "ase": "code_ase",
    "dpgen": "code_dpgen",
}

_VALID_DIFFICULTIES: frozenset[str] = frozenset({"easy", "medium", "hard"})

_VERIFY_ALIASES: dict[str, str] = {
    "token_budget_total": "token_budget",
}

# Internal-only keys to strip from any emitted item / sub-item.
_STRIPPED_KEYS: frozenset[str] = frozenset(
    {"source_evidence", "source_project_id", "is_core_study_data"}
)

_SAFE_ID_RE = re.compile(r"[^A-Za-z0-9_.-]")


class QABenchExportError(RuntimeError):
    """Raised when a projection cannot be exported into mat_agent_bench YAML."""


# ── YAML helpers ────────────────────────────────────────────────────────────


def _literal_str_representer(dumper: yaml.Dumper, data: str):
    """Render multi-line strings with the literal block style for readability."""
    if "\n" in data:
        return dumper.represent_scalar("tag:yaml.org,2002:str", data, style="|")
    return dumper.represent_scalar("tag:yaml.org,2002:str", data)


class _BenchDumper(yaml.SafeDumper):
    """Dumper that preserves dict insertion order and uses literal blocks for prose."""


_BenchDumper.add_representer(str, _literal_str_representer)


def _dump_yaml(payload: dict) -> str:
    return yaml.dump(
        payload,
        Dumper=_BenchDumper,
        sort_keys=False,
        allow_unicode=True,
        default_flow_style=False,
        width=100,
    )


# ── Cleanup & v5 normalization helpers ──────────────────────────────────────


def _scrub(value: Any) -> Any:
    """Recursively drop internal-only keys from extracted data."""
    if isinstance(value, dict):
        return {k: _scrub(v) for k, v in value.items() if k not in _STRIPPED_KEYS}
    if isinstance(value, list):
        return [_scrub(v) for v in value]
    return value


def _safe_filename(question_id: str) -> str:
    sanitized = _SAFE_ID_RE.sub("_", question_id.strip())
    return sanitized or "unnamed"


def _coerce_questions(data: Any) -> list[dict]:
    """Extract the `questions` list from a projection payload, tolerant of shape drift."""
    if isinstance(data, list):
        return [q for q in data if isinstance(q, dict)]
    if not isinstance(data, dict):
        return []
    for key in ("questions", "qa_pairs", "items"):
        candidate = data.get(key)
        if isinstance(candidate, list):
            return [q for q in candidate if isinstance(q, dict)]
    return []


def _normalize_capabilities(raw_caps: Any, legacy_cap: str | None) -> list[str]:
    caps: list[str] = []
    items = raw_caps if isinstance(raw_caps, list) else ([raw_caps] if isinstance(raw_caps, str) else [])
    for item in items:
        s = str(item).strip().lower()
        if s in _VALID_CAPABILITIES and s not in caps:
            caps.append(s)
        elif s in _LEGACY_CAPABILITY_MAP:
            for mapped in _LEGACY_CAPABILITY_MAP[s][1]:
                if mapped not in caps:
                    caps.append(mapped)
    if not caps and legacy_cap:
        lc = legacy_cap.strip().lower()
        if lc in _VALID_CAPABILITIES:
            caps.append(lc)
        elif lc in _LEGACY_CAPABILITY_MAP:
            caps.extend(_LEGACY_CAPABILITY_MAP[lc][1])
    return caps or ["scientific_reasoning"]


def _normalize_task_type(raw_task_type: Any, legacy_cap: str | None) -> str:
    if isinstance(raw_task_type, str):
        tt = raw_task_type.strip().lower()
        if tt in _VALID_TASK_TYPES:
            return tt
    if legacy_cap and legacy_cap.strip().lower() in _LEGACY_CAPABILITY_MAP:
        return _LEGACY_CAPABILITY_MAP[legacy_cap.strip().lower()][0]
    return "simulation"


def _normalize_domain(raw_domain: Any, extra_tags: list[str]) -> str:
    d = str(raw_domain or "agnostic").strip().lower()
    if d in _VALID_DOMAINS:
        return d
    if d in _ENGINE_TO_TAG:
        extra_tags.append(_ENGINE_TO_TAG[d])
    elif "batter" in d or "electrolyte" in d or "li-ion" in d:
        return "battery"
    elif "catal" in d or "her" in d or "co2" in d:
        return "catalysis"
    elif "polymer" in d:
        return "polymer"
    elif "alloy" in d or "hea" in d:
        return "alloy"
    elif "semicond" in d or "band" in d:
        return "semiconductor"
    return "agnostic"


def _normalize_difficulty(raw_diff: Any) -> str:
    d = str(raw_diff or "medium").strip().lower()
    return d if d in _VALID_DIFFICULTIES else "medium"


def _normalize_checklist(raw_checklist: Any, fallback_cap: str) -> list[dict]:
    if not isinstance(raw_checklist, list):
        return []
    out: list[dict] = []
    for item in raw_checklist:
        if not isinstance(item, dict):
            continue
        cleaned = dict(item)
        verify = str(cleaned.get("verify", "")).strip()
        if verify in _VERIFY_ALIASES:
            cleaned["verify"] = _VERIFY_ALIASES[verify]
        cap = cleaned.get("capability")
        if cap is not None:
            cap_str = str(cap).strip().lower()
            if cap_str not in _VALID_CAPABILITIES:
                if cap_str in _LEGACY_CAPABILITY_MAP:
                    cleaned["capability"] = _LEGACY_CAPABILITY_MAP[cap_str][1][0]
                else:
                    cleaned["capability"] = fallback_cap
        else:
            cleaned["capability"] = fallback_cap
        if "weight" not in cleaned or cleaned["weight"] is None:
            cleaned["weight"] = 0.5
        out.append(cleaned)
    return out


def _format_question(raw: dict) -> dict:
    """Scrub internal keys, normalize to MATTER v5 QuestionItem shape, and order fields."""
    cleaned = _scrub(raw)
    legacy_cap = cleaned.get("capability") if isinstance(cleaned.get("capability"), str) else None

    capabilities = _normalize_capabilities(cleaned.get("capabilities"), legacy_cap)
    task_type = _normalize_task_type(cleaned.get("task_type"), legacy_cap)
    extra_tags: list[str] = []
    domain = _normalize_domain(cleaned.get("domain"), extra_tags)
    difficulty = _normalize_difficulty(cleaned.get("difficulty"))

    raw_tags = cleaned.get("tags") if isinstance(cleaned.get("tags"), list) else []
    forbidden = set(capabilities) | {domain}
    tags: list[str] = []
    seen_tags: set[str] = set()
    for t in list(raw_tags) + extra_tags:
        ts = str(t).strip()
        if not ts or ts in forbidden or ts in seen_tags:
            continue
        seen_tags.add(ts)
        tags.append(ts)

    data_files = cleaned.get("data_files")
    if not isinstance(data_files, list):
        data_files = []

    ref_answers = cleaned.get("reference_answers")
    if not isinstance(ref_answers, list):
        ref_answers = []

    checklist = _normalize_checklist(cleaned.get("scoring_checklist"), capabilities[0])

    normalized = {
        "id": cleaned.get("id"),
        "task_type": task_type,
        "capabilities": capabilities,
        "domain": domain,
        "difficulty": difficulty,
        "intent": cleaned.get("intent", ""),
        "human_prompt_seed": cleaned.get("human_prompt_seed", ""),
        "tags": tags,
        "data_files": data_files,
        "reference_answers": ref_answers,
        "scoring_checklist": checklist,
    }
    return {k: normalized[k] for k in MAT_AGENT_BENCH_FIELDS if normalized[k] is not None}


def _validate_question(q: dict, *, index: int) -> list[str]:
    """Return non-fatal validation warnings for a formatted v5 question."""
    warnings: list[str] = []
    qid = q.get("id") or f"index={index}"
    for req in ("id", "task_type", "capabilities", "domain", "intent", "human_prompt_seed"):
        if not q.get(req):
            warnings.append(f"{qid}: missing required field '{req}'")
    checklist = q.get("scoring_checklist") or []
    if not checklist:
        warnings.append(f"{qid}: scoring_checklist is empty")
    ref_keys = {
        r.get("key") for r in (q.get("reference_answers") or []) if isinstance(r, dict)
    }
    for item in checklist:
        if not isinstance(item, dict):
            continue
        cid = item.get("id")
        verify = item.get("verify")
        if verify and verify not in {"llm_binary_judge", "no_retries"} and cid not in ref_keys:
            warnings.append(
                f"{qid}: checklist item '{cid}' (verify={verify}) has no matching reference_answers key"
            )
    return warnings


# ── Public export entrypoints ───────────────────────────────────────────────


def export_projection_to_yaml(
    projection_id: str | uuid.UUID,
    out_dir: str | Path,
    *,
    overwrite: bool = False,
) -> dict:
    """Export a single projection's questions to mat_agent_bench v5 directories.

    Files are written to `<out_dir>/<id>/question.yaml`.
    """
    pid = uuid.UUID(str(projection_id))
    out_root = Path(out_dir)

    with SyncSessionLocal() as session:
        projection = session.query(Projection).filter_by(projection_id=pid).first()
        if not projection:
            raise QABenchExportError(f"Projection {projection_id} not found.")
        space = session.query(Space).filter_by(space_id=projection.space_id).first()
        space_purpose = getattr(space, "purpose", None) if space else None
        space_name = space.name if space else None
        data = projection.data or {}

    if space_purpose and space_purpose != "qa_benchmark":
        raise QABenchExportError(
            f"Projection {projection_id} belongs to space '{space_name}' "
            f"with purpose '{space_purpose}', not 'qa_benchmark'."
        )

    questions = _coerce_questions(data)
    return _write_questions(
        questions,
        out_root=out_root,
        overwrite=overwrite,
        source_label=f"projection {projection_id}",
    )


def export_space_to_yaml(
    space_id_or_name: str | uuid.UUID,
    out_dir: str | Path,
    *,
    overwrite: bool = False,
) -> dict:
    """Export all completed projections for a space to `<out_dir>/<id>/question.yaml`."""
    out_root = Path(out_dir)
    with SyncSessionLocal() as session:
        space = _resolve_space(session, space_id_or_name)
        if not space:
            raise QABenchExportError(f"Space {space_id_or_name} not found.")
        if space.purpose != "qa_benchmark":
            raise QABenchExportError(
                f"Space '{space.name}' has purpose '{space.purpose}', not 'qa_benchmark'."
            )
        projections = (
            session.query(Projection)
            .filter_by(space_id=space.space_id)
            .all()
        )
        payloads = [p.data or {} for p in projections]

    aggregated: dict[str, dict] = {}
    unkeyed: list[dict] = []
    for payload in payloads:
        for q in _coerce_questions(payload):
            qid = q.get("id")
            if isinstance(qid, str) and qid.strip():
                aggregated[qid.strip()] = q
            else:
                unkeyed.append(q)

    merged: Iterable[dict] = list(aggregated.values()) + unkeyed
    return _write_questions(
        list(merged),
        out_root=out_root,
        overwrite=overwrite,
        source_label=f"space {space.name}",
    )


def _resolve_space(session, space_id_or_name) -> Space | None:
    try:
        sid = uuid.UUID(str(space_id_or_name))
        return session.query(Space).filter_by(space_id=sid).first()
    except (ValueError, AttributeError):
        return session.query(Space).filter_by(name=str(space_id_or_name)).first()


def _write_questions(
    questions: list[dict],
    *,
    out_root: Path,
    overwrite: bool,
    source_label: str,
) -> dict:
    written: list[str] = []
    skipped: list[dict] = []
    warnings: list[str] = []

    if not questions:
        warnings.append(f"{source_label}: no questions found in projection data.")
        return {"files": written, "skipped": skipped, "warnings": warnings}

    out_root.mkdir(parents=True, exist_ok=True)

    for idx, question in enumerate(questions):
        formatted = _format_question(question)
        item_warnings = _validate_question(formatted, index=idx)
        warnings.extend(item_warnings)

        qid = formatted.get("id")
        if not qid:
            skipped.append({"index": idx, "reason": "missing id"})
            continue

        target_dir = out_root / _safe_filename(str(qid))
        target_dir.mkdir(parents=True, exist_ok=True)
        target_path = target_dir / "question.yaml"

        if target_path.exists() and not overwrite:
            skipped.append({"id": qid, "reason": f"exists: {target_path}"})
            continue

        target_path.write_text(_dump_yaml(formatted), encoding="utf-8")
        written.append(str(target_path))
        logger.info("Wrote %s", target_path)

    return {"files": written, "skipped": skipped, "warnings": warnings}
