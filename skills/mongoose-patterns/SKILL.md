---
name: mongoose-patterns
description: "Mongoose and MongoDB patterns from the owner's apps: lean reads, tenant scope, indexes, casting in aggregations, soft delete, safe backfills, what changed in Mongoose 9. Use when writing a model, query, aggregation, index or data repair, or when a Mongo query is slow."
---
# Mongoose patterns

The repository's `CLAUDE.md`, `CODEX.md` and `server_docs/` win. These are the defaults where it is silent.

## Traps

- **Aggregation pipelines are not cast.** Mongoose casts query filters only. A string id in `$match` matches nothing and raises no
  error: `{ $match: { companyId: new Types.ObjectId(companyId), createdAt: { $gte: new Date(from) } } }`.
- **Validate an id before casting** (`Types.ObjectId.isValid(id)`) and throw the repository's 400 error, or a cast error escapes as 500.
- **Soft delete is a filter on every read and every count** (`deletedAt` or `isDeleted`). Prefer one shared filter helper or a query
  middleware over remembering it, and add the field to the compound indexes.
- **Tenant scope comes from the signed-in user**, never from a client-sent `companyId`, and is in the filter of every read and
  every write.
- **Which major?** Look in `package.json`; his apps run 8 and 9.
  - `{ returnDocument: "after" }` works in both. `{ new: true }` is the old form and logs a warning in 9.
  - In 9: pre hooks get no `next()` (return a promise), update pipelines throw unless enabled, `FilterQuery` is `QueryFilter`.

## Reads

- `.lean()` and an explicit projection: `Model.find(filter, "name status updatedAt").lean()`. Hydrated documents are for code that
  calls `save()` or document methods.
- Lists paginate on the server: `sort` on a whitelisted key, `skip` / `limit` (a range cursor on `_id` or `createdAt` for deep pages),
  and `countDocuments` with the same filter.
- `populate` costs one extra query per path; in lists give it a `select`, or use one `$lookup`.

## Indexes

- Every field in a list filter, sort or `$match` is backed by an index. Compound order: equality, then sort, then range. A very
  selective range may go before the sort.
- Declare indexes on the schema (`schema.index({ companyId: 1, status: 1, updatedAt: -1 })`) and let the repository's index step
  build them; request code never calls `createIndex`.
- `explain("executionStats")`: `IXSCAN` with `totalDocsExamined` close to `nReturned` is healthy, `COLLSCAN` on a large collection
  needs an index.
- In a pipeline: `$match` and `$sort` first, where an index can serve them; `$limit` before `$lookup` when the result is paged; the
  foreign field of a `$lookup` has an index. A `$project` at the start only repeats what the database does by itself; put it last.
- `$facet` for "page plus total" reads the whole match set and is limited to one 16 MB document: two queries are usually faster.

MongoDB's own guides are in `references/mongodb/`; read the one that fits when a query is slow:
`core-indexing-principles.md` (compound and covered indexes, collation), `aggregation-optimization.md` (`$lookup`, `$group`, memory),
`antipattern-examples.md` (`$regex`, `$exists`, `$where`, sorting in memory), `update-query-examples.md`. Their examples are for the
shell; Mongoose casting and tenant scope still apply.

## Schemas and writes

- `{ timestamps: true }` on every schema. `enum` on the path and the same values in the route schema. Models stay thin: services own
  logic, not pre-save hooks with side effects.
- Updates are atomic operators with the tenant in the filter: `findOneAndUpdate(filter, { $set }, { returnDocument: "after",
  runValidators: true })`.
- A transaction works only on a replica set; say so instead of assuming.
- Tests use the repository's set-up (in-memory Mongo or mocked models) and look at the filter and projection a service builds, the tenant
  scope, and the types in a pipeline.
- A backfill is a script that is idempotent (its filter is "not yet migrated"), batched (`bulkWrite` in chunks of a few hundred),
  a dry run by default, and prints counts before and after. Against a real database it runs only with the owner's word; on
  production also with a fresh backup.
