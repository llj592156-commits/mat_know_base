#!/usr/bin/env python3
"""Render any MKB research_as_repo_dag projection into a standalone interactive HTML explorer.

Usage:
  python scripts/export_dag_html.py --projection-id <uuid> --out exports/dag_html/report.html
  python scripts/export_dag_html.py --input path/to/dag.json --out exports/dag_html/report.html
"""

from __future__ import annotations

import argparse
import json
import urllib.request
from pathlib import Path
from typing import Any

from mkb.spaces.dag_html import render_html


def load_input(args: argparse.Namespace) -> dict[str, Any]:
    if args.input:
        payload = json.loads(Path(args.input).read_text(encoding="utf-8"))
        return payload.get("data", payload) if isinstance(payload, dict) else payload
    url = f"{args.api_base.rstrip('/')}/api/projections/{args.projection_id}"
    with urllib.request.urlopen(url, timeout=15) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    return payload.get("data", payload)


def main() -> None:
    parser = argparse.ArgumentParser(description="Render MKB research_as_repo_dag projection to interactive HTML.")
    src = parser.add_mutually_exclusive_group(required=True)
    src.add_argument("--input", help="Path to local DAG JSON file.")
    src.add_argument("--projection-id", help="MKB projection UUID to fetch from running API.")
    parser.add_argument("--api-base", default="http://127.0.0.1:18503", help="MKB backend base URL.")
    parser.add_argument("--out", required=True, help="Output HTML path.")
    args = parser.parse_args()

    raw_data = load_input(args)
    html, audit = render_html(raw_data)
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(html, encoding="utf-8")
    print(f"Wrote interactive DAG explorer: {out_path} ({out_path.stat().st_size} bytes)")
    print("Audit:", json.dumps(audit, ensure_ascii=False))


if __name__ == "__main__":
    main()
