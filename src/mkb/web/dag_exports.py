"""Build downloadable DAG exports from stored projections."""

import io
import re
import zipfile
from collections.abc import Callable
from typing import Any

from fastapi import HTTPException
from fastapi.responses import Response

from mkb.spaces.dag_html import render_html
from mkb.spaces.dag_mab import TIERS, build_question_files

DAG_FORMATS = {"dag_html", "dag_mab"}


def export_dag_projections(
    projection_ids: list[str],
    get_projection: Callable[[str], dict[str, Any]],
    fmt: str,
    *,
    max_tier: str,
    include_debug: bool,
) -> Response:
    if fmt == "dag_mab" and max_tier not in TIERS:
        raise HTTPException(400, detail=f"max_tier must be one of {', '.join(TIERS)}")

    dags = {}
    for projection_id in dict.fromkeys(projection_ids):
        row = get_projection(projection_id)
        data = row.get("data")
        if not isinstance(data, dict) or not isinstance(data.get("commit_dag"), list):
            raise HTTPException(
                400, detail=f"Projection {projection_id} is not a DAG projection (expected a commit_dag array)"
            )
        dags[projection_id] = data

    files = {}
    filenames = set()
    tasks = {}
    for projection_id, data in dags.items():
        metadata = data.get("repo_metadata")
        raw_repo = metadata.get("repo_id") if isinstance(metadata, dict) else None
        repo = re.sub(r"[^a-zA-Z0-9._-]+", "_", str(raw_repo or "")).strip("._") or projection_id
        try:
            if fmt == "dag_html":
                filename = f"{repo}_dag_explorer.html"
                index = 2
                while filename.lower() in filenames:
                    filename = f"{repo}_{index}_dag_explorer.html"
                    index += 1
                filenames.add(filename.lower())
                files[filename], _ = render_html(data)
            else:
                artifacts, summary = build_question_files(
                    data, max_tier=max_tier, include_debug=include_debug
                )
                by_task = {question_id: {} for question_id in summary["exported_ids"]}
                for path, content in artifacts.items():
                    by_task[path.split("/", 1)[0]][path] = content
                for question_id, task_files in by_task.items():
                    previous = tasks.setdefault(question_id.lower(), task_files)
                    if previous != task_files:
                        raise ValueError(f"Conflicting MAB question ID {question_id}")
                    files.update(task_files)
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            raise HTTPException(400, detail=f"Invalid DAG projection {projection_id}: {exc}") from exc

    if fmt == "dag_html" and len(files) == 1:
        filename, html = next(iter(files.items()))
        return Response(
            html, media_type="text/html",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    prefix = repo if len(dags) == 1 else "selected_projections"
    suffix = "dag_explorers" if fmt == "dag_html" else "mab_tasks"
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for path, content in files.items():
            archive.writestr(path, content)
    return Response(
        buffer.getvalue(), media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{prefix}_{suffix}.zip"'},
    )
