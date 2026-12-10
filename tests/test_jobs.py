import pathlib
import re
import threading
import time

import pytest

from agent import jobs

HTML = (pathlib.Path(__file__).resolve().parent.parent / "static" / "index.html").read_text(encoding="utf-8")
A, B = "aaaaaaaa-1111", "bbbbbbbb-2222"


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    jobs._jobs.clear()
    monkeypatch.setattr(jobs, "MAX_PENDING", 5)
    yield
    jobs._jobs.clear()


def drain(job, timeout=5.0):
    events, idx, deadline = [], 0, time.time() + timeout
    while time.time() < deadline:
        new, done = job.wait_from(idx, 0.5)
        events += new
        idx += len(new)
        if done:
            break
    return events


def names(text):
    return re.findall(r"event: (\w+)", text)


def test_wait_from_returns_new_events_and_done_flag():
    job = jobs.create(A)
    job.push("node", {"a": 1})
    events, done = job.wait_from(0, 0.1)
    assert events == [("node", {"a": 1})] and done is False
    job.finish()
    assert job.wait_from(1, 0.1) == ([], True)


def test_wait_from_wakes_on_push():
    job = jobs.create(A)
    threading.Timer(0.1, lambda: job.push("node", {})).start()
    events, _ = job.wait_from(0, 3.0)
    assert len(events) == 1


def test_get_is_scoped_to_owner():
    job = jobs.create(A)
    assert jobs.get(job.id, A) is job
    assert jobs.get(job.id, B) is None
    assert jobs.get("missing", A) is None


def test_pending_cap(monkeypatch):
    monkeypatch.setattr(jobs, "MAX_PENDING", 2)
    assert jobs.create(A) and jobs.create(A)
    assert jobs.create(A) is None


def test_old_finished_jobs_are_purged():
    old = jobs.create(A)
    old.finish()
    old.finished = time.time() - jobs.KEEP_SECONDS - 10
    jobs.create(A)
    assert old.id not in jobs._jobs


def test_start_runs_producer_and_marks_done():
    job = jobs.create(A)
    jobs.start(job, lambda: iter([("node", {"n": 1}), ("done", {})]))
    assert [e for e, _ in drain(job)] == ["node", "done"] and job.done


def test_start_reports_producer_crash_as_error_event():
    def boom():
        yield "node", {}
        raise RuntimeError("x")

    job = jobs.create(A)
    jobs.start(job, boom)
    assert [e for e, _ in drain(job)] == ["node", "error"] and job.done


def fake_run(topic, owner="", mode="deep"):
    yield "planner", {"plan": ["q1"]}
    yield "synthesize", {"final_report": "R", "all_sources": [], "grounding": {}, "trail": [], "claims": {}}


def test_run_streams_and_can_be_replayed(monkeypatch):
    from fastapi.testclient import TestClient
    import main

    monkeypatch.setattr(main, "agent_run", fake_run)
    main._recent_runs.clear()
    c = TestClient(main.app)
    h = {"X-Client-Id": A}
    r = c.post("/api/run", json={"topic": "a topic"}, headers=h)
    assert names(r.text) == ["job", "node", "node", "done"]
    job_id = re.search(r'"id": "(\w+)"', r.text).group(1)
    assert names(c.get("/api/runs/%s/stream?after=0" % job_id, headers=h).text) == ["job", "node", "node", "done"]
    assert names(c.get("/api/runs/%s/stream?after=2" % job_id, headers=h).text) == ["node", "done"]
    assert names(c.get("/api/runs/%s/stream" % job_id, headers={"X-Client-Id": B}).text) == ["error"]
    assert names(c.get("/api/runs/nope/stream", headers=h).text) == ["error"]


def test_busy_server_returns_error_without_using_rate_limit(monkeypatch):
    from fastapi.testclient import TestClient
    import main

    monkeypatch.setattr(jobs, "MAX_PENDING", 0)
    main._recent_runs.clear()
    r = TestClient(main.app).post("/api/run", json={"topic": "a topic"}, headers={"X-Client-Id": A})
    assert names(r.text) == ["error"] and "busy" in r.text
    assert not main._recent_runs


def test_ui_is_wired_for_resume():
    assert "function runStream" in HTML and "/api/runs/" in HTML and "al-job" in HTML