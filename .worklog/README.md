# Work log

Record the decisions that shaped your solution, and why you made them. Pick real choices you had to weigh, not every small step. Judges and reviewers read this alongside your code, demo and agent files.

Keep it short: a few lines per field is enough. Don't put your name or other personal details in this file.

## Linking decisions to your git history

Every decision must be traceable in your commits. Follow these three rules:

1. **Give each decision an ID**: `D1`, `D2`, `D3`, and so on, in the order you make them.
2. **Log it when you make it.** Add the entry to this file in the same commit as the first code that carries the decision out, or in an earlier commit. Don't write the log at the end.
3. **Tag every commit that carries the decision out** with a trailer on the last line of the commit message:

   ```
   Add retry wrapper for outbound HTTP calls

   Decision: D4
   ```

   A commit that carries out more than one decision gets one trailer line per decision.

Don't squash, rebase or force-push your history, because that removes the link between this log and your code.

Check your links before you submit:

```
git log --grep="Decision: D4" --oneline
git log --oneline -- .worklog/README.md
```

The first command should list the commits for that decision. The second should show this file growing over the five days, not appearing in one commit at the end.

## About your build

| | |
|---|---|
| Stack you built in | Python + Flet |
| Interface (API, CLI, UI, other) | UI, Flet web, mobile-first |
| Coding agent(s) and model(s) | Delta, Grok 4.7 |
| LLM used in the agent feature | Grok, structured output, called from the client |
| Extensions built, if any | None yet |

## Decisions

Next id is D6. Copy a decision block, keep a few lines per field, and fill commit hashes as the tagged commits land.

### D1. Teach the five capabilities as an RPG, not a dashboard

- **When:** day 1
- **Area:** architecture
- **Context:** the demo has to show a skill profile, gaps, a learning path, progress, and an agent feature on screen.
- **Options considered:** a form-and-list app over the skill graph; a CLI; an RPG of zones and questlines.
- **Choice:** Bridgeborn, a mobile-first RPG. Zones are topics, questlines are concepts, text dialogs teach, and a miniboss checks the concept.
- **Why:** one loop can show all five capabilities. Trade-off: more UI than a list, so the first build stays at 2 zones and 3–4 questlines.
- **Agent's role:** the agent recorded this direction in AGENTS.MD and SCOPE.MD. The RPG shape and the MVP caps were set by the human.
- **Commits:** `2b4685f`
- **Looking back:** same choice at the start of the build.

### D2. Build a client-side Flet web app

- **When:** day 1
- **Area:** architecture
- **Context:** the stack had to be one assigned option, and the demo has to run locally without a backend.
- **Options considered:** an API plus a separate UI; a CLI; one Python Flet app with all logic on the client.
- **Choice:** Python + Flet, mobile-first web, no FastAPI, no server, no database.
- **Why:** one process is enough to demo the loop on a phone-sized screen. Trade-off: the Grok key stays in the local environment and is never committed, and there is no shared server state.
- **Agent's role:** the agent wrote the constraint into the agent guide. The human chose Flet and client-side only.
- **Commits:** `2b4685f`
- **Looking back:** same choice at the start of the build.

### D3. Keep the session in local storage

- **When:** day 1
- **Area:** data
- **Context:** progress has to survive a refresh or reopen, without accounts or a server.
- **Options considered:** memory only, reset on close; browser local storage; a file or SQLite database.
- **Choice:** browser local storage for the profile, the generated world, and progress. Clearing site data starts over.
- **Why:** the demo can reload and continue the same session. Trade-off: still one browser, no sync across devices, and storage limits mean the saved world must stay small.
- **Agent's role:** the agent first wrote session-only state from the early scope. The human overruled that and required local storage before this entry was logged.
- **Commits:** `2b4685f`
- **Looking back:** same choice. Session-only would have failed the stable-session requirement.

### D4. Call Grok with structured output

- **When:** day 1
- **Area:** agent setup
- **Context:** world generation is the agent feature, and the demo must still behave when an LLM call fails.
- **Options considered:** free-text parsing; Pydantic structured output with a retry; static content and no live model.
- **Choice:** Grok from the client, Pydantic models for every LLM response, one retry, then a visible error.
- **Why:** structured output keeps zones, quests, and mini-games in the shapes the UI expects. Trade-off: a live key and network are required to generate a world, and a hard failure stops generation instead of inventing a silent fallback.
- **Agent's role:** the agent recorded the structured-output and single-retry rule. The human chose Grok.
- **Commits:** `2b4685f`
- **Looking back:** same choice at the start of the build.

### D5. Ship one mini-game, keep the set expandable

- **When:** day 1
- **Area:** interface
- **Context:** each questline ends in a miniboss, but several game types would put the core loop at risk inside the hackathon.
- **Options considered:** several mini-games in the first slice; one concrete type behind an expandable model; a quiz inlined in the dialog with no game model.
- **Choice:** one working mini-game type first. The model must allow more types later. Add another type only after the core loop works, and only if hackathon time remains.
- **Why:** the demo needs one finished challenge, not a menu of broken ones. Trade-off: the first video shows a single game type even though the system is built for more.
- **Agent's role:** the agent first marked extra mini-games out of scope for the whole hackathon. The human corrected that: one type first, more only if the core loop is done and time remains.
- **Commits:** `2b4685f`
- **Looking back:** same choice. Extra games are a follow-up, not part of the first slice.

## Anything else

Not decided yet, so not logged as decisions: how gap analysis reads `skills.json`, what a path change does to progress, and which single mini-game type ships first. No extensions yet.
