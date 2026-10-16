Produce the end-of-phase report for the phase currently marked "in progress"
in PROGRESS.md, in exactly this format, then stop:

1. Built (max 8 bullets)
2. Evidence: CI run name or URL and the final summary table from
   scripts/ci_stack_check.py, or the exact command and output. State clearly
   what ran in your sandbox versus what ran only in CI. If you could not
   verify something, say "not verified" rather than implying it passed.
3. Files changed (git diff --stat against the previous phase commit)
4. Decisions and deviations, with reasons (also logged in DECISIONS.md)
5. Risks and known issues
6. Plan for the next phase, and anything needed from the owner

Check first: PROGRESS.md and DECISIONS.md are updated, the working tree is
clean, and every earlier phase gate is still part of CI.
