"""DataPilot REST API: upload a file, ask questions, see recent history.

Run:  uvicorn api.main:app --reload   then open http://127.0.0.1:8000/docs
"""
from __future__ import annotations

import re
import threading
import uuid
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field

from agent.graph import ask
from core.config import DEFAULT_DB_PATH, UPLOAD_DIR
from core.db import list_tables
from core.upload import load_file

MAX_UPLOAD_BYTES = 50 * 1024 * 1024
DB_ID_RE = re.compile(r"^[a-f0-9]{32}$")

app = FastAPI(title="DataPilot", description="Ask questions about your data in plain English.", version="1.0")

_history: deque = deque(maxlen=50)
_history_lock = threading.Lock()


class AskRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=1000, examples=["What was total revenue in March 2025?"])
    db_id: Optional[str] = Field(None, description="From /upload. Leave empty for the sample dataset.")


def resolve_db(db_id: Optional[str]) -> str:
    """Map a db_id to a database file; None or 'sample' means the sample dataset."""
    if not db_id or db_id == "sample":
        path = Path(DEFAULT_DB_PATH)
        if not path.exists():
            raise HTTPException(503, "Sample database missing. Run: python data/generate_data.py")
        return str(path)
    if not DB_ID_RE.match(db_id):
        raise HTTPException(400, "Invalid db_id.")
    path = UPLOAD_DIR / f"{db_id}.db"
    if not path.exists():
        raise HTTPException(404, "Unknown db_id. Upload a file first.")
    return str(path)


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "sample_db": Path(DEFAULT_DB_PATH).exists()}


@app.post("/upload")
async def upload(file: UploadFile = File(...), db_id: Optional[str] = Form(None)) -> dict:
    """Upload a CSV/Excel file. Pass an existing db_id to add another table to the same database."""
    data = await file.read()
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, "File too large (max 50 MB).")
    if db_id:
        if not DB_ID_RE.match(db_id):
            raise HTTPException(400, "Invalid db_id.")
    else:
        db_id = uuid.uuid4().hex
    path = UPLOAD_DIR / f"{db_id}.db"
    try:
        load_file(data, file.filename or "upload.csv", path)
    except ValueError as e:
        raise HTTPException(400, str(e))
    except Exception as e:
        raise HTTPException(400, f"Could not read the file: {type(e).__name__}")
    return {"db_id": db_id, "tables": list_tables(path)}


@app.post("/ask")
def ask_endpoint(req: AskRequest) -> dict:
    """Answer a question. The chart comes back as Plotly JSON in chart_spec.figure."""
    db_path = resolve_db(req.db_id)
    result = ask(req.question, db_path)
    with _history_lock:
        _history.appendleft({
            "time": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "question": req.question,
            "db_id": req.db_id or "sample",
            "status": result.get("status"),
            "latency_s": result.get("latency_s"),
        })
    return result


@app.get("/history")
def history() -> list[dict]:
    """The last 50 questions, newest first."""
    with _history_lock:
        return list(_history)
