---
name: invoke-debug
description: "The cause of a fault, by debug-detective."
argument-hint: "[what goes wrong]"
disable-model-invocation: true
---

The owner asks `debug-detective` for the cause of: $ARGUMENTS

Without a target, it is the fault this conversation is about. Give the agent the owner's words unchanged, what was tried already and what changed lately. It
proves the cause before it changes anything, and fixes it when the fix is small. Say what the cause was, what fixed it and how that was proven.
