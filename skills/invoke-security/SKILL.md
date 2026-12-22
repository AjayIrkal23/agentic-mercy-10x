---
name: invoke-security
description: "A security check, by security-sentinel."
argument-hint: "[change or area]"
disable-model-invocation: true
---

The owner asks `security-sentinel` for a security check of: $ARGUMENTS

Without a target, it is the work of this conversation: the diff and the new files. A whole app, or one side of it, goes to the skill `app-security-scan` instead. Check a
finding against the code before you report it, the serious ones first. Fix the confirmed ones when the change is ours.
