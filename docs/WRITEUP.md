# AgentLoop: I measured my agent, and it only ties a one-search baseline

AgentLoop is a LangGraph research agent: it plans sub-questions, searches the web, reflects on gaps and writes a cited report. This is what measuring it showed, in the order it happened.

## 1. The eval found failures unit tests could not see
A 10-topic eval showed the reflect step failing silently in 4 of 10 runs and the planner falling back once, because small `max_tokens` limits cut the model's JSON off. Raising the limits to 800 gave 0 failures on rerun. A separate bug dropped a state key, so sources never reached the page.

## 2. Efficiency and grounding
After skipping near-duplicate sub-questions, caching searches and adding numbered citations, the latest 10-topic run completed 10 of 10 with a 48 s median and 98.0% of report figures found in the agent's own notes (earlier: 72 s median, 83.1%). The grounding jump most likely comes from the citation changes, not a better model, and Groq rate-limit waits add noise to timings.

## 3. The comparison that mattered: is the loop better than one search plus one call?
An LLM judge scored each report separately (1 to 5 on relevance, completeness, support). 5 topics, 2 runs each, 10 of 10 judged:

| | AgentLoop | Baseline |
|---|---|---|
| Relevance | 5.0 | 4.9 |
| Completeness | 4.0 | 4.0 |
| Support | 2.3 | 2.5 |
| Total (of 15) | 11.3 +/- 0.5 | 11.4 +/- 0.7 |

Per run: AgentLoop wins 1, ties 7, baseline wins 2. **The multi-step loop did not beat the baseline on judged quality**, and it is slower (about 44 s vs 14 s on cached search; use the uncached 48 s run for latency). Both score low on support, so the weak point is claim support, not the loop structure.

## What I would change next
- Check support at claim level against fetched pages, not only the agent's notes.
- Calibrate the judge with human labels.
- Measure Quick mode and `fetch_page` properly; both are built but unmeasured.

## Limits
- The judge shares a model family with the writer; no human labels were used.
- The figure check compares against the agent's own notes, not the web pages.
- 5 topics, 2 runs each is a small sample.
- Cached search was used so repeats compare identical evidence, so cached timings are not valid.
- No outside users have tested it.