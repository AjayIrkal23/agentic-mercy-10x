---
name: postgres-patterns
description: "PostgreSQL facts that are easy to get wrong, with a short guide per topic: index choice, types, locks, queues, pages, row level security, connections and changes to a live schema. Use when writing SQL, a table or a migration, or when a Postgres or Supabase query is slow."
paths:
  - "**/*.sql"
  - "**/migrations/**"
  - "**/migrate/**"
  - "**/db/**"
---

# PostgreSQL

When a database server is connected, read the schema there instead of guessing it from migrations. `ALTER SYSTEM`, `REVOKE` and other
server-wide changes are the owner's decision, on a development server too.

## Traps

- Foreign keys are not indexed by themselves. The query below finds the missing ones.
- `CREATE INDEX` blocks every write until it is done. On a live table: `CREATE INDEX CONCURRENTLY`, alone in its migration file.
- `ALTER TABLE` waits behind a long query, and everything else then waits behind it. `SET LOCAL lock_timeout = '5s'` first.
- A rename or a drop breaks the version that still runs during the deploy: add, fill, switch, and drop in a later release.
- Row level security: write `USING ((SELECT auth.uid()) = user_id)`, or the function runs once per row; index that column.
- `text`, not `varchar(255)`; `timestamptz`, not `timestamp`; `numeric` for money, never `float`.
- Ids: `bigint`, or `uuidv7()` from PostgreSQL 18 on when they must not be guessable. Random v4 ids scatter the index.
- `max_connections` and `shared_preload_libraries` change only with a restart.
- Prisma has no down migrations: write a forward migration that reverses the change. Drizzle: `generate`, then `migrate`. Goose and
  golang-migrate: paired up and down files.

## Which guide

Files in `references/supabase/`, one page each:

| Task | Read |
|---|---|
| Change a table that is in use, fill a column, undo a migration | `references/schema-change/schema-change.md` |
| Query is slow | `monitor-explain-analyze`, then `query-missing-indexes`, `query-composite-indexes` |
| Which index | `query-index-types`, `query-partial-indexes`, `query-covering-indexes`, `advanced-jsonb-indexing` |
| Long lists, many inserts, insert or update | `data-pagination`, `data-batch-inserts`, `data-upsert`, `data-n-plus-one` |
| Workers taking jobs, deadlocks, long transactions | `lock-skip-locked`, `lock-deadlock-prevention`, `lock-short-transactions`, `lock-advisory` |
| New table | `schema-data-types`, `schema-primary-keys`, `schema-constraints`, `schema-foreign-key-indexes` |
| Who may see which row | `security-rls-basics`, `security-rls-performance`, `security-privileges` |
| Too many connections | `conn-pooling`, `conn-limits`, `conn-idle-timeout`, `conn-prepared-statements` |

Writes where two requests can meet (stock, money, unique rows): `data-integrity`.

```sql
-- foreign keys without an index
SELECT c.conrelid::regclass, a.attname
FROM pg_constraint c
JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = ANY(c.conkey)
WHERE c.contype = 'f' AND NOT EXISTS (
  SELECT 1 FROM pg_index i WHERE i.indrelid = c.conrelid AND a.attnum = ANY(i.indkey));
```
