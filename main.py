"""
AgentLoop -- FastAPI deployment (replaces the Streamlit frontend)

Reuses agent/graph.py, agent/llm.py, agent/tools.py, agent/state.py, and
memory/store.py UNCHANGED. This file only replaces streamlit_app.py.

Run locally:
    uvicorn main:app --reload

Deploy:
    Render only. Set GROQ_API_KEY, TAVILY_API_KEY, and optionally
    GROQ_FAST_MODEL, GROQ_REASON_MODEL, MAX_SUBQUESTIONS, SUPABASE_DB_*
    directly in the Render service's Environment tab -- agent/llm.py,
    agent/tools.py, and tracer/db.py all read these straight from
    os.environ.
"""

import asyncio
import asyncio
import asyncio
import json
import logging
import os
import re
import time
from collections import defaultdict, deque

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from agent.graph import run as agent_run
from memory import feedback
from memory import store
from agent import llm as _llm
from agent import jobs
from agent import jobs
from agent import jobs
from agent import telemetry

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-8s %(name)s -- %(message)s")
log = logging.getLogger(__name__)

MAX_TOPIC_CHARS = 200
RATE_LIMIT_RUNS = int(os.environ.get("RATE_LIMIT_RUNS", "5"))
RATE_WINDOW_S = 3600
_recent_runs = defaultdict(deque)


def _client_ip(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for")
    return fwd.split(",")[0].strip() if fwd else (request.client.host if request.client else "unknown")


def _rate_limited(ip: str) -> bool:
    now = time.time()
    q = _recent_runs[ip]
    while q and now - q[0] > RATE_WINDOW_S:
        q.popleft()
    if len(q) >= RATE_LIMIT_RUNS:
        return True
    q.append(now)
    return False


_CLIENT_ID_RE = re.compile(r"^[A-Za-z0-9-]{8,64}$")


def _owner(request: Request) -> str:
    """Per-browser id from the X-Client-Id header; empty string when missing or malformed."""
    cid = request.headers.get("x-client-id", "")
    return cid if _CLIENT_ID_RE.match(cid) else ""


store.init_db()

app = FastAPI(title="AgentLoop")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


class RunRequest(BaseModel):
    topic: str
    mode: str = "deep"


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


_SSE_HEADERS = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}


def _produce(topic, owner, mode):
    """Yield (event, data) for one run; executed in a worker thread."""
    try:
        run_t0 = time.time()
        fb0 = _llm.fallback_count()
        acc = telemetry.new_acc()
        for node_name, snapshot in agent_run(topic, owner, mode):
            telemetry.observe(acc, node_name, snapshot)
            payload = {"node": node_name}
            if node_name == "planner":
                payload["plan"] = snapshot.get("plan", [])
            elif node_name == "research":
                trace = snapshot.get("trace", [])
                if trace:
                    payload["message"] = trace[-1]["message"]
            elif node_name == "reflect":
                payload["decision"] = snapshot.get("decision", "")
            elif node_name == "synthesize":
                payload["report"] = snapshot.get("final_report", "")
                payload["sources"] = snapshot.get("all_sources", [])
                payload["grounding"] = snapshot.get("grounding", {})
                payload["notes"] = snapshot.get("trail", [])
                payload["claims"] = snapshot.get("claims", {})
            yield "node", payload
        telemetry.record_run(acc, time.time() - run_t0, _llm.fallback_count() - fb0)
        yield "done", {}
    except Exception as exc:
        log.error("Agent run failed: %s", exc, exc_info=True)
        telemetry.record_error()
        yield "error", {"message": "An error occurred during research. Please try again in a moment."}


def _error_stream(message):
    async def gen():
        yield _sse("error", {"message": message})

    return StreamingResponse(gen(), media_type="text/event-stream", headers=_SSE_HEADERS)


async def _follow(job, index=0):
    """Stream a job's events from `index`, then keep following until it finishes."""
    loop = asyncio.get_running_loop()
    while True:
        events, done = await loop.run_in_executor(None, job.wait_from, index, 10.0)
        for event, data in events:
            yield _sse(event, data)
        index += len(events)
        if done and not events:
            return
        if not events:
            yield _sse("ping", {})


_SSE_HEADERS = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}


def _produce(topic, owner, mode):
    """Yield (event, data) for one run; executed in a worker thread."""
    try:
        run_t0 = time.time()
        fb0 = _llm.fallback_count()
        acc = telemetry.new_acc()
        for node_name, snapshot in agent_run(topic, owner, mode):
            telemetry.observe(acc, node_name, snapshot)
            payload = {"node": node_name}
            if node_name == "planner":
                payload["plan"] = snapshot.get("plan", [])
            elif node_name == "research":
                trace = snapshot.get("trace", [])
                if trace:
                    payload["message"] = trace[-1]["message"]
            elif node_name == "reflect":
                payload["decision"] = snapshot.get("decision", "")
            elif node_name == "synthesize":
                payload["report"] = snapshot.get("final_report", "")
                payload["sources"] = snapshot.get("all_sources", [])
                payload["grounding"] = snapshot.get("grounding", {})
                payload["notes"] = snapshot.get("trail", [])
                payload["claims"] = snapshot.get("claims", {})
            yield "node", payload
        telemetry.record_run(acc, time.time() - run_t0, _llm.fallback_count() - fb0)
        yield "done", {}
    except Exception as exc:
        log.error("Agent run failed: %s", exc, exc_info=True)
        telemetry.record_error()
        yield "error", {"message": "An error occurred during research. Please try again in a moment."}


def _error_stream(message):
    async def gen():
        yield _sse("error", {"message": message})

    return StreamingResponse(gen(), media_type="text/event-stream", headers=_SSE_HEADERS)


async def _follow(job, index=0):
    """Stream a job's events from `index`, then keep following until it finishes."""
    loop = asyncio.get_running_loop()
    while True:
        events, done = await loop.run_in_executor(None, job.wait_from, index, 10.0)
        for event, data in events:
            yield _sse(event, data)
        index += len(events)
        if done and not events:
            return
        if not events:
            yield _sse("ping", {})


_SSE_HEADERS = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}


def _produce(topic, owner, mode):
    """Yield (event, data) for one run; executed in a worker thread."""
    try:
        run_t0 = time.time()
        fb0 = _llm.fallback_count()
        acc = telemetry.new_acc()
        for node_name, snapshot in agent_run(topic, owner, mode):
            telemetry.observe(acc, node_name, snapshot)
            payload = {"node": node_name}
            if node_name == "planner":
                payload["plan"] = snapshot.get("plan", [])
            elif node_name == "research":
                trace = snapshot.get("trace", [])
                if trace:
                    payload["message"] = trace[-1]["message"]
            elif node_name == "reflect":
                payload["decision"] = snapshot.get("decision", "")
            elif node_name == "synthesize":
                payload["report"] = snapshot.get("final_report", "")
                payload["sources"] = snapshot.get("all_sources", [])
                payload["grounding"] = snapshot.get("grounding", {})
                payload["notes"] = snapshot.get("trail", [])
                payload["claims"] = snapshot.get("claims", {})
            yield "node", payload
        telemetry.record_run(acc, time.time() - run_t0, _llm.fallback_count() - fb0)
        yield "done", {}
    except Exception as exc:
        log.error("Agent run failed: %s", exc, exc_info=True)
        telemetry.record_error()
        yield "error", {"message": "An error occurred during research. Please try again in a moment."}


def _error_stream(message):
    async def gen():
        yield _sse("error", {"message": message})

    return StreamingResponse(gen(), media_type="text/event-stream", headers=_SSE_HEADERS)


async def _follow(job, index=0):
    """Stream a job's events from `index`, then keep following until it finishes."""
    loop = asyncio.get_running_loop()
    while True:
        events, done = await loop.run_in_executor(None, job.wait_from, index, 10.0)
        for event, data in events:
            yield _sse(event, data)
        index += len(events)
        if done and not events:
            return
        if not events:
            yield _sse("ping", {})


@app.post("/api/run")
async def run_research(req: RunRequest, request: Request):
    topic = (req.topic or "").strip()
    owner = _owner(request)
    mode = "quick" if req.mode == "quick" else "deep"
    if not topic:
        return _error_stream("Topic cannot be empty.")
    if len(topic) > MAX_TOPIC_CHARS:
        return _error_stream(f"Topic is too long (max {MAX_TOPIC_CHARS} characters).")
    job = jobs.create(owner)
    if job is None:
        return _error_stream("The server is busy with other runs. Please try again in a minute.")
    if _rate_limited(_client_ip(request)):
        jobs.discard(job)
        return _error_stream("Rate limit reached for this demo. Please try again later.")
    job.push("job", {"id": job.id, "topic": topic})
    jobs.start(job, lambda: _produce(topic, owner, mode))
    return StreamingResponse(_follow(job, 0), media_type="text/event-stream", headers=_SSE_HEADERS)


@app.get("/api/runs/{job_id}/stream")
async def resume_run(job_id: str, request: Request, after: int = 0):
    job = jobs.get(job_id, _owner(request))
    if job is None:
        return _error_stream("This run is no longer available (the server may have restarted).")
    return StreamingResponse(_follow(job, max(0, after)), media_type="text/event-stream", headers=_SSE_HEADERS)

@app.get("/api/sessions")
async def list_sessions(request: Request):
    try:
        owner = _owner(request)
        if not owner:
            return []
        return store.list_sessions(limit=20, owner=owner)
    except Exception as e:
        log.error("Could not load history: %s", e)
        return []


@app.get("/api/sessions/{session_id}")
async def get_session(session_id: str, request: Request):
    owner = _owner(request)
    full = store.get_session(session_id, owner=owner) if owner else None
    if not full:
        return {"error": "not found"}
    return full


@app.delete("/api/sessions")
async def clear_sessions(request: Request):
    owner = _owner(request)
    if owner:
        store.delete_all_sessions(owner=owner)
    return {"ok": True}


class FeedbackRequest(BaseModel):
    session_id: str
    rating: int


@app.post("/api/feedback")
async def post_feedback(req: FeedbackRequest, request: Request):
    owner = _owner(request)
    if not owner or req.rating not in (1, -1):
        return JSONResponse({"error": "invalid request"}, status_code=400)
    if not store.get_session(req.session_id, owner=owner):
        return JSONResponse({"error": "not found"}, status_code=404)
    feedback.save(req.session_id, owner, req.rating)
    return {"ok": True}


@app.get("/api/feedback_summary")
async def feedback_summary():
    """Counts only: no sessions, topics or owners."""
    return feedback.summary()


@app.get("/api/feedback/{session_id}")
async def get_feedback(session_id: str, request: Request):
    owner = _owner(request)
    return {"rating": feedback.get(session_id, owner) if owner else 0}


@app.get("/api/stats")
async def stats():
    """Aggregate run telemetry (numbers only)."""
    return telemetry.summary()


app.mount("/", StaticFiles(directory="static", html=True), name="static")