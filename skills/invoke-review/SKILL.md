---
name: invoke-review
description: "Review by santa-reviewer."
argument-hint: "[files, commits or description]"
disable-model-invocation: true
---

The owner asks for a review by `santa-reviewer` of: $ARGUMENTS

Without a target, it is the work of this conversation: the diff and the new files. Give the reviewer the task and the change, not your opinion of it, and
use `model: opus` when money, access or data is at stake. Check each finding against the code. Report the confirmed ones first; fix them
when the change is ours.
