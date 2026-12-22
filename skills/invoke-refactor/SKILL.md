---
name: invoke-refactor
description: "The same behaviour in better shape, by implementation-engineer."
argument-hint: "[what to restructure]"
disable-model-invocation: true
---

The owner asks `implementation-engineer` to restructure: $ARGUMENTS

Without a target, it is the code this conversation is about. The behaviour stays the same: the tests are green before the first step and after each one, and where there
are none, the ones that hold today's behaviour come first. Whatever uses a renamed or moved thing is changed along with it. A fault found on the way is
reported, not mixed in.
