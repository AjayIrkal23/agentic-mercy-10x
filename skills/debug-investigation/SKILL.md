---
name: debug-investigation
description: "Finding the real cause before changing code: reproduce, compare with what works, test one idea at a time, measure slow things. Use for \"not working\", \"still same\", \"it broke again\", a crash, a flaky test, wrong data, or something slow or laggy whose cause nobody has shown."
---
# Finding the cause

A fix without a shown cause usually moves the problem. The cause is shown when you can name the input, the state and the line, and
when changing that one thing makes the failure appear and disappear.

"Still same" means the last fix missed. Go back to the reproduction; do not add a second fix on top of the first. Undo what did not help.

## The way that works

1. **Get a failure you can run.** A failing test, a request against the running app, the CLI with a fixture, a captured payload replayed
   through the function. Seconds, not minutes. Check that it is his failure and not a neighbour of it. For something that fails
   sometimes, run it in a loop and raise the rate until it fails often.
2. **Read the whole error,** then what changed: `git log -p` on the files, new versions, environment names, data.
3. **Find where it breaks.** Across several parts (browser, API, worker, database) look at what goes in and out at each border once,
   and let that show the part. Then follow the wrong value backwards to where it was made. Fix it there, not where it surfaced.
4. **Compare with something that works:** a sibling screen, another company, the previous version. List every difference, also the ones
   that "cannot matter".
5. **One idea at a time.** "If X is the cause, then Y will happen." Test it with the smallest change. If it is wrong, take the change
   out again.
6. **Fix, with the reproduction as a test.** Then run it, the neighbours and the package's tests. Search for the same mistake elsewhere
   and report it.

After three fixes that did not hold, the design is the suspect. Say so, with what each attempt showed.

## Where his bugs usually sit

- Works on the PC, not on the server: environment name missing in Coolify, build-time variable baked into the bundle, an old image, a
  service worker serving the old page.
- Empty list or missing field: the response schema dropped the field (Fastify), a string id in a Mongo `$match`, the wrong tenant, a soft
  delete filter, an envelope parsed twice.
- Wrong time: India time on the server against UTC in the database or the browser.
- Works after a reload only: stale cache, an effect without its dependency, a listener added twice.
- Data that is already wrong stays wrong after the code fix: say whether it needs a repair.

## Slow, laggy, high memory

Measure before you change anything, on data the size of his real data: the endpoint's time and its queries (`explain`), a browser
performance trace, the render count, memory over time. Name the largest part. Change that one thing, measure again the same way, several
runs, and give both numbers. Limits and tools: `performance-optimization`.

## Clean up and report

Tag temporary logs (`[DEBUG-a4f2]`) so that one search removes them. Report the cause with file and line, the evidence, the fix, what
you ran, and what is still unproven. If you could not reproduce it, say that first, list what you tried and what would settle it (a log,
a HAR file, access). In production only read; a change there needs his word.
