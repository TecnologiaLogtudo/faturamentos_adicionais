#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
LogTudo Web Scraper - Web API (FastAPI)
"""

from __future__ import annotations

import json
import os
import threading
import time
import uuid
import traceback
import asyncio
import sys
import unicodedata
import mimetypes
import shutil
import hmac
from contextlib import contextmanager
from datetime import datetime
from dataclasses import dataclass, field
from pathlib import Path
from queue import Queue, Empty
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, File, HTTPException, UploadFile, Request, Depends, Form, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.sessions import SessionMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse, HTMLResponse, Response, RedirectResponse

from core.automation.login_workflow import LoginWorkflow
from core.automation.nota_fiscal_workflow import NotaFiscalWorkflow
from core.automation.error_handler_workflow import ErrorHandlerWorkflow
from core.automation.playwright_controller import PlaywrightController
from core.services.excel_reader import ExcelReader
from core.services.spreadsheet_writer import SpreadsheetWriter
from core.utils.delay import Delay
from core.utils.error_handler import ErrorHandler
from webapp.db import SessionLocal, Base, engine, DATABASE_URL, ensure_schema_updates

try:
    from dotenv import load_dotenv
except Exception:
    load_dotenv = None

if load_dotenv:
    try:
        load_dotenv()
    except Exception as exc:
        print(f"[startup] aviso ao carregar .env: {exc}")
from webapp.models import JobRun, JobAction, JobStep, JobError, JobArtifact, BrowserLog, JobItem

ROOT = Path(__file__).resolve().parent
UPLOAD_DIR = ROOT / "uploads"
EXPORT_DIR = ROOT / "exports"
ARTIFACTS_DIR = EXPORT_DIR / "jobs"

# Configura o diretório de build do frontend (/app/dist no Docker, web/dist em dev, fallback para webapp/static)
_DOCKER_DIST = Path("/app/dist")
_LOCAL_WEB_DIST = ROOT.parent / "web" / "dist"
if (_DOCKER_DIST / "index.html").exists():
    DIST_DIR = _DOCKER_DIST
elif (_LOCAL_WEB_DIST / "index.html").exists():
    DIST_DIR = _LOCAL_WEB_DIST
else:
    DIST_DIR = ROOT / "static"

MANUAL_DIR = DIST_DIR / "manual" if (DIST_DIR / "manual").exists() else ROOT / "static" / "manual"
ADMIN_DIR = DIST_DIR / "admin" if (DIST_DIR / "admin").exists() else ROOT / "static" / "admin"
KNOWN_ERRORS_PATH = Path(__file__).resolve().parent.parent / "config" / "known-errors.json"

BASE_PATH_PLACEHOLDER = "__LOGTUDO_BASE_PATH__"
APP_BASE_PATH = os.getenv("BASE_PATH", "/") or "/"
if not APP_BASE_PATH.startswith("/"):
    APP_BASE_PATH = f"/{APP_BASE_PATH}"
if APP_BASE_PATH != "/" and APP_BASE_PATH.endswith("/"):
    APP_BASE_PATH = APP_BASE_PATH.rstrip("/")
CLIENT_BASE_PATH = "" if APP_BASE_PATH == "/" else APP_BASE_PATH
ADMIN_ROUTE = "/logs-FaturamentosAdicionais"
RESET_LOGS_PASSWORD = os.getenv("LOG_RESET_PASSWORD") or os.getenv("ADMIN_PASS") or ""
MAX_CONCURRENT_JOBS = max(1, int(os.getenv("MAX_CONCURRENT_JOBS", "4")))


def _parse_env_bool(value: Optional[str], default: bool = True) -> bool:
    if value is None:
        return default
    normalized = value.strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    return default


PLAYWRIGHT_HEADLESS = _parse_env_bool(os.getenv("PLAYWRIGHT_HEADLESS"), default=True)
SAVE_CTE_TO_SPREADSHEET = _parse_env_bool(os.getenv("SAVE_CTE_TO_SPREADSHEET"), default=True)

if sys.platform.startswith("win"):
    asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())


def _ensure_writable_dir(primary: Path, fallback: Path, label: str) -> Path:
    try:
        primary.mkdir(parents=True, exist_ok=True)
        probe = primary / ".write_test"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
        return primary
    except Exception as exc:
        print(f"[startup] sem permissao para {label} em {primary}: {exc}")
        fallback.mkdir(parents=True, exist_ok=True)
        probe = fallback / ".write_test"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
        print(f"[startup] usando fallback de {label}: {fallback}")
        return fallback


UPLOAD_DIR = _ensure_writable_dir(UPLOAD_DIR, Path("/tmp/logtudo/uploads"), "uploads")
EXPORT_DIR = _ensure_writable_dir(EXPORT_DIR, Path("/tmp/logtudo/exports"), "exports")
ARTIFACTS_DIR = _ensure_writable_dir(ARTIFACTS_DIR, EXPORT_DIR / "jobs", "artifacts")
ADMIN_DIR.mkdir(parents=True, exist_ok=True)
RUNTIME_CONFIG_PATH = EXPORT_DIR / "runtime_config.json"

DEFAULT_RUNTIME_CONFIG: Dict[str, Any] = {
    "default_uf": "Bahia",
    "step_delay": 1500,
    "page_timeout": 30000,
    "network_delay": 3000,
    "interaction_delay": 500,
    "typing_delay": 75,
}

REQUIRED_COLUMNS: List[Dict[str, str]] = [
    {"key": "nota_fiscal", "label": "Nota Fiscal"},
    {"key": "tipo_adc", "label": "Tipo ADC"},
    {"key": "valor_cte", "label": "Valor CT-e"},
    {"key": "senha_ravex", "label": "Senha Ravex"},
    {"key": "transporte", "label": "Transporte"},
    {"key": "cte_output", "label": "Saída CT-e"},
]

CANONICAL_STATUS_MAP: Dict[str, str] = {
    "idle": "PENDING",
    "pending": "PENDING",
    "running": "RUNNING",
    "paused": "PAUSED",
    "completed": "COMPLETED",
    "error": "FAILED",
    "failed": "FAILED",
    "stopped": "CANCELLED",
    "cancelled": "CANCELLED",
}


def _canonical_status(status: Optional[str]) -> str:
    raw = str(status or "PENDING").strip()
    upper = raw.upper()
    if upper in {"PENDING", "RUNNING", "PAUSED", "COMPLETED", "FAILED", "CANCELLED"}:
        return upper
    return CANONICAL_STATUS_MAP.get(raw.lower(), "PENDING")


def _load_runtime_config() -> Dict[str, Any]:
    cfg = dict(DEFAULT_RUNTIME_CONFIG)
    if RUNTIME_CONFIG_PATH.exists():
        try:
            loaded = json.loads(RUNTIME_CONFIG_PATH.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                for k in DEFAULT_RUNTIME_CONFIG:
                    if k in loaded and loaded[k] is not None:
                        cfg[k] = loaded[k]
        except Exception:
            pass
    cfg["max_concurrent_jobs"] = MAX_CONCURRENT_JOBS
    return cfg


def _save_runtime_config(updates: Dict[str, Any]) -> Dict[str, Any]:
    cfg = _load_runtime_config()
    for k in DEFAULT_RUNTIME_CONFIG:
        if k in updates and updates[k] is not None:
            cfg[k] = updates[k]
    persist = {k: cfg[k] for k in DEFAULT_RUNTIME_CONFIG}
    RUNTIME_CONFIG_PATH.write_text(json.dumps(persist, ensure_ascii=False, indent=2), encoding="utf-8")
    cfg["max_concurrent_jobs"] = MAX_CONCURRENT_JOBS
    return cfg


class WSManager:
    """Thread-safe WebSocket connection manager per job_id."""

    def __init__(self) -> None:
        self._connections: Dict[str, List[WebSocket]] = {}
        self._lock = threading.Lock()
        self.main_loop: Optional[asyncio.AbstractEventLoop] = None

    async def connect(self, job_id: str, websocket: WebSocket) -> None:
        await websocket.accept()
        with self._lock:
            self._connections.setdefault(job_id, []).append(websocket)

    def disconnect(self, job_id: str, websocket: WebSocket) -> None:
        with self._lock:
            conns = self._connections.get(job_id, [])
            if websocket in conns:
                conns.remove(websocket)
            if not conns and job_id in self._connections:
                self._connections.pop(job_id, None)

    async def broadcast(self, job_id: str, event: Dict[str, Any]) -> None:
        with self._lock:
            targets = list(self._connections.get(job_id, []))
        dead: List[WebSocket] = []
        for ws in targets:
            try:
                await ws.send_json(event)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.disconnect(job_id, ws)

    def broadcast_sync(self, job_id: str, event: Dict[str, Any]) -> None:
        loop = self.main_loop
        if not loop or loop.is_closed():
            return
        try:
            asyncio.run_coroutine_threadsafe(self.broadcast(job_id, event), loop)
        except Exception:
            pass


ws_manager = WSManager()


def _now_ts() -> str:
    return time.strftime("%d/%m/%Y %H:%M:%S")


def _load_known_errors() -> Dict[str, Any]:
    if not KNOWN_ERRORS_PATH.exists():
        return {}
    try:
        with KNOWN_ERRORS_PATH.open("r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _normalize_text(text: str) -> str:
    if not text:
        return ""
    normalized = unicodedata.normalize("NFKD", text)
    return "".join(c for c in normalized if not unicodedata.combining(c)).lower()


def _match_known_error(message: str, known_errors: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    if not message:
        return None
    normalized_message = _normalize_text(message)
    for key, data in known_errors.items():
        patterns = data.get("match_any", [])
        if any(_normalize_text(p) in normalized_message for p in patterns):
            return {"key": key, "data": data}
    return None


@dataclass
class LogEntry:
    timestamp: str
    level: str
    message: str


@dataclass
class Job:
    id: str
    status: str = "idle"
    current_step: int = 0
    total_steps: int = 0
    current_nf: str = "N/A"
    progress: float = 0.0
    results: List[Dict[str, Any]] = field(default_factory=list)
    logs: List[LogEntry] = field(default_factory=list)
    column_mapping: Dict[str, int] = field(default_factory=dict)
    execute_envios: bool = False
    file_id: str = ""
    file_path: str = ""
    file_source_path: str = ""
    treated_file_path: str = ""
    headers: List[str] = field(default_factory=list)
    data: List[List[Any]] = field(default_factory=list)
    settings: Dict[str, Any] = field(default_factory=dict)
    settings_snapshot: Dict[str, Any] = field(default_factory=dict)
    observability: Dict[str, Any] = field(default_factory=dict)
    human_in_loop: Dict[str, Any] = field(default_factory=dict)
    agent_notes: List[str] = field(default_factory=list)
    is_running: bool = False
    is_paused: bool = False
    stop_requested: bool = False
    log_queue: Queue = field(default_factory=Queue)
    client_ip: str = ""
    user_agent: str = ""
    admin_actor: str = ""
    session_token: str = ""
    uf: str = ""
    filename: str = ""
    current_phase: str = "F1"
    invalid_count: int = 0
    active_item: Optional[Dict[str, Any]] = None
    item_ids_by_row: Dict[int, str] = field(default_factory=dict)

    def add_log(self, level: str, message: str) -> None:
        entry = LogEntry(timestamp=_now_ts(), level=level, message=message)
        self.logs.append(entry)
        self.log_queue.put(entry)
        ws_manager.broadcast_sync(
            self.id,
            {
                "type": "log",
                "data": {
                    "timestamp": entry.timestamp,
                    "level": entry.level,
                    "phase": self.current_phase,
                    "message": entry.message,
                },
            },
        )


class JobRunner:
    def __init__(self, job: Job):
        self.job = job
        self.delay = Delay()
        self.error_handler = ErrorHandler()
        self.controller: Optional[PlaywrightController] = None
        self.delay.app = self
        self.job_run_id: Optional[str] = None
        self._codigo_imposto_missing_logged = False
        self._pending_cte_updates: Dict[str, str] = {}

    @property
    def state(self) -> Dict[str, Any]:
        return {
            "is_running": self.job.is_running,
            "is_paused": self.job.is_paused,
        }

    def log(self, message: str, level: str = "info") -> None:
        level_map = {
            "info": "INFO",
            "success": "SUCCESS",
            "warning": "WARNING",
            "error": "ERROR",
            "debug": "DEBUG",
        }
        self.job.add_log(level_map.get(level, "INFO"), message)

    @contextmanager
    def _db(self):
        session = SessionLocal()
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    def _record_action(self, action_type: str, metadata: Optional[Dict[str, Any]] = None) -> None:
        if not self.job_run_id:
            return
        with self._db() as db:
            db.add(
                JobAction(
                    job_id=self.job_run_id,
                    action_type=action_type,
                    actor=self.job.settings.get("username") or self.job.admin_actor or "user",
                    ip=self.job.client_ip,
                    metadata_json=metadata or {},
                )
            )

    def _record_step_start(self, name: str, metadata: Optional[Dict[str, Any]] = None) -> str:
        if not self.job_run_id:
            return ""
        step_id = str(uuid.uuid4())
        with self._db() as db:
            db.add(
                JobStep(
                    id=step_id,
                    job_id=self.job_run_id,
                    name=name,
                    status="running",
                    metadata_json=metadata or {},
                )
            )
        return step_id

    def _record_step_end(self, step_id: str, status: str = "completed") -> None:
        if not (self.job_run_id and step_id):
            return
        with self._db() as db:
            step = db.get(JobStep, step_id)
            if step:
                step.status = status
                step.ended_at = datetime.utcnow()

    def _record_error(self, message: str, stack: Optional[str] = None, context: Optional[Dict[str, Any]] = None) -> None:
        if not self.job_run_id:
            return
        with self._db() as db:
            db.add(
                JobError(
                    job_id=self.job_run_id,
                    message=message,
                    stack=stack,
                    context=context or {},
                )
            )

    def _record_artifact(self, artifact_type: str, file_path: str) -> Optional[str]:
        if not self.job_run_id:
            return None
        artifact_id = str(uuid.uuid4())
        with self._db() as db:
            db.add(
                JobArtifact(
                    id=artifact_id,
                    job_id=self.job_run_id,
                    type=artifact_type,
                    file_path=file_path,
                )
            )
        return artifact_id

    def _set_phase(self, phase: str) -> None:
        self.job.current_phase = phase
        if self.job_run_id:
            try:
                with self._db() as db:
                    jr = db.get(JobRun, self.job_run_id)
                    if jr:
                        jr.current_phase = phase
            except Exception:
                pass
        ws_manager.broadcast_sync(
            self.job.id,
            {
                "type": "phase",
                "data": {"phase": phase, "active_item": self.job.active_item},
            },
        )

    def _broadcast_progress(self) -> None:
        success_count = len([r for r in self.job.results if r.get("status") == "success"])
        error_count = len([r for r in self.job.results if r.get("status") == "error"])
        total = self.job.total_steps or len(self.job.data)
        ws_manager.broadcast_sync(
            self.job.id,
            {
                "type": "progress",
                "data": {
                    "status": _canonical_status(self.job.status),
                    "current_phase": self.job.current_phase,
                    "percent": round((self.job.progress or 0.0) / 100.0, 4),
                    "success_count": success_count,
                    "error_count": error_count,
                    "total_items": total,
                    "active_item": self.job.active_item,
                },
            },
        )

    def _sync_job_item(
        self,
        row_idx: int,
        status: str,
        cte_gerado: Optional[str] = None,
        message: Optional[str] = None,
        raw_error: Optional[str] = None,
        screenshot_artifact_id: Optional[str] = None,
    ) -> None:
        item_id = self.job.item_ids_by_row.get(row_idx)
        if not item_id:
            return
        payload_data: Dict[str, Any] = {
            "id": item_id,
            "row_number": row_idx + 1,
            "status": status,
        }
        try:
            with self._db() as db:
                item = db.get(JobItem, item_id)
                if item:
                    item.status = status
                    if cte_gerado is not None:
                        item.cte_gerado = cte_gerado
                    if message is not None:
                        item.message = message
                    if raw_error is not None:
                        item.raw_error = raw_error
                    if screenshot_artifact_id is not None:
                        item.screenshot_artifact_id = screenshot_artifact_id
                    item.updated_at = datetime.utcnow()
                    payload_data.update(
                        {
                            "nota_fiscal": item.nota_fiscal,
                            "tipo_adc": item.tipo_adc,
                            "valor_cte": item.valor_cte,
                            "transporte": item.transporte,
                            "cte_gerado": item.cte_gerado,
                            "message": item.message,
                            "raw_error": item.raw_error,
                            "screenshot_artifact_id": item.screenshot_artifact_id,
                        }
                    )
        except Exception:
            pass
        ws_manager.broadcast_sync(self.job.id, {"type": "item", "data": payload_data})

    def _record_browser_log(self, level: str, message: str, log_type: str, url: Optional[str] = None) -> None:
        if not self.job_run_id:
            return
        with self._db() as db:
            db.add(
                BrowserLog(
                    job_id=self.job_run_id,
                    level=level,
                    message=message,
                    url=url,
                    type=log_type,
                )
            )

    def _record_result_spreadsheet_artifacts(self) -> None:
        if not self.job.file_path:
            return
        try:
            final_path = Path(self.job.file_path).resolve()
            if final_path.exists() and final_path.is_file():
                self._record_artifact("planilha_preenchida", str(final_path))
        except Exception:
            pass

        try:
            treated_path = str(self.job.treated_file_path or "").strip()
            if treated_path:
                resolved = Path(treated_path).resolve()
                if resolved.exists() and resolved.is_file():
                    self._record_artifact("planilha_tratada", str(resolved))
        except Exception:
            pass

    @contextmanager
    def step(self, name: str, metadata: Optional[Dict[str, Any]] = None):
        step_id = self._record_step_start(name, metadata)
        try:
            yield
            self._record_step_end(step_id, "completed")
        except Exception as e:
            self._record_step_end(step_id, "error")
            self._record_error(str(e), traceback.format_exc(), {"step": name, **(metadata or {})})
            raise

    def _update_progress(self) -> None:
        if self.job.total_steps > 0:
            self.job.progress = round(
                (self.job.current_step / self.job.total_steps) * 100, 2
            )
        else:
            self.job.progress = 0.0

    def _is_cte_filled(self, value: Any) -> bool:
        if value is None:
            return False
        text = str(value).strip()
        if not text:
            return False
        if text.lower() in ("nan", "none"):
            return False
        if text in ("0", "0.0"):
            return False
        return True

    def _get_codigo_imposto_idx(self) -> int:
        """
        Encontra robustamente o índice da coluna 'Código de imposto'.
        Tenta primeiro o column_mapping mapeado, depois busca nos headers por
        variações normalizadas do nome da coluna.
        
        Returns:
            Índice da coluna ou -1 se não encontrada
        """
        # Tenta usar mapeamento existente
        idx = self.job.column_mapping.get("codigo_imposto", -1)
        if (
            isinstance(idx, int)
            and idx >= 0
            and self.job.headers
            and idx < len(self.job.headers)
        ):
            return idx

        # Fallback: busca robusta usando os headers reais da planilha.
        if not self.job.headers:
            return -1

        def _norm(text: Any) -> str:
            normalized = unicodedata.normalize("NFKD", str(text or ""))
            normalized = "".join(c for c in normalized if not unicodedata.combining(c))
            return " ".join(normalized.lower().strip().split())

        normalized_headers = [_norm(h) for h in self.job.headers]

        # Match direto por variações conhecidas.
        aliases = {
            "codigo de imposto",
            "codigo imposto",
            "cod imposto",
            "imposto",
        }
        for i, h in enumerate(normalized_headers):
            if h in aliases:
                return i

        # Match por conteúdo (permite pequenos desvios de nomenclatura).
        for i, h in enumerate(normalized_headers):
            if "imposto" in h and ("codigo" in h or "cod" in h):
                return i

        return -1

    def get_cte_processed_summary(self) -> dict:
        """
        Retorna um resumo dos blocos processados/pendentes com base na coluna `cte_output` (CTe gerado).

        Returns:
            dict: { total, processed, pending, processed_rows, pending_rows, first_pending }
        """
        summary = {
            "total": 0,
            "processed": 0,
            "pending": 0,
            "processed_rows": [],
            "pending_rows": [],
            "first_pending": None,
        }

        if not hasattr(self.job, 'data') or not self.job.data:
            return summary

        summary["total"] = len(self.job.data)
        cte_idx = self.job.column_mapping.get("cte_output")
        if cte_idx is None:
            # Sem mapeamento de CTe, todos ficam pendentes
            summary["pending"] = summary["total"]
            summary["pending_rows"] = list(range(summary["total"]))
            summary["first_pending"] = 0 if summary["total"] > 0 else None
            return summary

        for i, r in enumerate(self.job.data):
            try:
                val = r[cte_idx] if cte_idx < len(r) else None
            except Exception:
                val = None
            if self._is_cte_filled(val):
                summary["processed"] += 1
                summary["processed_rows"].append(i)
            else:
                summary["pending"] += 1
                summary["pending_rows"].append(i)

        summary["first_pending"] = summary["pending_rows"][0] if summary["pending_rows"] else None
        return summary

    def _execute_treatment(self, treatment: Dict[str, Any]) -> None:
        steps = treatment.get("steps", [])
        for step in steps:
            action = step.get("action")
            value = step.get("value")
            if action == "select_tipo_carga":
                selector = 'select[name="dados_freteMinimo_tipoCarga"]'
                self.controller.page.wait_for_selector(selector, state="visible", timeout=15000)
                self.controller.page.locator(selector).scroll_into_view_if_needed()
                self.delay.custom(int(self.job.settings.get("interaction_delay", 500)))
                self.controller.page.select_option(selector, value)
                self.delay.custom(int(self.job.settings.get("interaction_delay", 500)))
                continue
            raise Exception(f"Tratativa nao suportada: {action}")

    def _get_row_identifier_idx(self) -> Optional[int]:
        id_idx = self.job.column_mapping.get("senha_ravex")
        if id_idx is None:
            id_idx = self.job.column_mapping.get("nota_fiscal")
        return id_idx

    def _queue_cte_update(self, row: List[Any], id_idx: Optional[int], cte_value: str) -> None:
        if id_idx is None or id_idx >= len(row):
            return
        row_id = str(row[id_idx]).strip()
        if not row_id or not cte_value:
            return
        self._pending_cte_updates[row_id] = cte_value

    def _apply_pending_cte_updates(self, wb) -> int:
        if not self._pending_cte_updates:
            return 0

        sheets_updated = 0
        for sheet_name in ['Preview', 'Dados Extraídos']:
            if sheet_name not in wb.sheetnames:
                continue

            ws = wb[sheet_name]
            header = [str(cell.value or '').strip().lower() for cell in ws[1]]

            cte_col_ws = next((idx for idx, h in enumerate(header) if h in ['cte gerado', 'nº cte']), None)
            id_col_ws = next((idx for idx, h in enumerate(header) if h in ['senha ravex', 'nota fiscal', 'id']), None)

            if cte_col_ws is None or id_col_ws is None:
                continue

            for r in range(2, ws.max_row + 1):
                cell_val = str(ws.cell(row=r, column=id_col_ws + 1).value or '').strip()
                if not cell_val:
                    continue

                # Não sobrescreve CT-e já preenchido.
                existing_cte = ws.cell(row=r, column=cte_col_ws + 1).value
                if self._is_cte_filled(existing_cte):
                    continue

                cell_parts = [v.strip() for v in cell_val.split(',') if v.strip()]
                for row_id, cte_value in self._pending_cte_updates.items():
                    if row_id == cell_val or row_id in cell_parts:
                        ws.cell(row=r, column=cte_col_ws + 1, value=cte_value)
                        sheets_updated += 1
                        break

        return sheets_updated

    def _try_known_error_recovery(
        self,
        nota_wf: NotaFiscalWorkflow,
        payload: Dict[str, Any],
        error_message: str,
        known_errors: Dict[str, Any],
    ) -> Optional[Dict[str, Any]]:
        match = _match_known_error(error_message, known_errors)
        if not (match and match.get("data", {}).get("treatment")):
            return None

        self.log(
            f"Erro conhecido detectado: {match['key']}. Aplicando tratativa...",
            level="warning",
        )
        self.delay.custom(int(self.job.settings.get("interaction_delay", 500)))
        self._execute_treatment(match["data"]["treatment"])
        self.delay.custom(int(self.job.settings.get("network_delay", 3000)))
        payload["start_from_tag"] = nota_wf.current_tag
        return nota_wf.execute(self.controller.page, payload)

    def run(self) -> None:
        self.job.is_running = True
        self.job.status = "RUNNING"
        self.job.current_phase = "F1"
        self.log("Iniciando automacao...", level="info")

        try:
            artifacts_dir = ARTIFACTS_DIR / self.job.id
            artifacts_dir.mkdir(parents=True, exist_ok=True)

            with self._db() as db:
                job_run = db.get(JobRun, self.job.id)
                if job_run:
                    job_run.started_at = datetime.utcnow()
                    job_run.status = "RUNNING"
                    job_run.username = self.job.settings.get("username")
                    job_run.ip = self.job.client_ip
                    job_run.user_agent = self.job.user_agent
                    job_run.totals = len(self.job.data)
                    job_run.settings_snapshot = self.job.settings_snapshot
                    job_run.uf = self.job.uf or self.job.settings.get("uf")
                    job_run.executar_envios = 1 if self.job.execute_envios else 0
                    job_run.current_phase = "F1"
                    if self.job.filename:
                        job_run.filename = self.job.filename
                    if self.job.session_token:
                        job_run.session_token = self.job.session_token
                else:
                    job_run = JobRun(
                        id=self.job.id,
                        started_at=datetime.utcnow(),
                        status="RUNNING",
                        username=self.job.settings.get("username"),
                        ip=self.job.client_ip,
                        user_agent=self.job.user_agent,
                        totals=len(self.job.data),
                        settings_snapshot=self.job.settings_snapshot,
                        filename=self.job.filename or (Path(self.job.file_path).name if self.job.file_path else None),
                        session_token=self.job.session_token or None,
                        uf=self.job.uf or self.job.settings.get("uf"),
                        executar_envios=1 if self.job.execute_envios else 0,
                        current_phase="F1",
                    )
                    db.add(job_run)
                self.job_run_id = job_run.id

            self._record_action("start")
            self._broadcast_progress()

            self.controller = PlaywrightController()
            self.controller.start(headless=PLAYWRIGHT_HEADLESS, record_video_dir=str(artifacts_dir))
            self.controller.start_tracing()
            self.log("Navegador iniciado com sucesso", level="success")

            def _on_console(msg):
                try:
                    self._record_browser_log(msg.type, msg.text, "console", self.controller.page.url)
                except Exception:
                    pass

            def _on_page_error(err):
                try:
                    self._record_browser_log("error", str(err), "pageerror", self.controller.page.url)
                except Exception:
                    pass

            def _on_response(resp):
                try:
                    if "/api/jobs" in resp.url:
                        content_type = resp.headers.get("content-type")
                        print("SSE DEBUG:", resp.url, resp.status, content_type)
                        self._record_browser_log(
                            "debug",
                            f"SSE DEBUG: {resp.url} {resp.status} {content_type}",
                            "network",
                            resp.url,
                        )
                    if resp.status >= 400:
                        self._record_browser_log(
                            "error",
                            f"{resp.status} {resp.status_text}",
                            "network",
                            resp.url,
                        )
                except Exception:
                    pass

            self.controller.page.on("console", _on_console)
            self.controller.page.on("pageerror", _on_page_error)
            self.controller.page.on("response", _on_response)

            login_wf = LoginWorkflow(self.delay, self, self.error_handler)
            nota_wf = NotaFiscalWorkflow(self.delay, self, self.error_handler)
            error_workflow = ErrorHandlerWorkflow(self, self.delay)
            self._set_phase("F2")
            self.log("Realizando login...", level="info")
            with self.step("Login"):
                login_wf.execute(self.controller.page, self.job.settings)
            self.log("Login realizado com sucesso", level="success")

            self.job.total_steps = len(self.job.data)
            cte_output_idx = self.job.column_mapping.get("cte_output")
            id_idx = self._get_row_identifier_idx()
            self.job.current_step = 0
            self.job.current_nf = "N/A"

            filter_expanded = False
            if cte_output_idx is not None:
                processed_count = sum(
                    1
                    for row in self.job.data
                    if cte_output_idx < len(row)
                    and self._is_cte_filled(row[cte_output_idx])
                )
                self.log(
                    f"Detectados {processed_count} registros ja processados na coluna CT-e.",
                    level="info",
                )
            # Determina ponto de partida baseado em registros já processados (coluna `cte_output`).
            summary = self.get_cte_processed_summary()
            start_idx = summary["first_pending"] if summary["first_pending"] is not None else len(self.job.data)

            if summary["processed"] > 0:
                self.log(
                    f"Total: {summary['total']}, Processados: {summary['processed']}, Pendentes: {summary['pending']}. Iniciando em registro {start_idx+1}.",
                    level="info",
                )

            for idx, row in enumerate(self.job.data[start_idx:], start=start_idx):
                if not self.job.is_running or self.job.stop_requested:
                    break

                while self.job.is_paused and self.job.is_running:
                    time.sleep(0.5)

                if not self.job.is_running or self.job.stop_requested:
                    break

                self.job.current_step = idx + 1
                self._update_progress()

                if cte_output_idx is not None and cte_output_idx < len(row):
                    val = row[cte_output_idx]
                    if self._is_cte_filled(val):
                        self.log(
                            f"Registro {idx+1} ja processado (CT-e: {str(val).strip()}). Pulando...",
                            level="info",
                        )
                        continue

                nota_fiscal = (
                    str(row[self.job.column_mapping["nota_fiscal"]]).strip()
                    if self.job.column_mapping.get("nota_fiscal") is not None
                    else ""
                )
                tipo_adc = (
                    str(row[self.job.column_mapping["tipo_adc"]]).strip()
                    if self.job.column_mapping.get("tipo_adc") is not None
                    else ""
                )
                
                # Pular blocos com Código de imposto 'IT' (filtro robusto)
                codigo_imposto_val = ""
                codigo_imposto_idx = self._get_codigo_imposto_idx()

                if codigo_imposto_idx < 0 and not self._codigo_imposto_missing_logged:
                    self.log(
                        "Coluna 'Código de imposto' não encontrada no mapeamento automático. "
                        "Seguindo sem filtro de IT para as linhas pendentes.",
                        level="warning",
                    )
                    self._codigo_imposto_missing_logged = True
                
                if codigo_imposto_idx >= 0 and codigo_imposto_idx < len(row):
                    codigo_imposto_val = str(row[codigo_imposto_idx]).strip().upper()
                    if codigo_imposto_val == 'IT':
                        self.log(
                            f"Registro {idx+1} com Código de imposto 'IT' - pulando processamento.",
                            level="info",
                        )
                        continue
                
                valor_cte = (
                    str(row[self.job.column_mapping["valor_cte"]]).strip()
                    if self.job.column_mapping.get("valor_cte") is not None
                    else ""
                )
                senha_ravex = (
                    str(row[self.job.column_mapping["senha_ravex"]]).strip()
                    if self.job.column_mapping.get("senha_ravex") is not None
                    else ""
                )
                transporte = (
                    str(row[self.job.column_mapping["transporte"]]).strip()
                    if self.job.column_mapping.get("transporte") is not None
                    else ""
                )

                self.job.current_nf = nota_fiscal or "N/A"
                self.job.active_item = {
                    "row_number": idx + 1,
                    "nota_fiscal": nota_fiscal,
                    "tipo_adc": tipo_adc,
                    "transporte": transporte,
                }
                self._set_phase("F3")
                self._sync_job_item(idx, "Em Processamento", message="Buscando nota fiscal no BSoft...")
                self._broadcast_progress()
                self.log(
                    f"Processando registro {idx+1}/{len(self.job.data)} - NF: {nota_fiscal}",
                    level="info",
                )

                try:
                    payload = {
                        "nota_fiscal": nota_fiscal,
                        "tipo_adc": tipo_adc,
                        "valor_cte": valor_cte,
                        "senha_ravex": senha_ravex,
                        "transporte": transporte,
                        "codigo_imposto": codigo_imposto_val,
                        "uf": self.job.settings.get("uf"),
                        "should_expand_filter": not filter_expanded,
                        "execute_envios": self.job.execute_envios,
                        "network_delay": int(self.job.settings.get("network_delay", 3000)),
                        "interaction_delay": int(self.job.settings.get("interaction_delay", 500)),
                        "typing_delay": int(self.job.settings.get("typing_delay", 75)),
                    }
                    cte_result = None
                    try:
                        self._set_phase("F4")
                        with self.step("Processar NF", {"nf": nota_fiscal, "index": idx + 1}):
                            cte_result = nota_wf.execute(self.controller.page, payload)
                    except Exception as e:
                        self.log(f"Erro ao processar registro: {e}", level="error")
                        error_message = str(e)
                        known_errors = _load_known_errors()
                        match = _match_known_error(error_message, known_errors)
                        if not match:
                            self.log(
                                "Erro nao classificado em known-errors. Usando error handler.",
                                level="warning",
                            )
                        try:
                            cte_result = self._try_known_error_recovery(
                                nota_wf, payload, str(e), known_errors
                            )
                        except Exception as retry_e:
                            self.log(
                                f"Falha ao aplicar tratativa: {retry_e}",
                                level="error",
                            )
                            error_message = str(retry_e)
                            cte_result = None

                        if not cte_result:
                            self.log(
                                "Acionando recuperacao via error handler.",
                                level="warning",
                            )
                            try:
                                error_workflow.handle_recovery(
                                    self.controller.page, login_wf, self.job.settings
                                )
                            except Exception as recovery_e:
                                self.log(
                                    f"Falha no error handler: {recovery_e}",
                                    level="error",
                                )
                                self.job.status = "FAILED"
                                self.job.is_running = False
                                result = {
                                    "status": "error",
                                    "nota_fiscal": nota_fiscal,
                                    "tipo_adc": tipo_adc,
                                    "cte_number": "",
                                    "message": str(recovery_e),
                                    "timestamp": _now_ts(),
                                }
                                self.job.results.append(result)
                                self._sync_job_item(
                                    idx,
                                    "Erro",
                                    message=str(recovery_e),
                                    raw_error=str(recovery_e),
                                )
                                self._broadcast_progress()
                                break

                            result = {
                                "status": "error",
                                "nota_fiscal": nota_fiscal,
                                "tipo_adc": tipo_adc,
                                "cte_number": "",
                                "message": error_message,
                                "timestamp": _now_ts(),
                            }
                            self.job.results.append(result)
                            self._sync_job_item(
                                idx,
                                "Erro",
                                message=error_message,
                                raw_error=error_message,
                            )
                            self._broadcast_progress()
                            filter_expanded = False
                            continue

                    self._set_phase("F5")
                    cte_number = cte_result.get("cte_number", "")
                    result = {
                        "status": "success",
                        "nota_fiscal": nota_fiscal,
                        "tipo_adc": tipo_adc,
                        "cte_number": cte_number,
                        "message": "Processado com sucesso",
                        "timestamp": _now_ts(),
                    }
                    self.job.results.append(result)
                    self._sync_job_item(
                        idx,
                        "Concluído",
                        cte_gerado=str(cte_number or ""),
                        message="Processado com sucesso",
                    )
                    self._broadcast_progress()

                    filter_expanded = True

                    if cte_output_idx is not None:
                        # garante que a linha atual possui colunas suficientes
                        while len(self.job.data[idx]) <= cte_output_idx:
                            self.job.data[idx].append("")
                        self.job.data[idx][cte_output_idx] = cte_number
                        # Escrita incremental 1:1 (somente linha processada)
                        self._queue_cte_update(self.job.data[idx], id_idx, cte_number)

                        self._save_spreadsheet_partial()

                    self.log(f"Registro processado. CT-e: {cte_number}", level="success")
                    if not self.job.is_running or self.job.stop_requested:
                        break
                    self.delay.custom(int(self.job.settings.get("step_delay", 1500)))
                except Exception as e:
                    self.log(f"Erro ao processar registro: {e}", level="error")
                    screenshot_art_id = None
                    try:
                        if self.controller and self.controller.page:
                            artifacts_dir = ARTIFACTS_DIR / self.job.id
                            artifacts_dir.mkdir(parents=True, exist_ok=True)
                            nf_safe = nota_fiscal.replace("/", "_").replace("\\", "_") if nota_fiscal else "sem_nf"
                            screenshot_path = str((artifacts_dir / f"erro_{idx+1}_{nf_safe}.png").resolve())
                            self.controller.page.screenshot(path=screenshot_path, full_page=True)
                            screenshot_art_id = self._record_artifact("screenshot", screenshot_path)
                    except Exception:
                        pass
                    result = {
                        "status": "error",
                        "nota_fiscal": nota_fiscal,
                        "tipo_adc": tipo_adc,
                        "cte_number": "",
                        "message": str(e),
                        "timestamp": _now_ts(),
                    }
                    self.job.results.append(result)
                    self._sync_job_item(
                        idx,
                        "Erro",
                        message=str(e),
                        raw_error=str(e),
                        screenshot_artifact_id=screenshot_art_id,
                    )
                    self._broadcast_progress()

            if self.job.stop_requested:
                self.job.status = "CANCELLED"
                self.log("Automacao interrompida pelo usuario.", level="warning")
            elif _canonical_status(self.job.status) != "FAILED":
                self.job.status = "COMPLETED"
                self.log("Automacao concluida!", level="success")

        except Exception as e:
            self.job.status = "FAILED"
            self.log(f"Erro critico na automacao: {repr(e)}", level="error")
            self.log(traceback.format_exc(), level="error")
            self._record_error(str(e), traceback.format_exc(), {"stage": "run"})
            try:
                if self.controller and self.controller.page:
                    screenshot_path = str((ARTIFACTS_DIR / self.job.id / "error.png").resolve())
                    self.controller.page.screenshot(path=screenshot_path, full_page=True)
                    self._record_artifact("screenshot", screenshot_path)
            except Exception:
                pass

        finally:
            try:
                if self.controller:
                    trace_path = str((ARTIFACTS_DIR / self.job.id / "trace.zip").resolve())
                    self.controller.stop_tracing(trace_path)
                    self._record_artifact("trace", trace_path)
                    self.controller.stop()
            except Exception:
                pass
            self.job.is_running = False
            self._save_spreadsheet_final()
            self._record_result_spreadsheet_artifacts()
            self._update_progress()
            try:
                artifacts_dir = ARTIFACTS_DIR / self.job.id
                for video in artifacts_dir.glob("**/*.webm"):
                    self._record_artifact("video", str(video.resolve()))
            except Exception:
                pass
            with self._db() as db:
                job_run = db.get(JobRun, self.job.id)
                if job_run:
                    job_run.ended_at = datetime.utcnow()
                    job_run.status = _canonical_status(self.job.status)
                    job_run.current_phase = self.job.current_phase
                    total = len(self.job.results)
                    success_count = len([r for r in self.job.results if r.get("status") == "success"])
                    error_count = len([r for r in self.job.results if r.get("status") == "error"])
                    job_run.totals = total or job_run.totals
                    job_run.success_count = success_count
                    job_run.error_count = error_count
                    if job_run.started_at and job_run.ended_at:
                        job_run.duration_sec = (job_run.ended_at - job_run.started_at).total_seconds()
            self.job.active_item = None
            self._broadcast_progress()

    def _save_spreadsheet_partial(self) -> None:
        if not SAVE_CTE_TO_SPREADSHEET:
            return
        if not self.job.file_path:
            return
        if not self._pending_cte_updates:
            return
        try:
            from openpyxl import load_workbook

            wb = load_workbook(self.job.file_path)
            sheets_updated = self._apply_pending_cte_updates(wb)
            if sheets_updated > 0:
                wb.save(self.job.file_path)
                self.log("Planilha salva automaticamente nas abas encontradas.", level="info")
            self._pending_cte_updates.clear()
        except Exception as e:
            self.log(f"Erro ao salvar planilha automaticamente: {e}", level="error")

    def _save_spreadsheet_final(self) -> None:
        if not SAVE_CTE_TO_SPREADSHEET:
            self.log("Modo teste ativo: CT-e gerado nao foi salvo na planilha.", level="warning")
            return
        if not self.job.file_path:
            return
        if not self._pending_cte_updates:
            return
        try:
            from openpyxl import load_workbook

            wb = load_workbook(self.job.file_path)
            sheets_updated = self._apply_pending_cte_updates(wb)
            if sheets_updated > 0:
                wb.save(self.job.file_path)
                self.log("Planilha salva com sucesso em ambas as abas.", level="success")
            self._pending_cte_updates.clear()
        except Exception as e:
            self.log(f"Erro ao salvar planilha: {e}", level="error")


class JobStore:
    def __init__(self) -> None:
        self.jobs: Dict[str, Job] = {}
        self.files: Dict[str, Dict[str, Any]] = {}

    def create_file(self, file_path: Path, uf: str | None = None) -> Dict[str, Any]:
        reader = ExcelReader()
        data = reader.read(str(file_path), uf=uf)
        selected_path = data.get("file_info", {}).get("full_path", str(file_path))
        source_path = str(file_path)
        treated_path = selected_path if selected_path != source_path else ""
        file_id = str(uuid.uuid4())
        file_payload = {
            "id": file_id,
            "path": selected_path,
            "source_path": source_path,
            "treated_path": treated_path,
            "headers": data["headers"],
            "data": data["data"],
            "file_info": data["file_info"],
            "auto_mapping": reader.auto_map_columns(),
        }
        self.files[file_id] = file_payload
        return file_payload

    def get_file(self, file_id: str) -> Dict[str, Any]:
        if file_id not in self.files:
            raise KeyError("Arquivo nao encontrado")
        return self.files[file_id]

    def create_job(self, payload: Dict[str, Any]) -> Job:
        job_id = _generate_job_id()
        job = Job(id=job_id)
        job.file_id = payload["file_id"]
        file_data = self.get_file(job.file_id)
        job.file_path = file_data["path"]
        job.file_source_path = file_data.get("source_path", "")
        job.treated_file_path = file_data.get("treated_path", "")
        job.headers = file_data["headers"]
        job.data = file_data["data"]
        column_mapping = dict(payload["column_mapping"])
        cte_output_idx = column_mapping.get("cte_output")
        if not isinstance(cte_output_idx, int):
            raise ValueError("Mapeie a coluna 'Saida CTE' antes de iniciar.")
        total_columns = len(file_data.get("headers", []))
        if cte_output_idx < 0 or cte_output_idx >= total_columns:
            raise ValueError(
                f"Mapeamento invalido para 'Saida CTE': indice {cte_output_idx} fora do intervalo de colunas."
            )

        job.column_mapping = column_mapping
        job.execute_envios = payload.get("execute_envios", True)
        job.settings = payload["settings"]
        job.settings_snapshot = payload.get("settings_snapshot", {})
        job.client_ip = payload.get("client_ip", "")
        job.user_agent = payload.get("user_agent", "")
        job.admin_actor = payload.get("admin_actor", "")
        self.jobs[job_id] = job
        return job

    def get_job(self, job_id: str) -> Job:
        if job_id not in self.jobs:
            raise KeyError("Job nao encontrado")
        return self.jobs[job_id]


store = JobStore()
app = FastAPI(title="LogTudo Web API", version="1.0.0", root_path=CLIENT_BASE_PATH)
app.add_middleware(
    SessionMiddleware,
    secret_key=os.getenv("SESSION_SECRET", "change-me"),
    https_only=False,
    same_site="lax",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def strip_base_path_middleware(request: Request, call_next):
    path = request.scope.get("path", "")
    print("DEBUG PATH:", path)
    if APP_BASE_PATH != "/" and path.startswith(APP_BASE_PATH):
        request.scope["path"] = path[len(APP_BASE_PATH):]
        print("DEBUG stripped path:", request.scope["path"])
        if not request.scope["path"]:
            request.scope["path"] = "/"
    return await call_next(request)

@app.get("/static/{file_path:path}")
def static_file(file_path: str) -> Response:
    full_path = DIST_DIR / file_path
    if not full_path.exists() or not full_path.is_file():
        raise HTTPException(status_code=404, detail="Arquivo nao encontrado")
    data = full_path.read_bytes()
    media_type, _ = mimetypes.guess_type(str(full_path))
    return Response(
        content=data,
        media_type=media_type or "application/octet-stream",
        headers={"Cache-Control": "no-cache, no-store, must-revalidate"},
    )


@app.get("/health")
def health_check() -> Dict[str, str]:
    return {"status": "ok"}

def _render_index_html() -> str:
    html = (DIST_DIR / "index.html").read_text(encoding="utf-8")
    html = html.replace(BASE_PATH_PLACEHOLDER, json.dumps(CLIENT_BASE_PATH))
    
    # Força os assets a passarem pela rota explícita /static/ do FastAPI
    # Isso previne que o proxy retorne uma página HTML de erro (Unexpected token '<')
    base = CLIENT_BASE_PATH if CLIENT_BASE_PATH else ""
    html = html.replace('href="./', f'href="{base}/static/')
    html = html.replace('src="./', f'src="{base}/static/')
        
    return html


def _render_admin_html() -> str:
    html = (ADMIN_DIR / "index.html").read_text(encoding="utf-8")
    html = html.replace(BASE_PATH_PLACEHOLDER, json.dumps(CLIENT_BASE_PATH))
    base = CLIENT_BASE_PATH if CLIENT_BASE_PATH else ""
    admin_base = f"{base}{ADMIN_ROUTE}"
    html = html.replace('href="./', f'href="{admin_base}/')
    html = html.replace('src="./', f'src="{admin_base}/')
    return html


@app.get("/")
def index() -> HTMLResponse:
    return HTMLResponse(content=_render_index_html())


@app.get("/index.html")
def index_html() -> HTMLResponse:
    return HTMLResponse(content=_render_index_html())


@app.get("/favicon.ico")
def favicon() -> Response:
    return Response(status_code=204)


@app.get("/manual-usuario")
def manual_index() -> HTMLResponse:
    html = (MANUAL_DIR / "index.html").read_text(encoding="utf-8")
    return HTMLResponse(content=html)


@app.get("/manual-usuario/{file_path:path}")
def manual_file(file_path: str) -> Response:
    full_path = MANUAL_DIR / file_path
    if not full_path.exists() or not full_path.is_file():
        raise HTTPException(status_code=404, detail="Arquivo nao encontrado")
    data = full_path.read_bytes()
    media_type, _ = mimetypes.guess_type(str(full_path))
    return Response(content=data, media_type=media_type or "application/octet-stream")


@app.get(ADMIN_ROUTE)
def admin_index() -> HTMLResponse:
    return HTMLResponse(content=_render_admin_html())


@app.get("/admin")
def admin_legacy_redirect() -> Response:
    return RedirectResponse(url=ADMIN_ROUTE, status_code=307)


@app.get(f"{ADMIN_ROUTE}/{{file_path:path}}")
def admin_file(file_path: str) -> Response:
    if file_path == "index.html":
        return HTMLResponse(content=_render_admin_html())
    full_path = ADMIN_DIR / file_path
    if not full_path.exists() or not full_path.is_file():
        raise HTTPException(status_code=404, detail="Arquivo nao encontrado")
    data = full_path.read_bytes()
    media_type, _ = mimetypes.guess_type(str(full_path))
    return Response(content=data, media_type=media_type or "application/octet-stream")


def _require_admin(_request: Request):
    return None


def _admin_actor(_request: Request) -> str:
    return "admin"


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else ""


def _user_agent(request: Request) -> str:
    return request.headers.get("user-agent", "")


def _resolve_artifact_disk_path(file_path: str, job_id: Optional[str] = None) -> Optional[Path]:
    # Substituir barras invertidas de Windows por barras normais para portabilidade no Linux
    clean_path_str = file_path.replace("\\", "/")
    raw_path = Path(clean_path_str)
    candidates: List[Path] = []

    # 1) Caminho gravado no banco.
    candidates.append(Path(file_path))
    candidates.append(raw_path)

    # 2) Quando o caminho salvo era relativo.
    if not raw_path.is_absolute() and not file_path.startswith("/") and not (len(file_path) > 1 and file_path[1] == ":"):
        candidates.append((ROOT / raw_path).resolve())

    # 3) Caminhos alternativos por nome de arquivo dentro da pasta de artefatos do job.
    filename = raw_path.name
    if job_id and filename:
        candidates.append((ARTIFACTS_DIR / job_id / filename).resolve())

    # 4) Compatibilidade com caminhos antigos de container.
    legacy_prefixes = ["/app/exports/jobs/", "/app/webapp/exports/jobs/"]
    for prefix in legacy_prefixes:
        if clean_path_str.startswith(prefix):
            tail = clean_path_str[len(prefix):].lstrip("/")
            candidates.append((ARTIFACTS_DIR / tail).resolve())

    for candidate in candidates:
        try:
            if candidate.exists() and candidate.is_file():
                return candidate
        except Exception:
            continue
    return None


@app.on_event("startup")
async def _startup() -> None:
    if not DATABASE_URL:
        raise RuntimeError("DATABASE_URL nao configurado")
    ensure_schema_updates(engine)
    ws_manager.main_loop = asyncio.get_running_loop()


def _session_token(request: Request) -> str:
    return (request.headers.get("X-Session-Token") or "").strip()


_job_id_lock = threading.Lock()


def _generate_job_id() -> str:
    """Generate sequential daily batch ID in ddmmaaaa-xxx format (e.g. 14122026-001)."""
    prefix = f"{datetime.now().strftime('%d%m%Y')}-"
    with _job_id_lock:
        max_seq = 0
        try:
            with SessionLocal() as db:
                existing_ids = (
                    db.query(JobRun.id)
                    .filter(JobRun.id.like(f"{prefix}%"))
                    .all()
                )
                for (jid,) in existing_ids:
                    suffix = str(jid or "")[len(prefix):]
                    if suffix.isdigit():
                        max_seq = max(max_seq, int(suffix))
        except Exception:
            pass

        for jid in store.jobs.keys():
            if str(jid).startswith(prefix):
                suffix = str(jid)[len(prefix):]
                if suffix.isdigit():
                    max_seq = max(max_seq, int(suffix))

        return f"{prefix}{max_seq + 1:03d}"


def _check_concurrency_limits(session_token: str) -> None:
    active_jobs = [j for j in store.jobs.values() if j.is_running or j.is_paused]
    if session_token:
        for job in active_jobs:
            if job.session_token == session_token:
                raise HTTPException(
                    status_code=409,
                    detail="Você já possui um lote em andamento nesta sessão. Aguarde ou cancele antes de iniciar outro.",
                )
    if len(active_jobs) >= MAX_CONCURRENT_JOBS:
        raise HTTPException(
            status_code=429,
            detail=f"Limite simultâneo do servidor atingido ({MAX_CONCURRENT_JOBS} lotes ativos). Tente novamente em instantes.",
        )


def _safe_cell(row: List[Any], idx: Optional[int]) -> str:
    if not isinstance(idx, int) or idx < 0 or idx >= len(row):
        return ""
    val = row[idx]
    if val is None:
        return ""
    text = str(val).strip()
    return "" if text.lower() in ("nan", "none") else text


def _validate_rows_and_build_items(
    job_id: str,
    headers: List[str],
    data: List[List[Any]],
    mapping: Dict[str, Any],
) -> tuple[List[str], int, int, List[Dict[str, Any]], List[JobItem]]:
    total_cols = len(headers)
    missing_columns: List[str] = []
    for col_def in REQUIRED_COLUMNS:
        idx = mapping.get(col_def["key"])
        if not isinstance(idx, int) or idx < 0 or idx >= total_cols:
            missing_columns.append(col_def["key"])

    row_errors: List[Dict[str, Any]] = []
    items: List[JobItem] = []
    valid_count = 0
    invalid_count = 0

    nf_idx = mapping.get("nota_fiscal")
    adc_idx = mapping.get("tipo_adc")
    val_idx = mapping.get("valor_cte")
    ravex_idx = mapping.get("senha_ravex")
    transp_idx = mapping.get("transporte")
    cte_idx = mapping.get("cte_output")

    for row_idx, row in enumerate(data):
        row_num = row_idx + 1
        nota_fiscal = _safe_cell(row, nf_idx)
        tipo_adc = _safe_cell(row, adc_idx)
        valor_cte = _safe_cell(row, val_idx)
        senha_ravex = _safe_cell(row, ravex_idx)
        transporte = _safe_cell(row, transp_idx)
        cte_gerado = _safe_cell(row, cte_idx)

        issues: List[str] = []
        if not missing_columns:
            if not nota_fiscal:
                issues.append("Nota Fiscal ausente")
            if not tipo_adc:
                issues.append("Tipo ADC ausente")
        else:
            issues.append("Mapeamento de colunas incompleto")

        if cte_gerado and cte_gerado not in ("0", "0.0"):
            status = "Concluído"
            msg = f"Já processado anteriormente (CT-e {cte_gerado})"
            valid_count += 1
        elif issues:
            status = "Falha na Validação"
            msg = "; ".join(issues)
            invalid_count += 1
            row_errors.append({"row": row_num, "nota_fiscal": nota_fiscal, "reason": msg})
        else:
            status = "Pendente"
            msg = "Pronto para processamento"
            valid_count += 1

        raw_obj = {headers[i] if i < len(headers) else f"col_{i}": _safe_cell(row, i) for i in range(len(row))}
        items.append(
            JobItem(
                id=str(uuid.uuid4()),
                job_id=job_id,
                row_number=row_num,
                nota_fiscal=nota_fiscal,
                tipo_adc=tipo_adc,
                valor_cte=valor_cte,
                senha_ravex=senha_ravex,
                transporte=transporte,
                cte_gerado=cte_gerado,
                status=status,
                message=msg,
                raw_data=raw_obj,
            )
        )

    return missing_columns, valid_count, invalid_count, row_errors, items


def _serialize_job_run(jr: JobRun, mem_job: Optional[Job] = None) -> Dict[str, Any]:
    total = jr.totals or 0
    success = jr.success_count or 0
    error = jr.error_count or 0
    if mem_job is not None:
        status = _canonical_status(mem_job.status)
        phase = mem_job.current_phase
        percent = round((mem_job.progress or 0.0) / 100.0, 4)
        if mem_job.results:
            success = len([r for r in mem_job.results if r.get("status") == "success"])
            error = len([r for r in mem_job.results if r.get("status") == "error"])
        total = mem_job.total_steps or len(mem_job.data) or total
    else:
        status = _canonical_status(jr.status)
        phase = jr.current_phase or ("F5" if status == "COMPLETED" else "F1")
        percent = round((success + error) / total, 4) if total > 0 and status in {"RUNNING", "PAUSED"} else (1.0 if status == "COMPLETED" else 0.0)

    return {
        "id": jr.id,
        "filename": jr.filename or "planilha.xlsx",
        "status": status,
        "current_phase": phase,
        "percent": percent,
        "total_items": total,
        "success_count": success,
        "error_count": error,
        "invalid_count": jr.invalid_count or 0,
        "uf": jr.uf or "",
        "executar_envios": bool(jr.executar_envios),
        "session_token": jr.session_token or "",
        "username": jr.username or "",
        "duration_seconds": jr.duration_sec,
        "created_at": jr.started_at.isoformat() if jr.started_at else None,
        "ended_at": jr.ended_at.isoformat() if jr.ended_at else None,
        "file_id": jr.file_id or "",
        "mapping": jr.mapping_json or {},
    }


def _serialize_job_item(it: JobItem) -> Dict[str, Any]:
    return {
        "id": it.id,
        "job_id": it.job_id,
        "row_number": it.row_number,
        "nota_fiscal": it.nota_fiscal or "",
        "tipo_adc": it.tipo_adc or "",
        "valor_cte": it.valor_cte or "",
        "senha_ravex": it.senha_ravex or "",
        "transporte": it.transporte or "",
        "cte_gerado": it.cte_gerado or "",
        "status": it.status or "Pendente",
        "message": it.message or "",
        "raw_error": it.raw_error or "",
        "screenshot_artifact_id": it.screenshot_artifact_id or "",
        "raw_data": it.raw_data or {},
        "updated_at": it.updated_at.isoformat() if it.updated_at else None,
    }


@app.post("/api/files")
def upload_file(file: UploadFile = File(...), uf: Optional[str] = Form(None)) -> Dict[str, Any]:
    if not file.filename:
        raise HTTPException(status_code=400, detail="Arquivo invalido")
    file_id = str(uuid.uuid4())
    ext = Path(file.filename).suffix.lower()
    if ext not in (".xlsx", ".xls", ".csv"):
        raise HTTPException(status_code=400, detail="Formato nao suportado")
    dest = UPLOAD_DIR / f"{file_id}{ext}"
    with dest.open("wb") as f:
        f.write(file.file.read())
    file_payload = store.create_file(dest, uf=uf)
    treated_path = file_payload.get("file_info", {}).get("full_path")
    if uf and treated_path and str(treated_path) != str(dest):
        print(f"[upload] {uf.strip()} detectada: usando arquivo tratado {treated_path}")
    preview = {
        "headers": file_payload["headers"],
        "rows": file_payload["data"][:10],
        "total_rows": len(file_payload["data"]),
        "total_columns": len(file_payload["headers"]),
    }
    return {
        "fileId": file_payload["id"],
        "fileInfo": file_payload["file_info"],
        "preview": preview,
        "autoMapping": file_payload["auto_mapping"],
    }


@app.get("/api/files/{file_id}/preview")
def file_preview(file_id: str) -> Dict[str, Any]:
    try:
        file_data = store.get_file(file_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="Arquivo nao encontrado")
    return {
        "headers": file_data["headers"],
        "rows": file_data["data"][:10],
        "total_rows": len(file_data["data"]),
        "total_columns": len(file_data["headers"]),
    }


@app.post("/api/jobs")
def create_job(request: Request, payload: Dict[str, Any]) -> Dict[str, Any]:
    session_token = _session_token(request)
    _check_concurrency_limits(session_token)
    if "fileId" not in payload or "columnMapping" not in payload or "settings" not in payload:
        raise HTTPException(status_code=400, detail="Payload invalido")
    settings = payload.get("settings") or {}
    if not settings.get("username") or not settings.get("password"):
        raise HTTPException(status_code=400, detail="Credenciais nao configuradas")
    settings_snapshot = {
        **{k: v for k, v in settings.items() if k != "password"},
        "password": "***",
    }

    try:
        job = store.create_job(
            {
                "file_id": payload["fileId"],
                "column_mapping": payload["columnMapping"],
                "execute_envios": payload.get("executeEnvios", False),
                "settings": settings,
                "settings_snapshot": settings_snapshot,
                "client_ip": _client_ip(request),
                "user_agent": _user_agent(request),
            }
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    runner = JobRunner(job)
    thread = threading.Thread(target=runner.run, daemon=True)
    thread.start()
    return {"jobId": job.id}


@app.get("/api/jobs/active")
def get_active_job() -> Dict[str, Any]:
    active_jobs = [j for j in store.jobs.values() if j.is_running]
    if active_jobs:
        job = active_jobs[0]
        return {
            "jobId": job.id,
            "status": job.status,
            "fileId": job.file_id,
            "progress": job.progress,
        }
    return {"jobId": None}


@app.get("/api/jobs/{job_id}/status")
def job_status(job_id: str) -> Dict[str, Any]:
    try:
        job = store.get_job(job_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="Job nao encontrado")
    return {
        "status": job.status,
        "progress": job.progress,
        "currentStep": job.current_step,
        "totalSteps": job.total_steps,
        "currentNF": job.current_nf,
        "isPaused": job.is_paused,
        "fileId": job.file_id,
        "columnMapping": job.column_mapping,
        "fileName": Path(job.file_path).name if job.file_path else "-",
    }


@app.post("/api/jobs/{job_id}/pause")
def pause_job(job_id: str) -> Dict[str, Any]:
    try:
        job = store.get_job(job_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="Job nao encontrado")
    job.is_paused = True
    job.status = "PAUSED"
    job.add_log("WARNING", "Automacao pausada pelo usuario.")
    with SessionLocal() as db:
        jr = db.get(JobRun, job_id)
        if jr:
            jr.status = "PAUSED"
        db.add(
            JobAction(
                job_id=job_id,
                action_type="pause",
                actor=job.settings.get("username"),
                ip=job.client_ip,
            )
        )
        db.commit()
    ws_manager.broadcast_sync(job_id, {"type": "progress", "data": {"status": "PAUSED", "current_phase": job.current_phase}})
    return {"status": "PAUSED"}


@app.post("/api/jobs/{job_id}/resume")
def resume_job(job_id: str) -> Dict[str, Any]:
    try:
        job = store.get_job(job_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="Job nao encontrado")
    job.is_paused = False
    job.status = "RUNNING"
    job.add_log("INFO", "Automacao retomada.")
    with SessionLocal() as db:
        jr = db.get(JobRun, job_id)
        if jr:
            jr.status = "RUNNING"
        db.add(
            JobAction(
                job_id=job_id,
                action_type="resume",
                actor=job.settings.get("username"),
                ip=job.client_ip,
            )
        )
        db.commit()
    ws_manager.broadcast_sync(job_id, {"type": "progress", "data": {"status": "RUNNING", "current_phase": job.current_phase}})
    return {"status": "RUNNING"}


@app.post("/api/jobs/{job_id}/stop")
def stop_job(job_id: str) -> Dict[str, Any]:
    try:
        job = store.get_job(job_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="Job nao encontrado")
    job.stop_requested = True
    job.is_running = False
    job.is_paused = False
    job.status = "CANCELLED"
    job.add_log("WARNING", "Automacao interrompida pelo usuario.")
    with SessionLocal() as db:
        jr = db.get(JobRun, job_id)
        if jr:
            jr.status = "CANCELLED"
        db.add(
            JobAction(
                job_id=job_id,
                action_type="stop",
                actor=job.settings.get("username"),
                ip=job.client_ip,
            )
        )
        db.commit()
    ws_manager.broadcast_sync(job_id, {"type": "progress", "data": {"status": "CANCELLED", "current_phase": job.current_phase}})
    return {"status": "CANCELLED"}


@app.get("/api/jobs/{job_id}/logs")
def job_logs(job_id: str) -> Dict[str, Any]:
    job = store.get_job(job_id)
    return {
        "logs": [
            {"timestamp": l.timestamp, "level": l.level, "message": l.message}
            for l in job.logs
        ]
    }


@app.post("/api/jobs/{job_id}/logs/clear")
def clear_job_logs(job_id: str) -> Dict[str, Any]:
    try:
        job = store.get_job(job_id)
        job.logs.clear()
        return {"status": "ok"}
    except KeyError:
        raise HTTPException(status_code=404, detail="Job nao encontrado")


@app.get("/api/jobs/{job_id}/logs/stream")
def job_logs_stream(job_id: str) -> StreamingResponse:
    try:
        job = store.get_job(job_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="Job nao encontrado")

    def event_stream():
        last_keepalive = time.time()
        sent_count = 0
        while True:
            # Se a lista de logs foi limpa, reseta o ponteiro
            if sent_count > len(job.logs):
                sent_count = len(job.logs)

            if sent_count < len(job.logs):
                while sent_count < len(job.logs):
                    entry = job.logs[sent_count]
                    payload = json.dumps(
                        {
                            "timestamp": entry.timestamp,
                            "level": entry.level,
                            "message": entry.message,
                        },
                        ensure_ascii=False,
                    )
                    yield f"data: {payload}\n\n"
                    sent_count += 1
            else:
                time.sleep(0.5)
                now = time.time()
                if now - last_keepalive > 10:
                    yield "event: ping\ndata: {}\n\n"
                    last_keepalive = now
                if job.status in ("completed", "stopped", "error") and sent_count >= len(job.logs):
                    break

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@app.get("/api/jobs/{job_id}/results")
def job_results(job_id: str) -> Dict[str, Any]:
    job = store.get_job(job_id)
    return {"results": job.results}


@app.post("/api/jobs/{job_id}/export")
def export_results(job_id: str, payload: Dict[str, Any]) -> FileResponse:
    job = store.get_job(job_id)
    fmt = payload.get("format", "xlsx")
    writer = SpreadsheetWriter()
    export_name = f"resultados_{job_id}.{fmt}"
    export_path = EXPORT_DIR / export_name

    if fmt == "xlsx":
        writer.export_results(job.results, str(export_path))
    elif fmt == "csv":
        writer.export_results_csv(job.results, str(export_path))
    else:
        raise HTTPException(status_code=400, detail="Formato invalido")

    with SessionLocal() as db:
        db.add(
            JobAction(
                job_id=job_id,
                action_type=f"export_{fmt}",
                actor=job.settings.get("username"),
                ip=job.client_ip,
            )
        )
        db.commit()

    return FileResponse(export_path)


RESULT_SPREADSHEET_TYPES = ("planilha_preenchida", "planilha_tratada", "planilha_tratada_ba")


@app.get("/api/results/files")
def list_results_files(limit: int = 100, offset: int = 0) -> Dict[str, Any]:
    with SessionLocal() as db:
        artifacts = (
            db.query(JobArtifact)
            .filter(JobArtifact.type.in_(RESULT_SPREADSHEET_TYPES))
            .order_by(JobArtifact.created_at.desc())
            .offset(max(offset, 0))
            .limit(min(max(limit, 1), 500))
            .all()
        )

        items = []
        for artifact in artifacts:
            job = db.get(JobRun, artifact.job_id) if artifact.job_id else None
            resolved = _resolve_artifact_disk_path(artifact.file_path, artifact.job_id)
            file_name = Path(artifact.file_path).name if artifact.file_path else "arquivo"
            uf = ""
            if job and isinstance(job.settings_snapshot, dict):
                uf = str(job.settings_snapshot.get("uf") or "")

            items.append(
                {
                    "id": artifact.id,
                    "job_id": artifact.job_id,
                    "job_status": job.status if job else "",
                    "job_started_at": job.started_at if job else None,
                    "uf": uf,
                    "type": artifact.type,
                    "file_name": file_name,
                    "file_path": artifact.file_path,
                    "created_at": artifact.created_at,
                    "available": bool(resolved),
                }
            )
        return {"items": items}


@app.get("/api/results/files/{artifact_id}/download")
def download_results_file(artifact_id: str) -> FileResponse:
    with SessionLocal() as db:
        artifact = db.get(JobArtifact, artifact_id)
        if not artifact:
            raise HTTPException(status_code=404, detail="Arquivo nao encontrado")
        if artifact.type not in RESULT_SPREADSHEET_TYPES:
            raise HTTPException(status_code=400, detail="Tipo de arquivo invalido para este endpoint")

    artifact_path = _resolve_artifact_disk_path(artifact.file_path, artifact.job_id)
    if not artifact_path:
        raise HTTPException(status_code=404, detail="Arquivo do resultado nao encontrado")

    media_type, _ = mimetypes.guess_type(str(artifact_path))
    headers = {"Content-Disposition": f'attachment; filename="{artifact_path.name}"'}
    return FileResponse(
        path=str(artifact_path),
        media_type=media_type or "application/octet-stream",
        headers=headers,
    )


@app.post("/api/results/files/delete")
def delete_results_files(payload: Dict[str, Any]) -> Dict[str, Any]:
    if not RESET_LOGS_PASSWORD:
        raise HTTPException(status_code=503, detail="Senha de reset nao configurada no ambiente")

    password = str(payload.get("password") or "")
    if not hmac.compare_digest(password, RESET_LOGS_PASSWORD):
        raise HTTPException(status_code=401, detail="Senha de confirmacao invalida")

    artifact_ids = payload.get("artifact_ids") or []
    if not isinstance(artifact_ids, list) or not artifact_ids:
        raise HTTPException(status_code=400, detail="Nenhum arquivo selecionado")

    if any(job.is_running for job in store.jobs.values()):
        raise HTTPException(status_code=409, detail="Existe automacao em execucao. Pare antes de apagar planilhas.")

    deleted_ids: List[str] = []
    with SessionLocal() as db:
        artifacts = (
            db.query(JobArtifact)
            .filter(JobArtifact.id.in_(artifact_ids), JobArtifact.type.in_(RESULT_SPREADSHEET_TYPES))
            .all()
        )
        if not artifacts:
            return {"status": "ok", "deleted": 0, "deleted_ids": []}

        ids_to_delete = {a.id for a in artifacts}
        paths_to_try: List[tuple[str, Optional[str]]] = []

        for artifact in artifacts:
            paths_to_try.append((artifact.file_path, artifact.job_id))
            deleted_ids.append(artifact.id)
            db.delete(artifact)

        db.commit()

        for file_path, job_id in paths_to_try:
            refs = (
                db.query(JobArtifact)
                .filter(JobArtifact.file_path == file_path)
                .count()
            )
            if refs > 0:
                continue
            resolved = _resolve_artifact_disk_path(file_path, job_id)
            if resolved:
                try:
                    resolved.unlink(missing_ok=True)
                except Exception:
                    pass

    return {"status": "ok", "deleted": len(deleted_ids), "deleted_ids": deleted_ids}


@app.get("/api/admin/summary")
def admin_summary(request: Request) -> Dict[str, Any]:
    _require_admin(request)
    with SessionLocal() as db:
        total_jobs = db.query(JobRun).count()
        success_jobs = db.query(JobRun).filter(JobRun.status == "completed").count()
        error_jobs = db.query(JobRun).filter(JobRun.status == "error").count()
        running_jobs = db.query(JobRun).filter(JobRun.status == "running").count()
        return {
            "total_jobs": total_jobs,
            "success_jobs": success_jobs,
            "error_jobs": error_jobs,
            "running_jobs": running_jobs,
        }


@app.get("/api/admin/jobs")
def admin_jobs(request: Request, limit: int = 50, offset: int = 0, status: Optional[str] = None):
    _require_admin(request)
    with SessionLocal() as db:
        q = db.query(JobRun)
        if status:
            q = q.filter(JobRun.status == status)
        items = (
            q.order_by(JobRun.started_at.desc())
            .offset(offset)
            .limit(min(limit, 200))
            .all()
        )
        return {
            "items": [
                {
                    "id": j.id,
                    "started_at": j.started_at,
                    "ended_at": j.ended_at,
                    "status": j.status,
                    "username": j.username,
                    "ip": j.ip,
                    "totals": j.totals,
                    "success_count": j.success_count,
                    "error_count": j.error_count,
                    "duration_sec": j.duration_sec,
                }
                for j in items
            ]
        }


@app.get("/api/admin/jobs/{job_id}")
def admin_job_detail(request: Request, job_id: str):
    _require_admin(request)
    with SessionLocal() as db:
        j = db.get(JobRun, job_id)
        if not j:
            raise HTTPException(status_code=404, detail="Job nao encontrado")
        return {
            "id": j.id,
            "started_at": j.started_at,
            "ended_at": j.ended_at,
            "status": j.status,
            "username": j.username,
            "ip": j.ip,
            "user_agent": j.user_agent,
            "totals": j.totals,
            "success_count": j.success_count,
            "error_count": j.error_count,
            "duration_sec": j.duration_sec,
            "settings_snapshot": j.settings_snapshot,
        }


@app.get("/api/admin/jobs/{job_id}/actions")
def admin_job_actions(request: Request, job_id: str):
    _require_admin(request)
    with SessionLocal() as db:
        items = (
            db.query(JobAction)
            .filter(JobAction.job_id == job_id)
            .order_by(JobAction.timestamp.desc())
            .all()
        )
        return {
            "items": [
                {
                    "id": a.id,
                    "action_type": a.action_type,
                    "actor": a.actor,
                    "timestamp": a.timestamp,
                    "ip": a.ip,
                    "metadata": a.metadata_json,
                }
                for a in items
            ]
        }


@app.get("/api/admin/jobs/{job_id}/steps")
def admin_job_steps(request: Request, job_id: str):
    _require_admin(request)
    with SessionLocal() as db:
        items = (
            db.query(JobStep)
            .filter(JobStep.job_id == job_id)
            .order_by(JobStep.started_at.asc())
            .all()
        )
        return {
            "items": [
                {
                    "id": s.id,
                    "name": s.name,
                    "status": s.status,
                    "started_at": s.started_at,
                    "ended_at": s.ended_at,
                    "metadata": s.metadata_json,
                }
                for s in items
            ]
        }


@app.get("/api/admin/jobs/{job_id}/artifacts")
def admin_job_artifacts(request: Request, job_id: str):
    _require_admin(request)
    with SessionLocal() as db:
        items = (
            db.query(JobArtifact)
            .filter(JobArtifact.job_id == job_id)
            .order_by(JobArtifact.created_at.desc())
            .all()
        )
        return {
            "items": [
                {
                    "id": a.id,
                    "type": a.type,
                    "file_path": a.file_path,
                    "created_at": a.created_at,
                    "available": bool(_resolve_artifact_disk_path(a.file_path, a.job_id)),
                }
                for a in items
            ]
        }


@app.get("/api/admin/artifacts/{artifact_id}/file")
def admin_artifact_file(request: Request, artifact_id: str):
    _require_admin(request)
    with SessionLocal() as db:
        artifact = db.get(JobArtifact, artifact_id)
        if not artifact:
            raise HTTPException(status_code=404, detail="Artefato nao encontrado")

    artifact_path = _resolve_artifact_disk_path(artifact.file_path, artifact.job_id)
    if not artifact_path:
        raise HTTPException(status_code=404, detail="Arquivo do artefato nao encontrado")

    media_type, _ = mimetypes.guess_type(str(artifact_path))
    headers = {"Content-Disposition": f'inline; filename="{artifact_path.name}"'}
    return FileResponse(
        path=str(artifact_path),
        media_type=media_type or "application/octet-stream",
        headers=headers,
    )


@app.get("/api/admin/jobs/{job_id}/browser-logs")
def admin_job_browser_logs(request: Request, job_id: str):
    _require_admin(request)
    with SessionLocal() as db:
        items = (
            db.query(BrowserLog)
            .filter(BrowserLog.job_id == job_id)
            .order_by(BrowserLog.timestamp.desc())
            .limit(500)
            .all()
        )
        return {
            "items": [
                {
                    "id": l.id,
                    "level": l.level,
                    "message": l.message,
                    "url": l.url,
                    "timestamp": l.timestamp,
                    "type": l.type,
                }
                for l in items
            ]
        }


@app.get("/api/admin/jobs/{job_id}/errors")
def admin_job_errors(request: Request, job_id: str):
    _require_admin(request)
    with SessionLocal() as db:
        items = (
            db.query(JobError)
            .filter(JobError.job_id == job_id)
            .order_by(JobError.timestamp.desc())
            .all()
        )
        return {
            "items": [
                {
                    "id": e.id,
                    "message": e.message,
                    "stack": e.stack,
                    "timestamp": e.timestamp,
                    "context": e.context,
                }
                for e in items
            ]
        }


@app.post("/api/admin/artifacts/{artifact_id}/delete")
def admin_delete_artifact(request: Request, artifact_id: str):
    _require_admin(request)
    with SessionLocal() as db:
        artifact = db.get(JobArtifact, artifact_id)
        if not artifact:
            raise HTTPException(status_code=404, detail="Artefato nao encontrado")
        try:
            Path(artifact.file_path).unlink(missing_ok=True)
        except Exception:
            pass
        db.delete(artifact)
        db.commit()
    return {"status": "ok"}


@app.post("/api/admin/reset-logs")
def admin_reset_logs(request: Request, payload: Dict[str, Any]):
    _require_admin(request)
    if not RESET_LOGS_PASSWORD:
        raise HTTPException(status_code=503, detail="Senha de reset nao configurada no ambiente")

    password = str(payload.get("password") or "")
    if not hmac.compare_digest(password, RESET_LOGS_PASSWORD):
        raise HTTPException(status_code=401, detail="Senha de confirmacao invalida")

    if any(job.is_running for job in store.jobs.values()):
        raise HTTPException(status_code=409, detail="Existe automacao em execucao. Pare antes de resetar os logs.")

    with SessionLocal() as db:
        artifacts = db.query(JobArtifact).all()
        for artifact in artifacts:
            artifact_path = _resolve_artifact_disk_path(artifact.file_path, artifact.job_id)
            if artifact_path:
                try:
                    artifact_path.unlink(missing_ok=True)
                except Exception:
                    pass

        db.query(BrowserLog).delete(synchronize_session=False)
        db.query(JobArtifact).delete(synchronize_session=False)
        db.query(JobError).delete(synchronize_session=False)
        db.query(JobStep).delete(synchronize_session=False)
        db.query(JobAction).delete(synchronize_session=False)
        db.query(JobRun).delete(synchronize_session=False)
        db.commit()

    try:
        if ARTIFACTS_DIR.exists():
            for item in ARTIFACTS_DIR.iterdir():
                if item.is_dir():
                    shutil.rmtree(item, ignore_errors=True)
                else:
                    item.unlink(missing_ok=True)
    except Exception:
        pass

    store.jobs.clear()
    return {"status": "ok"}


# ==============================================================================
# Contrato Web Automation Interface v2 (REST + WebSocket + Multi-Operador)
# ==============================================================================


@app.get("/health/ready")
def health_ready() -> Dict[str, str]:
    return {"status": "ready"}


@app.get("/api/known-errors")
def get_known_errors() -> Dict[str, Any]:
    return _load_known_errors()


@app.get("/api/config")
def get_runtime_config() -> Dict[str, Any]:
    return _load_runtime_config()


@app.put("/api/config")
def update_runtime_config(payload: Dict[str, Any]) -> Dict[str, Any]:
    if RESET_LOGS_PASSWORD:
        password = str(payload.get("admin_password") or "")
        if not password or not hmac.compare_digest(password, RESET_LOGS_PASSWORD):
            raise HTTPException(status_code=403, detail="Senha administrativa inválida para alterar configurações técnicas.")
    return _save_runtime_config(payload)


@app.post("/api/jobs/upload-and-validate")
def upload_and_validate_job(
    request: Request,
    file: UploadFile = File(...),
    uf: Optional[str] = Form(None),
    mapping: Optional[str] = Form(None),
) -> Dict[str, Any]:
    if not file.filename:
        raise HTTPException(status_code=400, detail="Selecione uma planilha válida (.xlsx, .xls ou .csv).")
    ext = Path(file.filename).suffix.lower()
    if ext not in (".xlsx", ".xls", ".csv"):
        raise HTTPException(status_code=400, detail="Formato não suportado. Envie um arquivo .xlsx, .xls ou .csv.")

    file_id = str(uuid.uuid4())
    dest = UPLOAD_DIR / f"{file_id}{ext}"
    with dest.open("wb") as f:
        f.write(file.file.read())

    try:
        file_payload = store.create_file(dest, uf=uf)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Não foi possível ler a planilha: {exc}")

    headers: List[str] = file_payload["headers"]
    data: List[List[Any]] = file_payload["data"]
    auto_mapping: Dict[str, int] = dict(file_payload["auto_mapping"] or {})

    if mapping:
        try:
            parsed = json.loads(mapping)
            if isinstance(parsed, dict):
                for k, v in parsed.items():
                    if isinstance(v, int):
                        auto_mapping[k] = v
        except Exception:
            pass

    job_id = _generate_job_id()
    missing_columns, valid_count, invalid_count, row_errors, items = _validate_rows_and_build_items(
        job_id, headers, data, auto_mapping
    )
    detected_count = len(REQUIRED_COLUMNS) - len(missing_columns)
    session_token = _session_token(request)

    with SessionLocal() as db:
        jr = JobRun(
            id=job_id,
            started_at=datetime.utcnow(),
            status="PENDING",
            ip=_client_ip(request),
            user_agent=_user_agent(request),
            totals=len(data),
            success_count=0,
            error_count=0,
            invalid_count=invalid_count,
            filename=file.filename,
            session_token=session_token or None,
            uf=uf or _load_runtime_config().get("default_uf", "Bahia"),
            executar_envios=0,
            current_phase="F1",
            file_id=file_payload["id"],
            mapping_json=auto_mapping,
        )
        db.add(jr)
        for it in items:
            db.add(it)
        db.commit()
        db.refresh(jr)
        serialized_job = _serialize_job_run(jr)
        serialized_items = [_serialize_job_item(it) for it in items]

    return {
        "job_id": job_id,
        "file_id": file_payload["id"],
        "filename": file.filename,
        "is_valid": len(missing_columns) == 0,
        "headers": headers,
        "auto_mapping": auto_mapping,
        "detected_columns_count": detected_count,
        "total_required_columns": len(REQUIRED_COLUMNS),
        "missing_columns": missing_columns,
        "total_rows": len(data),
        "valid_rows_count": valid_count,
        "invalid_rows_count": invalid_count,
        "row_errors": row_errors[:50],
        "items": serialized_items,
        "job": serialized_job,
    }


@app.put("/api/jobs/{job_id}/mapping")
def update_job_mapping(job_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    column_mapping = payload.get("column_mapping") or {}
    if not isinstance(column_mapping, dict):
        raise HTTPException(status_code=400, detail="Mapeamento inválido.")

    with SessionLocal() as db:
        jr = db.get(JobRun, job_id)
        if not jr:
            raise HTTPException(status_code=404, detail="Lote não encontrado.")
        if _canonical_status(jr.status) != "PENDING":
            raise HTTPException(status_code=409, detail="Só é possível alterar colunas antes de iniciar o lote.")
        if not jr.file_id:
            raise HTTPException(status_code=400, detail="Arquivo do lote não disponível para remapeamento.")
        try:
            file_data = store.get_file(jr.file_id)
        except KeyError:
            raise HTTPException(status_code=404, detail="Arquivo do lote expirou; faça o upload novamente.")

        missing_columns, valid_count, invalid_count, row_errors, items = _validate_rows_and_build_items(
            job_id, file_data["headers"], file_data["data"], column_mapping
        )
        db.query(JobItem).filter(JobItem.job_id == job_id).delete(synchronize_session=False)
        for it in items:
            db.add(it)
        jr.mapping_json = column_mapping
        jr.invalid_count = invalid_count
        db.commit()
        db.refresh(jr)

        return {
            "job_id": job_id,
            "is_valid": len(missing_columns) == 0,
            "auto_mapping": column_mapping,
            "detected_columns_count": len(REQUIRED_COLUMNS) - len(missing_columns),
            "total_required_columns": len(REQUIRED_COLUMNS),
            "missing_columns": missing_columns,
            "total_rows": len(file_data["data"]),
            "valid_rows_count": valid_count,
            "invalid_rows_count": invalid_count,
            "row_errors": row_errors[:50],
            "items": [_serialize_job_item(it) for it in items],
            "job": _serialize_job_run(jr),
        }


@app.post("/api/jobs/{job_id}/start")
def start_validated_job(job_id: str, request: Request, payload: Dict[str, Any]) -> Dict[str, Any]:
    session_token = _session_token(request)
    _check_concurrency_limits(session_token)

    username = str(payload.get("username") or "").strip()
    password = str(payload.get("password") or "").strip()
    if not username or not password:
        raise HTTPException(status_code=400, detail="Informe usuário e senha do BSoft antes de iniciar.")

    runtime_cfg = _load_runtime_config()
    uf = str(payload.get("uf") or runtime_cfg.get("default_uf") or "Bahia").strip()
    execute_envios = bool(payload.get("execute_envios", False))

    with SessionLocal() as db:
        jr = db.get(JobRun, job_id)
        if not jr:
            raise HTTPException(status_code=404, detail="Lote não encontrado.")
        if _canonical_status(jr.status) in {"RUNNING", "PAUSED"}:
            raise HTTPException(status_code=409, detail="Este lote já está em execução.")
        if not jr.file_id:
            raise HTTPException(status_code=400, detail="Arquivo do lote não encontrado.")

        try:
            file_data = store.get_file(jr.file_id)
        except KeyError:
            raise HTTPException(status_code=404, detail="Arquivo do lote não está mais em memória; reenvie a planilha.")

        column_mapping = payload.get("column_mapping") or jr.mapping_json or file_data.get("auto_mapping") or {}
        cte_output_idx = column_mapping.get("cte_output")
        if not isinstance(cte_output_idx, int) or cte_output_idx < 0 or cte_output_idx >= len(file_data["headers"]):
            raise HTTPException(status_code=400, detail="Mapeie a coluna 'Saída CT-e' antes de iniciar.")

        db_items = (
            db.query(JobItem)
            .filter(JobItem.job_id == job_id)
            .order_by(JobItem.row_number.asc())
            .all()
        )
        item_ids_by_row = {it.row_number - 1: it.id for it in db_items}

        settings = {
            "username": username,
            "password": password,
            "uf": uf,
            "step_delay": int(payload.get("step_delay") or runtime_cfg["step_delay"]),
            "page_timeout": int(payload.get("page_timeout") or runtime_cfg["page_timeout"]),
            "network_delay": int(payload.get("network_delay") or runtime_cfg["network_delay"]),
            "interaction_delay": int(payload.get("interaction_delay") or runtime_cfg["interaction_delay"]),
            "typing_delay": int(payload.get("typing_delay") or runtime_cfg["typing_delay"]),
        }
        settings_snapshot = {**{k: v for k, v in settings.items() if k != "password"}, "password": "***"}

        job = Job(id=job_id)
        job.file_id = jr.file_id
        job.file_path = file_data["path"]
        job.file_source_path = file_data.get("source_path", "")
        job.treated_file_path = file_data.get("treated_path", "")
        job.headers = file_data["headers"]
        job.data = file_data["data"]
        job.column_mapping = dict(column_mapping)
        job.execute_envios = execute_envios
        job.settings = settings
        job.settings_snapshot = settings_snapshot
        job.client_ip = _client_ip(request)
        job.user_agent = _user_agent(request)
        job.session_token = session_token or (jr.session_token or "")
        job.uf = uf
        job.filename = jr.filename or Path(job.file_path).name
        job.invalid_count = jr.invalid_count or 0
        job.item_ids_by_row = item_ids_by_row
        job.status = "RUNNING"
        store.jobs[job_id] = job

        jr.status = "RUNNING"
        jr.uf = uf
        jr.executar_envios = 1 if execute_envios else 0
        jr.username = username
        if session_token:
            jr.session_token = session_token
        db.commit()

    runner = JobRunner(job)
    thread = threading.Thread(target=runner.run, daemon=True)
    thread.start()
    return {"job_id": job_id, "status": "RUNNING"}


@app.post("/api/jobs/{job_id}/cancel")
def cancel_job_v2(job_id: str) -> Dict[str, Any]:
    return stop_job(job_id)


@app.get("/api/jobs")
def list_jobs_v2(limit: int = 100, offset: int = 0) -> Dict[str, Any]:
    with SessionLocal() as db:
        rows = (
            db.query(JobRun)
            .order_by(JobRun.started_at.desc())
            .offset(offset)
            .limit(min(limit, 200))
            .all()
        )
        jobs_list = [_serialize_job_run(jr, store.jobs.get(jr.id)) for jr in rows]
    return {"jobs": jobs_list}


@app.get("/api/jobs/{job_id}")
def get_job_detail_v2(job_id: str) -> Dict[str, Any]:
    with SessionLocal() as db:
        jr = db.get(JobRun, job_id)
        if not jr:
            raise HTTPException(status_code=404, detail="Lote não encontrado.")
        items = (
            db.query(JobItem)
            .filter(JobItem.job_id == job_id)
            .order_by(JobItem.row_number.asc())
            .all()
        )
        artifacts = (
            db.query(JobArtifact)
            .filter(JobArtifact.job_id == job_id)
            .order_by(JobArtifact.created_at.desc())
            .all()
        )
        serialized_job = _serialize_job_run(jr, store.jobs.get(job_id))
        serialized_items = [_serialize_job_item(it) for it in items]
        serialized_artifacts = [
            {
                "id": art.id,
                "type": art.type,
                "filename": Path(art.file_path).name if art.file_path else "arquivo",
                "created_at": art.created_at.isoformat() if art.created_at else None,
            }
            for art in artifacts
        ]

    mem_job = store.jobs.get(job_id)
    logs_list = (
        [
            {
                "timestamp": l.timestamp,
                "level": l.level,
                "phase": mem_job.current_phase,
                "message": l.message,
            }
            for l in mem_job.logs
        ]
        if mem_job
        else []
    )

    return {
        "job": serialized_job,
        "items": serialized_items,
        "logs": logs_list,
        "artifacts": serialized_artifacts,
    }


@app.get("/api/jobs/{job_id}/artifacts")
def get_job_artifacts_v2(job_id: str) -> Dict[str, Any]:
    with SessionLocal() as db:
        jr = db.get(JobRun, job_id)
        if not jr:
            raise HTTPException(status_code=404, detail="Lote não encontrado.")
        artifacts = (
            db.query(JobArtifact)
            .filter(JobArtifact.job_id == job_id)
            .order_by(JobArtifact.created_at.desc())
            .all()
        )
        return {
            "artifacts": [
                {
                    "id": art.id,
                    "type": art.type,
                    "filename": Path(art.file_path).name if art.file_path else "arquivo",
                    "created_at": art.created_at.isoformat() if art.created_at else None,
                }
                for art in artifacts
            ]
        }


@app.get("/api/jobs/{job_id}/download/{artifact_id}")
def download_job_artifact_v2(job_id: str, artifact_id: str) -> FileResponse:
    with SessionLocal() as db:
        art = db.get(JobArtifact, artifact_id)
        if not art or art.job_id != job_id:
            raise HTTPException(status_code=404, detail="Artefato não encontrado para este lote.")
        disk_path = _resolve_artifact_disk_path(art.file_path, job_id)
        if not disk_path:
            raise HTTPException(status_code=404, detail="Arquivo não encontrado no disco.")
        return FileResponse(
            path=str(disk_path),
            filename=disk_path.name,
            media_type="application/octet-stream",
        )


@app.websocket("/ws/jobs/{job_id}")
async def job_websocket(websocket: WebSocket, job_id: str) -> None:
    await ws_manager.connect(job_id, websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        ws_manager.disconnect(job_id, websocket)
    except Exception:
        ws_manager.disconnect(job_id, websocket)


# O fallback final: monta toda a pasta dist na raiz para servir assets do frontend (JS, CSS, Imagens, etc.)
# Sem isso, frameworks como Vite/React não conseguem carregar seus arquivos auxiliares e causam tela branca.
if DIST_DIR.exists():
    app.mount("/", StaticFiles(directory=str(DIST_DIR)), name="dist")
