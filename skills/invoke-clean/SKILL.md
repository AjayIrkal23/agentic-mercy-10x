---
name: invoke-clean
description: "What a change left behind, by implementation-engineer."
argument-hint: "[change or area]"
disable-model-invocation: true
---

The owner asks `implementation-engineer` to clean up after: $ARGUMENTS

Without a target, it is the work of this conversation. The agent works by the skill `dead-code-and-change-audit`: what our own change left unused goes; older dead code
is listed with the search that found no use, and stays until the owner says so.
