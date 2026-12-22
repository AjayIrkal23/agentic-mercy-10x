---
name: invoke-verify
description: "Proof that finished work works, by qa-verifier."
argument-hint: "[what to prove]"
disable-model-invocation: true
---

The owner asks `qa-verifier` for proof that this works: $ARGUMENTS

Without a target, it is the work of this conversation. Give the agent the owner's requests, one by one, and what was built for each. Report per request: works, does not, or
not proven and what is missing for it. What fails goes back to whoever wrote it.
