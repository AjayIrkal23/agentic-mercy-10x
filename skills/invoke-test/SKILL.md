---
name: invoke-test
description: "Tests, by implementation-engineer."
argument-hint: "[what to test]"
disable-model-invocation: true
---

The owner asks `implementation-engineer` for tests of: $ARGUMENTS

Without a target, it is the work of this conversation. The tests describe what has to be true for a user of the code, and each one has been seen to fail without the
code it is for. A fault that a test finds is reported, and fixed when it is in our own work. Existing tests are not weakened.
