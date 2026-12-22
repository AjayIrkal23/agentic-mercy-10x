---
name: code-review-and-quality
description: "What to look for when judging code in the owner's repositories, and how to report it: severity, proof, his structure rules. Use when he asks to review a file, a pull request or how good some code is. For breaking a finished diff use santa-review; for a whole repository tech-debt-audit."
---
# Reviewing code

Read the task first, then the tests, then the changed files in full together with their callers. A diff alone hides what it broke.
Run the repository's own checks if they were not run.

## Look for

- **Does it do what was asked,** all of it, and nothing else?
- **Wrong results:** empty and single-item cases, limits, time zones, rounding, two requests at once, a retry, a partial failure, an error
  that is swallowed.
- **Access:** the tenant and the role are checked on the server, on every read and write, from the signed-in user.
- **His structure:** thin controller, logic in the service, server-side filter, sort and pagination, envelope and error shape
  (`api-contract-standards`), types in the types folder, files under 250 lines, existing helpers reused.
- **Data and cost:** a query in a loop, a list without a limit, a new filter without an index, a render that repeats, a large import.
- **Left behind:** the old path beside the new one, unused exports, a changed contract with a caller that was missed, docs that are now
  wrong.
- **Tests:** would they fail if the code were wrong?
- **Simpler:** could half of it go? Name the shorter way.

## Report

Most serious first. For each finding: `severity | file:line | what goes wrong, with the input that shows it | smallest fix`.

- **Critical:** data loss, a security hole, a broken main flow. **High:** wrong for real users. **Medium:** will cause trouble.
  **Low:** worth knowing.
- Say how sure you are and whether you ran it or only read it. A guess is allowed if it is marked as one.
- Taste is not a finding. Good parts need no list.
- Older problems that this change did not cause go in their own short list.

End with one line: ready, or what has to change first. If there is nothing wrong, say so plainly. A review changes no code unless he
asked for the fixes too.
