---
name: performance-optimization
description: "Making something faster with numbers before and after: targets, one-shot tools for pages, endpoints, queries, bundles and memory, and traps. Use when a page, list, map, query or build is slow or heavy, or when Core Web Vitals or load must improve. Unknown cause: debug-investigation."
---
# Making it faster

Measure, change one thing, measure again the same way. Report both numbers, the median of several runs, on data as large as his real
data (some of his lists hold hundreds of thousands of rows). A gain smaller than the spread between runs is no gain: take it out.

## Targets, unless the project has its own

| What | Good |
|---|---|
| Largest Contentful Paint | 2.5 s or less |
| Interaction to Next Paint | 200 ms or less |
| Cumulative Layout Shift | 0.1 or less |
| Total Blocking Time (lab only) | 200 ms or less |
| List or detail endpoint, p95 | 200 ms or less |
| First JavaScript load, gzipped | 200 KB or less |

## Tools that exit

- **Page:** `npx lighthouse <url> --only-categories=performance --output=json --quiet --chrome-flags="--headless"` against the app he has
  running, or a performance trace through the browser tools. Try it at phone speed as well.
- **Bundle:** the build's own size report, `npx vite-bundle-visualizer`, `npx size-limit` as a limit in CI, `npx knip` for unused packages.
- **Endpoint:** time it with real parameters twenty times; count the queries per request.
- **Query:** Mongo `explain("executionStats")`, PostgreSQL `EXPLAIN (ANALYZE, BUFFERS)`.
- **Node memory:** heap snapshots before and after a load. **Go:** `go test -bench`, `pprof`.

## What usually pays, in this order

1. Fewer round trips: a query in a loop becomes one query; parallel instead of one after the other.
2. An index that fits the filter and the sort; a projection instead of whole documents.
3. Less data: pagination on the server, no hidden columns, compressed responses.
4. Less JavaScript at the start: load routes, maps, charts and 3D when they are needed.
5. Fewer renders: state closer to where it is used, a virtual list above a few hundred rows.
6. Pictures: AVIF or WebP in the shown size, `width` and `height` set, `fetchpriority="high"` on the one large picture at the top and
   `loading="lazy"` on those below.
7. A cache, last, and only with a rule for when it is thrown away. One tenant's data never reaches another.

## Traps

- Vite 8 replaced `manualChunks`: the object form is gone and the function form is old; use `codeSplitting`. Splitting by hand often
  makes the first load slower.
- `useMemo` everywhere costs more than it saves; look at the profiler first.
- A development build and a warm cache both lie. Measure the production build, cold and warm.
- Response shape, field names and sort order stay as they are.
