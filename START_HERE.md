# START_HERE - how to run this with Claude Code

## One-time setup (about 5 minutes)
1. Create an empty GitHub repo (private is fine), for example `llmops-toolkit`.
2. Put this whole folder in it and push (`git init`, `git add .`, `git commit`, `git push`).
   The first Actions run should be green with both jobs skipped. That confirms CI is wired.
3. Open the repo in Claude Code (terminal, desktop or web) and paste the
   **first message** below. `CLAUDE.md` is loaded automatically.

## First message (paste this)
```
Read CLAUDE.md first, then everything it lists, in that order. Do not write
any code yet. Reply with:
(a) a 10-line summary of what you will build,
(b) every ambiguity or conflict you found between the docs (quote the lines),
(c) your plan for Phase 0 only: files, tests, risks.
Then wait. I start each phase by typing the single word "go".
I will not run anything locally: GitHub Actions is my acceptance gate, so
every check in docs/PHASES.md must run in CI and print evidence.
```

## Then, for each phase
1. You type: `go`
2. Claude Code builds that phase, pushes, and reports using the format in `CLAUDE.md`.
3. Open the repo's **Actions** tab. Green run = phase done. Red run = paste the failing step's log back to the agent (or to me) and say "fix this".
4. Only after green CI, type `go` for the next phase.

## Useful follow-ups
- Context got long or the agent seems confused: start a new session and say
  "Read CLAUDE.md and PROGRESS.md, then continue from the current phase."
- Agent skipped a gate or claims something was verified: reply
  "Show me the CI run for that check, or say it was not run."
- Agent proposes changing a frozen contract: it must wait for your explicit approval.
- Slash command: `/phase-report` makes the agent re-issue the end-of-phase report.
