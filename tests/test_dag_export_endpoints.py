from copy import deepcopy
from io import BytesIO
from types import SimpleNamespace
from uuid import uuid4
from zipfile import ZipFile

import pytest
import yaml
from fastapi import FastAPI
from fastapi.testclient import TestClient

from mkb.web.routers import projections
from tests.test_export_dag_to_mab import c4_dag, dag  # noqa: F401


@pytest.fixture
def api(monkeypatch, c4_dag):  # noqa: F811
    first, second, other = (str(uuid4()) for _ in range(3))
    dag = c4_dag
    second_dag = deepcopy(dag)
    dag["repo_metadata"]["repo_id"] = "repo-one"
    second_dag["repo_metadata"]["repo_id"] = "repo-two"
    rows = {first: {"data": dag}, second: {"data": second_dag}, other: {"data": {"rows": []}}}
    kb = SimpleNamespace(materials=SimpleNamespace(projections=SimpleNamespace(get=rows.get)))
    monkeypatch.setattr(projections, "get_knowledge_base", lambda: kb)
    app = FastAPI()
    app.include_router(projections.router)
    with TestClient(app) as client:
        yield client, first, second, other


def test_get_dag_html(api, monkeypatch, tmp_path):
    client, first, *_ = api
    monkeypatch.chdir(tmp_path)
    response = client.get(f"/api/projections/{first}/export", params={"format": "dag_html"})
    assert response.status_code == 200
    assert response.headers["content-type"] == "text/html; charset=utf-8"
    assert response.headers["content-disposition"] == 'attachment; filename="repo-one_dag_explorer.html"'
    assert "const DAG_DATA =" in response.text
    assert '"repo_id": "repo-one"' in response.text
    assert "__DAG_JSON__" not in response.text


def test_get_mab_zip(api):
    client, first, *_ = api
    response = client.get(f"/api/projections/{first}/export", params={"format": "dag_mab"})
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/zip"
    assert response.headers["content-disposition"] == 'attachment; filename="repo-one_mab_tasks.zip"'
    with ZipFile(BytesIO(response.content)) as archive:
        assert set(archive.namelist()) == {
            "DAG_repo-one_C1/question.yaml",
            "DAG_repo-one_C1/tests/test_dag_checks.py",
            "DAG_repo-one_C4/question.yaml",
            "DAG_repo-one_C4/tests/test_dag_checks.py",
            "DBG_repo-one_debug_incorrect-trend/question.yaml",
        }
        question = yaml.safe_load(archive.read("DAG_repo-one_C4/question.yaml"))
        assert question["id"] == "DAG_repo-one_C4"
        assert {check["verify"] for check in question["scoring_checklist"]} >= {
            "artifact_exists", "text_file_numeric_range", "pytest_check",
        }
        assert sum(check["weight"] for check in question["scoring_checklist"]) == 1.0
        assert b"def test_json_mathematical_consistency" in archive.read(
            "DAG_repo-one_C4/tests/test_dag_checks.py"
        )

    filtered = client.get(
        f"/api/projections/{first}/export",
        params={"format": "dag_mab", "max_tier": "T0_CPU_SECONDS", "include_debug": False},
    )
    assert filtered.status_code == 200
    with ZipFile(BytesIO(filtered.content)) as archive:
        assert archive.namelist() == [
            "DAG_repo-one_C1/question.yaml", "DAG_repo-one_C1/tests/test_dag_checks.py",
        ]


def test_post_dag_html(api):
    client, first, second, _ = api
    response = client.post("/api/projections/export", json={"projection_ids": [first], "format": "dag_html"})
    assert response.status_code == 200
    assert response.headers["content-type"] == "text/html; charset=utf-8"

    response = client.post("/api/projections/export", json={"projection_ids": [first, second], "format": "dag_html"})
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/zip"
    with ZipFile(BytesIO(response.content)) as archive:
        assert set(archive.namelist()) == {"repo-one_dag_explorer.html", "repo-two_dag_explorer.html"}
        assert b"const DAG_DATA =" in archive.read("repo-two_dag_explorer.html")


def test_post_mab_zip(api):
    client, first, second, _ = api
    response = client.post("/api/projections/export", json={
        "projection_ids": [first, second],
        "format": "dag_mab",
        "max_tier": "T0_CPU_SECONDS",
        "include_debug": False,
    })
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/zip"
    with ZipFile(BytesIO(response.content)) as archive:
        assert set(archive.namelist()) == {
            f"DAG_repo-{repo}_C1/{filename}"
            for repo in ("one", "two") for filename in ("question.yaml", "tests/test_dag_checks.py")
        }


@pytest.mark.parametrize("fmt", ["dag_html", "dag_mab"])
def test_non_dag_rejected(api, fmt):
    client, first, _, other = api
    responses = [
        client.get(f"/api/projections/{other}/export", params={"format": fmt}),
        client.post("/api/projections/export", json={"projection_ids": [first, other], "format": fmt}),
    ]
    for response in responses:
        assert response.status_code == 400
        assert "not a DAG projection" in response.json()["detail"]
