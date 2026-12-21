"""
The agent's control flow, built as a LangGraph StateGraph.

    START
      |
    recall          -> check long-term memory for a similar past run
      |
    planner         -> LLM breaks the topic into sub-questions
      |
    research  <----+  -> for each sub-question: decides whether to search
      |            |     the web, calls Tavily if needed, writes a short answer
      | (loop while plan has items)
      v
    reflect   ------+  -> LLM checks notes for gaps; either adds more
      |                  sub-questions (loops back to research) or moves on
      v
    synthesize      -> LLM writes the final structured report
      |
    persist         -> save the run to SQLite (long-term memory)
      |
     END
"""

import gc
import json
import logging
import os
import uuid
from typing import Dict, List

from langgraph.graph import StateGraph, START, END

from agent.state import AgentState
from agent import llm, tools
from memory import store
from tracer.trace import traced, set_run_context
from agent.grounding import check_report, check_claims
from agent.sources import adjusted_score, relevance_filter

log = logging.getLogger(__name__)

# Cap on sub-questions per run - bounds worst-case memory regardless of topic
# complexity. Overridable via env var, same as MAX_SUBQUESTIONS in planner.
MAX_REFLECT_ADDITIONS = int(os.environ.get("MAX_REFLECT_ADDITIONS", "3"))


def _trace(state: AgentState, node: str, message: str) -> List[dict]:
    t = list(state.get("trace", []))
    t.append({"node": node, "message": message})
    return t


# ---------------------------------------------------------------------------
# Nodes
# ---------------------------------------------------------------------------

def recall_node(state: AgentState) -> dict:
    topic = state["topic"]
    past = store.find_similar_session(topic, owner=state.get("owner", ""))
    if past:
        context = (
            f"On {past['created_at']:.0f}, a similar topic (\"{past['topic']}\") "
            f"was researched. Prior summary:\n{past['report'][:1200]}"
        )
        msg = f"Found related prior research: \"{past['topic']}\" - using it as background context."
    else:
        context = None
        msg = "No related prior research found in long-term memory. Starting fresh."

    return {
        "recalled_context": context,
        "trace": _trace(state, "recall", msg),
    }


@traced(step_name="planner", model="llama-3.1-8b-instant")
def planner_node(state: AgentState) -> dict:
    llm.reset_usage()
    max_q = int(os.environ.get("MAX_SUBQUESTIONS", "4"))
    if state.get("mode") == "quick":
        max_q = min(max_q, 2)
    topic = state["topic"]

    prior_notes: List[str] = []
    if state.get("recalled_context"):
        prior_notes.append(state["recalled_context"])

    questions: List[str] = []
    try:
        questions = llm.plan(topic, prior_notes)
        questions = [q.strip() for q in questions if q.strip()][:max_q]
        if not questions:
            raise ValueError("LLM returned empty question list")
    except Exception as e:
        log.error("Planner LLM failed (%s) - using fallback questions", e)
        questions = [
            f"What is {topic} and why does it matter?",
            f"What are the key challenges and opportunities in {topic}?",
            f"What are the latest developments and future trends in {topic}?",
        ]

    msg = "Planned " + str(len(questions)) + " sub-questions: " + "; ".join(questions)
    return {
        "plan": questions,
        "notes": [],
        "completed_questions": [],
        "reflect_iterations": 0,
        "trace": _trace(state, "planner", msg),
        **llm.get_usage(),
    }


import re as _re

_WORD = _re.compile(r"[a-z0-9]+")


def _too_similar(question, done, threshold=0.6):
    """True if `question` overlaps heavily (Jaccard on words) with an already-researched one."""
    a = set(_WORD.findall(question.lower()))
    if not a:
        return False
    for d in done:
        b = set(_WORD.findall(d.lower()))
        if b and len(a & b) / len(a | b) >= threshold:
            return True
    return False


def _relevant(results, min_score=0.5, keep=3, floor=2):
    """Keep the top-scoring search hits and drop weak matches.

    If results carry no score, just cap them. If everything scores low,
    keep the best `floor` so a question never ends up with no sources.
    """
    hits = [r for r in results if r.get("url")]
    if not any("score" in r for r in hits):
        return hits[:keep]
    hits.sort(key=lambda r: adjusted_score(r) or 0, reverse=True)
    strong = [r for r in hits if (adjusted_score(r) or 0) >= min_score]
    return (strong if len(strong) >= floor else hits[:floor])[:keep]


@traced(step_name="research", model="llama-3.1-8b-instant")
def research_node(state: AgentState) -> dict:
    llm.reset_usage()
    plan = list(state.get("plan", []))
    if not plan:
        return {}

    done = list(state.get("completed_questions", []))
    question = plan.pop(0)
    while plan and _too_similar(question, done):
        log.info("Skipping near-duplicate question: %s", question)
        question = plan.pop(0)
    if _too_similar(question, done):
        return {
            "plan": plan,
            "trace": _trace(state, "research", "Researching (skipped duplicate): " + question),
            **llm.get_usage(),
        }
    completed = done + [question]

    sources: List[str] = []

    try:
        if llm.should_search(question):
            hits = relevance_filter(
                tools.web_search(question),
                question,
                state.get("topic", ""),
            )
            results = _relevant(hits)
            sources = [r["url"] for r in results if r.get("url")]
            if results and os.environ.get("FETCH_PAGES", "1") != "0" and len(results[0].get("content", "")) < 400:
                page = tools.fetch_page(results[0]["url"])
                if page:
                    results[0] = dict(results[0], content=page)
            search_results_text = "\n\n".join(
                f"Title: {r.get('title', '')}\n{r.get('content', r.get('snippet', ''))}"
                for r in results
            )
            answer = llm.answer_from_context(question, search_results_text)
            trace_msg = f"Researching (web): {question}"
        else:
            answer = llm.answer_from_knowledge(question)
            trace_msg = f"Researching (knowledge): {question}"
    except Exception as e:
        log.error("Research node failed for question %r: %s", question, e)
        answer = "Could not retrieve an answer for this question."
        trace_msg = f"Researching (failed): {question}"

    note = {"question": question, "answer": answer.strip(), "sources": sources}
    notes = list(state.get("notes", [])) + [note]

    return {
        "plan": plan,
        "notes": notes,
        "completed_questions": completed,
        "trace": _trace(state, "research", trace_msg),
        **llm.get_usage(),
    }


def route_after_research(state: AgentState) -> str:
    return "research" if state.get("plan") else "reflect"


@traced(step_name="reflect", model="llama-3.1-8b-instant")
def reflect_node(state: AgentState) -> dict:
    llm.reset_usage()
    iterations = state.get("reflect_iterations", 0)
    max_iterations = state.get("max_reflect_iterations", 2)

    if iterations >= max_iterations:
        return {
            "decision": "done",
            "trace": _trace(state, "reflect", "Reached reflection cap - moving to synthesis."),
            **llm.get_usage(),
        }

    notes = state.get("notes", [])
    notes_list = [f"Q: {n['question']} A: {n['answer']}" for n in notes]

    try:
        needs_more, additional = llm.reflect(state["topic"], notes_list)
        # llm.reflect() returns (bool, list[str])
        additional = [q.strip() for q in additional if q.strip()][:MAX_REFLECT_ADDITIONS]
    except Exception as e:
        log.error("Reflect node failed: %s", e)
        needs_more, additional = False, []

    if not needs_more or not additional:
        return {
            "decision": "done",
            "trace": _trace(state, "reflect", "Notes judged sufficient - moving to synthesis."),
            **llm.get_usage(),
        }

    msg = "Found gaps - adding follow-up questions: " + "; ".join(additional)
    return {
        "decision": "more_research",
        "plan": additional,
        "reflect_iterations": iterations + 1,
        "trace": _trace(state, "reflect", msg),
        **llm.get_usage(),
    }


def route_after_reflect(state: AgentState) -> str:
    return "research" if state.get("decision") == "more_research" else "synthesize"


@traced(step_name="synthesize", model="llama-3.1-8b-instant")
def synthesize_node(state: AgentState) -> dict:
    llm.reset_usage()
    notes = state.get("notes", [])
    notes_list = [
        f"[{i}] Q: {n['question']}\nA: {n['answer']}\nSources: {', '.join(n['sources']) or 'none'}"
        for i, n in enumerate(notes, 1)
    ]

    if state.get("recalled_context"):
        notes_list.append(f"Background context:\n{state['recalled_context']}")

    try:
        report = llm.synthesise(state["topic"], notes_list)
    except Exception as e:
        log.error("Synthesize node failed: %s", e)
        report = f"# {state['topic']}\n\n" + "\n\n".join(
            f"**{n['question']}**\n{n['answer']}" for n in notes
        )

    all_sources = []
    seen = set()
    for n in notes:
        for url in n.get("sources", []):
            if url not in seen:
                seen.add(url)
                all_sources.append(url)

    return {
        "final_report": report,
        "all_sources": all_sources,
        "grounding": check_report(report, notes, state.get("topic", ""), state.get("recalled_context")),
        "claims": check_claims(report, notes, state.get("topic", ""), state.get("recalled_context")),
        "trail": [{"question": n.get("question", ""), "sources": n.get("sources", [])} for n in notes],
        "trace": _trace(state, "synthesize", "Final report written."),
        **llm.get_usage(),
    }


def persist_node(state: AgentState) -> dict:
    try:
        store.save_session(
            session_id=state["session_id"],
            topic=state["topic"],
            plan=state.get("completed_questions", []),
            notes=state.get("notes", []),
            report=state.get("final_report", ""),
            owner=state.get("owner", ""),
        )
    except Exception as e:
        log.error("Persist node failed: %s", e)
    return {"trace": _trace(state, "persist", "Saved this run to long-term memory.")}


# ---------------------------------------------------------------------------
# Graph assembly
# ---------------------------------------------------------------------------

def build_graph():
    g = StateGraph(AgentState)

    g.add_node("recall",     recall_node)
    g.add_node("planner",    planner_node)
    g.add_node("research",   research_node)
    g.add_node("reflect",    reflect_node)
    g.add_node("synthesize", synthesize_node)
    g.add_node("persist",    persist_node)

    g.add_edge(START, "recall")
    g.add_edge("recall", "planner")
    g.add_edge("planner", "research")
    g.add_conditional_edges("research", route_after_research, {"research": "research", "reflect": "reflect"})
    g.add_conditional_edges("reflect",  route_after_reflect,  {"research": "research", "synthesize": "synthesize"})
    g.add_edge("synthesize", "persist")
    g.add_edge("persist", END)

    return g.compile()


graph = build_graph()


def run(topic: str, owner: str = "", mode: str = "deep"):
    """Generator that yields (node_name, snapshot) as each node finishes."""
    set_run_context(agent_name="AgentLoop")

    init: AgentState = {
        "owner":                  owner,
        "session_id":             str(uuid.uuid4()),
        "topic":                  topic,
        "recalled_context":       None,
        "plan":                   [],
        "completed_questions":    [],
        "notes":                  [],
        "reflect_iterations":     0,
        "max_reflect_iterations": 0 if mode == "quick" else 2,
        "mode":                   mode,
        "decision":               "",
        "final_report":           "",
        "trace":                  [],
    }
    try:
        for event in graph.stream(init):
            for node_name, snapshot in event.items():
                yield node_name, snapshot
    finally:
        # Release this run's notes/sources/report before the worker picks up
        # the next request - matters on Render's free 512MB instances.
        gc.collect()
