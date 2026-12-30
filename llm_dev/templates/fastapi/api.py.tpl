import hmac
import json
import logging
import os
import time
import uuid

from fastapi import FastAPI, Header, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from starlette.exceptions import HTTPException

from .service import RateLimiter, answer

app = FastAPI(title="@PROJECT@", docs_url=None, redoc_url=None)
limiter = RateLimiter()
audit = logging.getLogger("llm.audit")
audit.setLevel(logging.INFO)
audit.propagate = False
if not audit.handlers:
    audit.addHandler(logging.StreamHandler())


class Query(BaseModel):
    question: str = Field(min_length=1, max_length=1000)


def response(data=None, error=None, status=200):
    return JSONResponse({"success": error is None, "data": data, "error": error}, status_code=status)


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError):
    return response(error="invalid_request", status=422)


@app.exception_handler(HTTPException)
async def http_error(request: Request, exc: HTTPException):
    return response(error="http_error", status=exc.status_code)


@app.middleware("http")
async def trace(request: Request, call_next):
    trace_id = uuid.uuid4().hex
    started = time.monotonic()
    try:
        result = await call_next(request)
    except Exception:
        result = response(error="internal_error", status=500)
    result.headers["X-Trace-Id"] = trace_id
    audit.info(json.dumps({
        "trace_id": trace_id, "status": result.status_code,
        "mode": getattr(request.state, "mode", None),
        "tokens": getattr(request.state, "tokens", None),
        "latency_ms": round((time.monotonic() - started) * 1000, 2),
    }))
    return result


@app.get("/health")
async def health():
    return response({"status": "ok"})


@app.post("/ask")
async def ask(request: Request, query: Query, x_api_key: str = Header(default="")):
    key = os.getenv("APP_API_KEY", "")
    if key and not hmac.compare_digest(key.encode(), x_api_key.encode()):
        return response(error="unauthorized", status=401)
    if not query.question.strip():
        return response(error="invalid_request", status=422)
    if not limiter.allow():
        return response(error="rate_limited", status=429)
    data = await answer(query.question, os.getenv("OLLAMA_MODEL", ""))
    request.state.mode = data["mode"]
    request.state.tokens = data.get("tokens")
    return response(data)
