---
schema: 1
type: perf
scope: catalogue-open-one-transaction
date: 2026-11-30
title: A catalogue's schema is written in one transaction, so opening a new file waits for the disk once
---
The owner's "Yes" of 2026-11-30. `SqliteDurableStore` ran its schema through `executescript` with no transaction, so
each of a new catalogue's 78 `CREATE` statements committed, and waited for the disk, by itself. That fixture was 63% of
the curation suite's test time and 22% of the browser suite's. The schema now runs in one `BEGIN IMMEDIATE`: the file
holds the same objects, a schema that fails part way leaves none of itself, and an open that has a table to add waits
for another writer instead of being refused.
