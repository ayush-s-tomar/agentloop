# User testing plan

Goal: find out whether AgentLoop saves a real person time on a real question, and where it fails.

## Who to ask (aim for 5 to 10)

Founders, product managers, analysts or students who regularly need a quick, sourced overview of a regulation or market. Friends are fine for the first two sessions; after that, ask people who do not know you.

## Outreach message

> Hi <name>, I built a small research tool that writes a sourced brief on a regulation or market topic (for example, what the EU AI Act means for a small company). Could you try it on one real question you actually have, and tell me what you would trust or not trust in the result? It takes about 10 minutes. Link: https://agentloop.onrender.com (the first load can take up to a minute while the free server wakes up).

## Session script (10 minutes)

1. Ask: "What is a question you really need an answer to this week?" Let them type it.
2. Watch silently while it runs. Note where they hesitate.
3. Ask: "Which statement would you check first, and why?"
4. Ask them to open one source link. Does it support the sentence?
5. Ask: "Would you use this again? What would you need to change?"

## Log (fill in by hand)

| Date | Role | Topic they asked | Useful? (1-5) | Found a wrong or unsupported claim? | Main complaint |
|---|---|---|---|---|---|
| | | | | | |

## What to do with the results

- Any wrong or unsupported claim: add the topic to `evals/run_eval.py` and rerun the comparison.
- Repeated complaint (speed, length, missing sources): fix that before adding features.
- After 5 sessions, write the three most common findings into the README under "What users said". Only include things people actually said, and do not include names without permission.