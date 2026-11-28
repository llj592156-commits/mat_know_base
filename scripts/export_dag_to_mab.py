#!/usr/bin/env python3
"""Export Research-as-Repo DAG tasks and hidden checks into a MATTER v5 Mode 1 question bank."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from urllib.request import urlopen
from uuid import UUID

from mkb.spaces.dag_mab import DEFAULT_MAX_TIER, TIERS, build_questions, export_dag

__all__ = ["DEFAULT_MAX_TIER", "TIERS", "build_questions", "export_dag", "load_dag", "main"]


def load_dag(*, input_path: Path | None, projection_id: UUID | None, api_base: str) -> dict:
    if input_path is not None:
        payload = json.loads(input_path.read_text(encoding="utf-8-sig"))
    else:
        url = f"{api_base.rstrip('/')}/api/projections/{projection_id}"
        with urlopen(url, timeout=15) as response:
            payload = json.load(response)
    dag = payload.get("data", payload) if isinstance(payload, dict) else None
    if not isinstance(dag, dict):
        raise ValueError("Expected a DAG JSON object or a projection with a DAG data object")
    return dag


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--input", type=Path, help="Local DAG JSON file")
    source.add_argument("--projection-id", type=UUID, help="MKB projection UUID")
    parser.add_argument("--api-base", default="http://127.0.0.1:18503")
    parser.add_argument("--out", required=True, type=Path, help="Question bank directory for YAML and hidden tests")
    parser.add_argument("--max-tier", choices=TIERS, default=DEFAULT_MAX_TIER)
    parser.add_argument("--include-debug", action=argparse.BooleanOptionalAction, default=True)
    args = parser.parse_args(argv)
    try:
        dag = load_dag(input_path=args.input, projection_id=args.projection_id, api_base=args.api_base)
        summary = export_dag(dag, args.out, max_tier=args.max_tier, include_debug=args.include_debug)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.exit(2, f"{parser.prog}: {exc}\n")
    print(json.dumps(summary))


if __name__ == "__main__":
    main()
