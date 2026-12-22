---
name: santa-review
description: "Adversarial review of a finished change in a separate agent: tries to break it, names the input that makes it fail and marks what it confirmed. Use when the user asks for a review, says santa, \"tear it apart\" or \"find real bugs\", or before a costly change ships. Changes no code."
argument-hint: "[files, commits or description]"
context: fork
agent: santa-reviewer
---

# Santa review

Target: $ARGUMENTS. Without one, the uncommitted work in this repository: `git diff HEAD` and the new files. Read the files themselves; a
diff hides the lines around it.

Look at the change with three questions.

1. **What makes it fail?** Look for an input, a state or a moment:
   - edges: empty, one, first, last, exactly at the limit, zero, negative, midnight, a second click
   - lost data: a write that is skipped, overwritten by an older value or never saved; a retry that applies twice
   - two at once: check then act, unguarded shared state, steps that must succeed together and do not
   - errors: swallowed, half done, not rolled back, shown to the user as success
   - types and contract: null, coercion, a wrong comparison, inclusive or exclusive, time zone, a client that expects another shape
   - access: another company, project or role; input that reaches a query, a path, a shell or HTML
   - load: no limit, a query in a loop, growth without end; name the load you assume
   - tests: risky new logic that no test would catch when it breaks, or a test that passes without the change
2. **What is not needed?** Code the change could do without, only where removing it is clearly better.
3. **Does each finding hold?** Defend the code against it once. Confirmed: you ran it or can trace the failing path. Otherwise unconfirmed.

Severity: critical loses data or opens access; high is a bug users will meet; medium will cost later; low is taste.

One review at the end of a piece of work is enough. Whoever repairs a finding proves it with a test; a second reader is for a repair that
became a change of its own, and looks only at that.
