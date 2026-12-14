import io
import re
from datetime import datetime
from openpyxl import Workbook
from fastapi.testclient import TestClient

from webapp.db import ensure_schema_updates, engine
from webapp import server
from webapp.server import app, store, Job


def _build_xlsx_bytes(rows):
    wb = Workbook()
    ws = wb.active
    ws.append(
        [
            "Nota fiscal",
            "Tipo de custo",
            "Valor Frete",
            "SENHA RAVEX",
            "Nº Transporte",
            "CTe gerado",
        ]
    )
    for r in rows:
        ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf.getvalue()


def test_health_and_config_no_secrets(monkeypatch):
    ensure_schema_updates(engine)
    monkeypatch.setattr(server, "RESET_LOGS_PASSWORD", "segredo123")
    client = TestClient(app)

    r_ready = client.get("/health/ready")
    assert r_ready.status_code == 200
    assert r_ready.json() == {"status": "ready"}

    r_cfg = client.get("/api/config")
    assert r_cfg.status_code == 200
    data = r_cfg.json()
    assert "password" not in data
    assert "max_concurrent_jobs" in data

    r_denied = client.put("/api/config", json={"step_delay": 1200, "admin_password": "wrong"})
    assert r_denied.status_code == 403

    r_ok = client.put("/api/config", json={"step_delay": 1200, "admin_password": "segredo123"})
    assert r_ok.status_code == 200
    assert r_ok.json()["step_delay"] == 1200


def test_upload_and_validate_and_job_detail():
    ensure_schema_updates(engine)
    client = TestClient(app)

    content = _build_xlsx_bytes(
        [
            ["12345", "Descarga", "150.00", "999", "TR-1", ""],
            ["", "Pedagio", "50.00", "888", "TR-2", ""],
        ]
    )
    res = client.post(
        "/api/jobs/upload-and-validate",
        headers={"X-Session-Token": "sess-test-1"},
        files={
            "file": (
                "lote_teste.xlsx",
                content,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
    )
    assert res.status_code == 200, res.text
    payload = res.json()
    assert payload["is_valid"] is True
    assert payload["detected_columns_count"] == 6
    assert payload["total_required_columns"] == 6
    assert payload["total_rows"] == 2
    assert payload["valid_rows_count"] == 1
    assert payload["invalid_rows_count"] == 1

    job_id = payload["job_id"]
    detail = client.get(f"/api/jobs/{job_id}")
    assert detail.status_code == 200
    djson = detail.json()
    assert djson["job"]["status"] == "PENDING"
    assert len(djson["items"]) == 2
    assert djson["items"][0]["status"] == "Pendente"
    assert djson["items"][1]["status"] == "Falha na Validação"

    listed = client.get("/api/jobs?limit=20")
    assert listed.status_code == 200
    assert any(j["id"] == job_id for j in listed.json()["jobs"])


def test_concurrency_limits_and_websocket(monkeypatch):
    ensure_schema_updates(engine)
    client = TestClient(app)
    store.jobs.clear()

    active_job = Job(id="job-active-1", is_running=True, session_token="sess-a")
    store.jobs[active_job.id] = active_job

    # Same session -> 409
    try:
        server._check_concurrency_limits("sess-a")
        assert False, "Expected 409 for same session"
    except Exception as exc:
        assert getattr(exc, "status_code", None) == 409

    # Different session under limit -> allowed
    monkeypatch.setattr(server, "MAX_CONCURRENT_JOBS", 2)
    server._check_concurrency_limits("sess-b")

    # At limit -> 429
    store.jobs["job-active-2"] = Job(id="job-active-2", is_running=True, session_token="sess-b")
    try:
        server._check_concurrency_limits("sess-c")
        assert False, "Expected 429 at global cap"
    except Exception as exc:
        assert getattr(exc, "status_code", None) == 429

    store.jobs.clear()

    with client.websocket_connect("/ws/jobs/ws-test-1") as ws:
        assert ws is not None


def test_sequential_job_id_format():
    ensure_schema_updates(engine)
    client = TestClient(app)
    expected_prefix = datetime.now().strftime("%d%m%Y")
    content = _build_xlsx_bytes([["12345", "Descarga", "150.00", "999", "TR-1", ""]])

    res1 = client.post(
        "/api/jobs/upload-and-validate",
        files={"file": ("lote_seq.xlsx", content, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    res2 = client.post(
        "/api/jobs/upload-and-validate",
        files={"file": ("lote_seq.xlsx", content, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    )
    assert res1.status_code == 200
    assert res2.status_code == 200

    id1 = res1.json()["job_id"]
    id2 = res2.json()["job_id"]
    assert re.match(rf"^{expected_prefix}-\d{{3}}$", id1), id1
    assert re.match(rf"^{expected_prefix}-\d{{3}}$", id2), id2
    assert int(id2.split("-")[1]) == int(id1.split("-")[1]) + 1
