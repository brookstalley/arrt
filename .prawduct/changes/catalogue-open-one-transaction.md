---
schema: 1
type: perf
scope: catalogue-open-one-transaction
date: 2026-11-30
title: A catalogue's schema is committed once, so opening a new file is quicker
---
The owner's "Yes" of 2026-11-30. `SqliteDurableStore` ran its schema through `executescript` with no transaction, so
each of a new catalogue's 68 `CREATE` statements committed, and waited for the disk, by itself. The suite's
`catalogue_file` fixture, which opens one, was 63% of the curation suite's test time and 22% of the browser suite's. The
schema, and the columns an older file lacks, now run in one `BEGIN IMMEDIATE`, committed once. The file holds the same
objects. A schema that fails part way leaves the file as it was, and an open still waits for another writer.

## Consumer note

none: the file's shape, the Player contract and the API are unchanged.
