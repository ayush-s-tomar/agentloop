# Changelog

## v1.2.0

- Figure-grounding check, sentence-level support check, highlighting of unsupported figures
- Numbered per-sentence citations linking to a per-question research trail
- 10-topic eval, baseline comparison with an LLM judge, repeats, disk search cache, fetch_page A/B tooling
- Silent planner/reflect failures fixed; eval runs with failed searches are marked invalid
- Near-duplicate question skipping, search cache, configurable Tavily depth
- fetch_page second tool, domain-tier source ranking, Groq model fallback
- Per-browser history, optional Postgres backend, thumbs feedback, Quick mode, /api/stats telemetry
- Light/dark theme, mobile layout, print and copy buttons
- Optional PrivateVault action gate for fetch_page, resumable runs, prompt-level citation requirement
- Keyword relevance filter for search hits, preserving the highest-scoring hit when no page matches

Not yet measured: Quick mode, fetch_page, Postgres persistence.
Finding: on 5 topics x 2 runs the loop ties a one-search baseline on judged quality.