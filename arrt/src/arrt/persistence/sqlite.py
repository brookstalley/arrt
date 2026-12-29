"""A `CatalogueStore`, and Programming's `ProgrammingStore`, over a SQLite file.

SQLite was chosen because it has no dependency to resolve, no server to run, and
a file that can be copied to a backup and back again — which is how this
catalogue's restore path is meant to work.

This module is one domain adapter over that file: it owns the catalogue's
tables, the mapping between its records and rows, and the ordering and paging
decisions that make a listing stable. Everything about connections, statements,
locking and constraint translation lives in `durable.py`, and what every adapter
does identically lives in `adapter.py` — so what remains here reads as the
catalogue rather than as SQL plumbing. `sqlite_discovery.py` is the other
adapter, over the same open file.

Ordering is decided here rather than below because it is a product judgement, not
a storage one: title is what a curator scans by, and id breaks ties so that the
same page request never comes back in a different order.

**The unique indexes below do not replace the service layer's rules.** Every
catalogue rule is applied in the service layer, where a refusal can be phrased for
whoever asked; a partial index here catches the case where some path forgets to,
and its message names only the table. Enforcement in two places would be a defect
if they could disagree — they cannot, because the index is strictly the weaker
statement of the same rule.
"""

import json
import logging
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Final

from arrt.persistence.adapter import BY_ID, TableAdapter, from_iso, require_datetime, to_iso
from arrt.persistence.catalogue import HeldFiles, SourceOfAnAcceptedWork, TopicTally, WorkQuery, WorkToAcquire
from arrt.persistence.durable import OrderBy, SqliteDurableStore, ordering
from arrt.persistence.errors import StorageError
from arrt.persistence.folding import search_fold, surname_fold
from arrt.persistence.records import (
    AcquisitionMethod,
    ArrangedBy,
    Artist,
    Artwork,
    ArtworkPage,
    ArtworkStatus,
    AskedWork,
    Client,
    Display,
    EventKind,
    EventPage,
    FacetDerivation,
    FactLookup,
    FailureKind,
    FetchOutcome,
    FetchStatus,
    HistoryEvent,
    IdentitySetBy,
    LabelOutput,
    MatColor,
    MatMethod,
    Original,
    QueuedAcquisition,
    Rendition,
    RenditionKind,
    ReplacedOriginal,
    RightsStatus,
    Scene,
    SceneLifetime,
    ScenePin,
    SceneStatus,
    Showing,
    Source,
    SourceClass,
    TextCredit,
    Theme,
    ThemeAssignment,
    ThemeMembership,
    VocabularyKind,
    Wall,
    WallHangings,
    WorkExclusion,
    WorkFacet,
    WorkNote,
    WorkOrder,
)

log = logging.getLogger(__name__)

CATALOGUE_SCHEMA = """
-- `family_name` and `given_name` are nullable because a record that is not a
-- person — a culture, a workshop, an anonymous master — has neither, and
-- because a file written before they existed has neither either. Both cases
-- read the same way downstream and are meant to: the label falls back to `name`
-- rather than splitting one by a rule that is wrong for "van Gogh".
--
-- `display_nationality` is the same shape of decision one field over: what a
-- museum printed is prose rather than a demonym — "Born Moscow (formerly Russian
-- Empire, now Russia)", "American, born Russia (Latvia)" — and a wall label has
-- no room for it. Null means the label uses `nationality` as recorded, so a
-- record nobody has shortened reads exactly as it did before the column existed.
CREATE TABLE IF NOT EXISTS artists (
    id             TEXT PRIMARY KEY,
    name           TEXT NOT NULL,
    nationality    TEXT,
    born           INTEGER,
    died           INTEGER,
    lifespan_text  TEXT,
    biography      TEXT,
    family_name    TEXT,
    given_name     TEXT,
    display_nationality TEXT,
    wikidata_qid   TEXT,
    wikidata_qid_set_by TEXT
);

CREATE TABLE IF NOT EXISTS artworks (
    id            TEXT PRIMARY KEY,
    title         TEXT NOT NULL,
    artist_id     TEXT REFERENCES artists(id),
    date_created  TEXT,
    medium        TEXT,
    dimensions    TEXT,
    description   TEXT,
    rights        TEXT,
    status        TEXT NOT NULL,
    accepted_at   TEXT,
    created_at    TEXT NOT NULL,
    commentary    TEXT,
    wikidata_qid  TEXT,
    wikidata_qid_set_by TEXT,
    -- The person's private note. Read and written only by `get_work_note` and
    -- `set_work_note`, and no field of `Artwork`: that record is what labels,
    -- feeds and models are built from.
    note            TEXT,
    note_updated_at TEXT,
    description_source  TEXT,
    description_url     TEXT,
    description_licence TEXT
);

CREATE INDEX IF NOT EXISTS artworks_by_status ON artworks(status);

-- What a work IS, in the same typed vocabulary the curator's taste is expressed
-- in. A new table rather than columns on `artworks`, because a work has many
-- facets and each carries its own derivation and provenance note.
--
-- This table needed no written migration: `CREATE TABLE IF NOT EXISTS` and
-- `CREATE UNIQUE INDEX IF NOT EXISTS` both reach a catalogue file written before
-- they existed, which is the case `durable.py`'s widening step and
-- `migrations.py` between them exist to cover. Adding a *table* is neither.
-- `value` is COLLATE NOCASE, and the column is where it has to be said. Every
-- read of a facet value — the uniqueness below, the filter's match, the
-- `GROUP BY` the counts are taken over, the vocabulary's ordering — has to agree
-- about whether "Baroque" and "baroque" are one value. Declared on the column,
-- they cannot disagree; declared per statement, the first one written without it
-- splits a rail in two and halves both counts, silently and only on real data.
--
-- Set before the first row existed, because after it this is a migration and a
-- de-duplication rather than one word in the DDL. The writers disagree about
-- case by nature: the topic sweep writes Wikidata's labels ("painting",
-- "Impressionism"), and inference from museum text and a model's answer, still
-- to come, is the documented source of inconsistent casing.
CREATE TABLE IF NOT EXISTS work_facets (
    id           TEXT PRIMARY KEY,
    artwork_id   TEXT NOT NULL REFERENCES artworks(id),
    kind         TEXT NOT NULL,
    value        TEXT NOT NULL COLLATE NOCASE,
    derivation   TEXT NOT NULL,
    source_note  TEXT,
    created_at   TEXT NOT NULL,
    value_qid    TEXT
);

-- A work is Baroque once. Load-bearing rather than tidy: a facet's count is a
-- plain `COUNT(*)` over these rows (with the derived artist rows, `_FACETS`), so
-- a second identical row on one work would
-- inflate the number a curator reads off the collection — and would do it
-- invisibly, since the grid it labels would still show that work once.
CREATE UNIQUE INDEX IF NOT EXISTS work_facets_once_per_work ON work_facets(artwork_id, kind, value);

-- Serves the two reads that are asked once per request per kind: "which works
-- carry this value" (the filter's subquery) and "every value of this kind" (the
-- counts). It enforces nothing — the uniqueness above is the constraint.
CREATE INDEX IF NOT EXISTS work_facets_by_value ON work_facets(kind, value);

CREATE INDEX IF NOT EXISTS work_facets_by_artwork ON work_facets(artwork_id);

-- `value_qid` is the Wikidata item a value names, where one does: the Topic page
-- the value opens. Nullable, because an inferred facet may name no item, and
-- because the widening step can only add a column that allows NULL to a file
-- written before it existed. Indexed for the Topic page's one read, "which works
-- carry this item"; it enforces nothing.
CREATE INDEX IF NOT EXISTS work_facets_by_item ON work_facets(value_qid);

-- A theme has an order and no pace: `rotation_interval_seconds` and `shuffle`
-- moved to `walls` on 2026-10-13 (ruling 2 of 2026-10-11), and
-- `migrations.carry_rotation_to_walls` carries a file that still has them.
--
-- A theme is global: nothing here says where it is hanging. `is_active` and its
-- `themes_one_active` partial index were dropped on 2026-08-12, when hanging
-- became an act against a named wall; `migrations.py` carries the file that
-- still has them.
CREATE TABLE IF NOT EXISTS themes (
    id                        TEXT PRIMARY KEY,
    name                      TEXT NOT NULL UNIQUE,
    description               TEXT,
    created_at                TEXT NOT NULL,
    is_default                INTEGER NOT NULL DEFAULT 0,
    is_hidden                 INTEGER NOT NULL DEFAULT 0,
    -- The work that stands for the theme; no REFERENCES, as for every work id
    -- Programming holds opaquely.
    cover_work_id             TEXT,
    -- What the theme keeps itself in order by (`ArrangedBy`); null for one in
    -- the order a curator gave it. An older release reads neither this nor
    -- `holds_all`, and shows the theme in the order last written.
    arranged_by               TEXT,
    holds_all                 INTEGER NOT NULL DEFAULT 0
);

-- New works join the default theme, and there is at most one. "At most", not
-- "exactly": a catalogue with no theme marked is ordinary, and acceptance then
-- joins nothing.
CREATE UNIQUE INDEX IF NOT EXISTS themes_one_default ON themes(is_default) WHERE is_default = 1;

-- An installed Player, by name and the verifier of its one token. Nothing about
-- the device: what outputs it has is what it reports in its heartbeat file.
CREATE TABLE IF NOT EXISTS clients (
    id               TEXT PRIMARY KEY,
    name             TEXT NOT NULL UNIQUE,
    created_at       TEXT NOT NULL,
    token_verifier   TEXT,
    token_issued_at  TEXT
);

-- One physical screen, keyed by the identity its client read from the device
-- (a Frame's device id) or, for an output with none, `{client_id}/{output}`.
-- `client_id` is the client that last reported it, null once another device has
-- been reported on that output. Nothing about the device beyond what it is and
-- where it is plugged in; the forbidden columns are listed on the `Wall` record.
CREATE TABLE IF NOT EXISTS displays (
    id               TEXT PRIMARY KEY,
    identity         TEXT NOT NULL UNIQUE,
    client_id        TEXT REFERENCES clients(id),
    output           TEXT NOT NULL,
    kind             TEXT,
    first_seen       TEXT NOT NULL
);

-- One display per output of a client: what a client reports on one output is
-- one device. The heartbeat's reconciliation keeps it so first; this is the
-- weaker statement of the same rule. It also answers "which displays does this
-- client drive", asked on every poll a client makes.
CREATE UNIQUE INDEX IF NOT EXISTS displays_one_per_output ON displays(client_id, output) WHERE client_id IS NOT NULL;

-- A surface that captions a wall: today an e-paper panel on some client.
-- `wall_id` is one nullable column, so a label output captions at most one wall
-- by the shape of the row; a wall may have many.
CREATE TABLE IF NOT EXISTS label_outputs (
    id               TEXT PRIMARY KEY,
    client_id        TEXT NOT NULL REFERENCES clients(id),
    output           TEXT NOT NULL,
    wall_id          TEXT REFERENCES walls(id)
);

CREATE UNIQUE INDEX IF NOT EXISTS label_outputs_one_per_output ON label_outputs(client_id, output);

CREATE INDEX IF NOT EXISTS label_outputs_by_wall ON label_outputs(wall_id);

-- A place where art hangs, and which display shows it. The forbidden columns
-- are listed on the `Wall` record; the rule is that this table must survive its
-- television being replaced.
--
-- `display_id` arrived 2026-10-08 and reaches an older file through the
-- widening step. The `client_id` and `output` it replaced are carried onto
-- displays and dropped by `migrations.walls_name_displays`.
CREATE TABLE IF NOT EXISTS walls (
    id               TEXT PRIMARY KEY,
    name             TEXT NOT NULL UNIQUE,
    created_at       TEXT NOT NULL,
    display_id       TEXT REFERENCES displays(id),
    -- How the wall's Player draws the mat, or NULL for its own default. The
    -- values are checked by the service: a CHECK here would bind new files
    -- only, since an added column cannot carry one onto an older file.
    mat_mode         TEXT,
    -- How the wall plays its theme: how long each work stays up, and whether in
    -- shuffled order. NULL on either is the deployment default rather than
    -- "unset", so a wall that has chosen nothing is an ordinary wall.
    rotation_interval_seconds INTEGER,
    shuffle          INTEGER,
    -- The shapes the wall shows, as width over height: the tallest and the
    -- widest. NULL on either is no limit on that side, which is every wall
    -- that has chosen nothing.
    min_aspect_ratio REAL,
    max_aspect_ratio REAL,
    -- The wall's dark hours, each 'HH:MM' in the household's local time, or
    -- NULL on both for a wall lit all day. Both or neither, checked by the
    -- service for the reason `mat_mode` gives. Widened onto an older file, where
    -- both read NULL: an older release ignoring them lights the wall at night,
    -- which is the wall as it was before it had dark hours.
    dark_from        TEXT,
    dark_until       TEXT
);

-- One wall per display, since one screen shows one picture. The service refuses
-- a second by name first; this is the weaker statement of the same rule, for a
-- path that forgets to.
CREATE UNIQUE INDEX IF NOT EXISTS walls_one_per_display ON walls(display_id) WHERE display_id IS NOT NULL;

-- What is hanging on one wall. `wall_id` alone is the key, so "at most one theme
-- per wall" is the key rather than a rule anything has to check: a second theme
-- on a wall is a row that cannot be inserted. A wall with no row hangs nothing,
-- which is an ordinary state.
CREATE TABLE IF NOT EXISTS theme_assignments (
    wall_id      TEXT PRIMARY KEY REFERENCES walls(id),
    theme_id     TEXT NOT NULL REFERENCES themes(id),
    assigned_at  TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS theme_assignments_by_theme ON theme_assignments(theme_id);

-- The work last asked for by name on each wall (`AskedWork`). Programming's own.
-- `work_id` is its opaque reference to a Library work. `wall_id` is not a foreign
-- key either: a release that does not know this table would be refused the delete
-- of a wall it names.
-- A new table, so `CREATE TABLE IF NOT EXISTS` reaches an older file unaided.
CREATE TABLE IF NOT EXISTS asked_works (
    wall_id  TEXT PRIMARY KEY,
    work_id  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sources (
    id                   TEXT PRIMARY KEY,
    artwork_id           TEXT NOT NULL REFERENCES artworks(id),
    url                  TEXT NOT NULL,
    provider             TEXT NOT NULL,
    source_class         TEXT NOT NULL,
    acquisition_method   TEXT NOT NULL,
    rights_status        TEXT NOT NULL,
    is_primary           INTEGER NOT NULL,
    confidence           REAL,
    selection_rationale  TEXT,
    last_fetch_status    TEXT,
    last_fetched_at      TEXT,
    -- What that fetch said, finer than `last_fetch_status` (`FetchOutcome`).
    -- A column of its own, and the coarse one keeps its three values, because
    -- an older release reads `last_fetch_status` strictly and would fail on a
    -- new word there. Widened onto an older file, null on its rows.
    last_fetch_outcome   TEXT
);

CREATE INDEX IF NOT EXISTS sources_by_artwork ON sources(artwork_id);

-- Which source produced the held original is a single fact about the work.
CREATE UNIQUE INDEX IF NOT EXISTS sources_one_primary ON sources(artwork_id) WHERE is_primary = 1;

CREATE TABLE IF NOT EXISTS originals (
    id             TEXT PRIMARY KEY,
    artwork_id     TEXT NOT NULL UNIQUE REFERENCES artworks(id),
    source_id      TEXT NOT NULL REFERENCES sources(id),
    relative_path  TEXT NOT NULL,
    width          INTEGER NOT NULL,
    height         INTEGER NOT NULL,
    -- A zero-byte file is the 2024 pipeline's known download failure. The
    -- catalogue must not be able to record one as a held original.
    byte_size      INTEGER NOT NULL CHECK (byte_size > 0),
    content_hash   TEXT NOT NULL,
    -- How the fetch that produced these bytes ended. Nullable, because the column
    -- was added to a table that already had rows on disk and the widening step
    -- can only add columns that allow NULL — a null here means "written before
    -- this was recorded", which readers treat as complete rather than as partial.
    fetch_status   TEXT
);

-- The image a work held before the one in `originals`: one a work, kept until the
-- next replacement so that one can be undone. A row and its file go together, and
-- its path is never the held one's. A table of its own, so `originals` still holds
-- one row a work and an older release, which ignores this table, goes on reading it.
CREATE TABLE IF NOT EXISTS replaced_originals (
    artwork_id     TEXT PRIMARY KEY REFERENCES artworks(id),
    source_id      TEXT NOT NULL REFERENCES sources(id),
    relative_path  TEXT NOT NULL,
    width          INTEGER NOT NULL,
    height         INTEGER NOT NULL,
    byte_size      INTEGER NOT NULL CHECK (byte_size > 0),
    content_hash   TEXT NOT NULL,
    fetch_status   TEXT,
    replaced_at    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS renditions (
    id                   TEXT PRIMARY KEY,
    artwork_id           TEXT NOT NULL REFERENCES artworks(id),
    kind                 TEXT NOT NULL,
    target_width         INTEGER NOT NULL,
    target_height        INTEGER NOT NULL,
    relative_path        TEXT NOT NULL,
    source_content_hash  TEXT NOT NULL,
    generated_at         TEXT NOT NULL,
    content_sha256       TEXT,
    byte_size            INTEGER,
    -- The rule a presentation master was made by. Nullable because the
    -- widening step can only add a column that allows NULL.
    layout               TEXT
);

-- Media is fetched by content hash, so the hash is how a render is found.
CREATE INDEX IF NOT EXISTS renditions_by_content
    ON renditions(content_sha256);

-- One rendition per work per kind per geometry: a second row for the same
-- target is two answers to "is this current", and only one of them is right.
CREATE UNIQUE INDEX IF NOT EXISTS renditions_by_geometry
    ON renditions(artwork_id, kind, target_width, target_height);

CREATE TABLE IF NOT EXISTS mat_colors (
    id          TEXT PRIMARY KEY,
    artwork_id  TEXT NOT NULL REFERENCES artworks(id),
    hex_rgb     TEXT NOT NULL,
    method      TEXT NOT NULL,
    is_current  INTEGER NOT NULL,
    lab_l       REAL,
    lab_a       REAL,
    lab_b       REAL,
    reason      TEXT,
    model_id    TEXT,
    chosen_at   TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS mat_colors_by_artwork ON mat_colors(artwork_id);

-- Superseded choices stay; exactly one of them is the one in force.
CREATE UNIQUE INDEX IF NOT EXISTS mat_colors_one_current ON mat_colors(artwork_id) WHERE is_current = 1;

CREATE TABLE IF NOT EXISTS theme_memberships (
    theme_id    TEXT NOT NULL REFERENCES themes(id),
    artwork_id  TEXT NOT NULL REFERENCES artworks(id),
    position    INTEGER,
    added_at    TEXT NOT NULL,
    -- The group Ask put the work in, for this theme alone.
    placed_in   TEXT,
    PRIMARY KEY (theme_id, artwork_id)
);

CREATE INDEX IF NOT EXISTS theme_memberships_by_artwork ON theme_memberships(artwork_id);

-- Each screen size a display's Player reported, and when it last did, so
-- Programming judges a work against the largest size reported recently and not
-- the latest (`player-contract.md` § The heartbeat, minor 2: a window resized
-- smaller must not make every work suddenly fine). Programming's own: the
-- display is a Programming record, and no catalogue table is named. The sizes
-- go with their display (removing a client, folding a place display into the
-- Frame it turned out to be), so no path that deletes a display has to know
-- they exist.
CREATE TABLE IF NOT EXISTS reported_screens (
    display_id        TEXT NOT NULL REFERENCES displays(id) ON DELETE CASCADE,
    width_px          INTEGER NOT NULL,
    height_px         INTEGER NOT NULL,
    last_reported_at  TEXT NOT NULL,
    PRIMARY KEY (display_id, width_px, height_px)
);

-- Every work that has been offered the theme it was accepted into (the default,
-- or the theme its Get named), joined or not, so that a work is offered once:
-- neither a restore, which the Library announces as an acceptance, nor startup
-- reconciliation puts back a work the curator took out. Named for the default
-- because that was the only destination when the table was made, and renaming a
-- table is a written migration that buys nothing.
-- `artwork_id` is deliberately not a foreign key: it is Programming's reference
-- to a Library work, which the seam keeps opaque.
CREATE TABLE IF NOT EXISTS default_theme_offers (
    artwork_id  TEXT PRIMARY KEY,
    offered_at  TEXT NOT NULL
);

-- The works a curator took out of a theme that holds the whole collection, which would
-- otherwise take each back the next time it was announced. `artwork_id` is opaque, as
-- above. The rows go with their theme by the file's own rule, so a release that knows
-- nothing of this table can still delete one.
CREATE TABLE IF NOT EXISTS theme_removals (
    theme_id    TEXT NOT NULL REFERENCES themes(id) ON DELETE CASCADE,
    artwork_id  TEXT NOT NULL,
    removed_at  TEXT NOT NULL,
    PRIMARY KEY (theme_id, artwork_id)
);

-- The works a curator said not to show again on any wall. Filtered out of every
-- manifest, and the work stays held and in its themes. `artwork_id` is not a
-- foreign key: it is Programming's opaque reference to a Library work. A new
-- table, so `CREATE TABLE IF NOT EXISTS` reaches an older file unaided.
CREATE TABLE IF NOT EXISTS work_exclusions (
    artwork_id   TEXT PRIMARY KEY,
    excluded_at  TEXT NOT NULL
);

-- What each wall has shown: one row per stretch of one work on one wall, kept
-- from the Players' heartbeats. Programming's own. A wall shows one thing at a
-- time, so the wall and the start identify a showing. Neither id is a foreign
-- key: a wall removed keeps the fact that a work was shown on it, and
-- `work_id` is Programming's opaque reference to a Library work. A new table,
-- so `CREATE TABLE IF NOT EXISTS` reaches an older file unaided. Nothing
-- prunes it: it is the only record of what was on a wall at an hour.
CREATE TABLE IF NOT EXISTS showings (
    wall_id       TEXT NOT NULL,
    started_at    TEXT NOT NULL,
    work_id       TEXT NOT NULL,
    last_seen_at  TEXT NOT NULL,
    ended_at      TEXT,
    PRIMARY KEY (wall_id, started_at)
);

CREATE INDEX IF NOT EXISTS showings_by_work ON showings(work_id, last_seen_at);

-- Scenes: a work per wall, applied together over each wall's schedule
-- (`player-contract.md` § Scenes). Programming's own. `status` is stored as
-- written; a live preview whose `until` has passed reads as ended without a
-- write (`Scene.status_at`). New tables, so `CREATE TABLE IF NOT EXISTS`
-- reaches an older file unaided.
CREATE TABLE IF NOT EXISTS scenes (
    id          TEXT PRIMARY KEY,
    status      TEXT NOT NULL CHECK (status IN ('draft', 'live', 'ended')),
    lifetime    TEXT CHECK (lifetime IN ('preview', 'hold')),
    starts_at   TEXT,
    until       TEXT,
    created_at  TEXT NOT NULL,
    ended_at    TEXT
);

-- Every feed write asks for the live scenes and the draft, so the lookup is by
-- status and does not grow with the ended scenes kept behind them.
CREATE INDEX IF NOT EXISTS scenes_by_status ON scenes(status);

-- One wall's work in a scene. The scene is a foreign key, within Programming;
-- the wall is not, so a wall removed leaves its scene readable; `work_id` is an
-- opaque reference to a Library work.
CREATE TABLE IF NOT EXISTS scene_pins (
    scene_id  TEXT NOT NULL REFERENCES scenes(id),
    wall_id   TEXT NOT NULL,
    work_id   TEXT NOT NULL,
    PRIMARY KEY (scene_id, wall_id)
);

-- The history: one row per act, the Library's, written where each act happens
-- and from the day this table arrived (nothing earlier is recovered). No
-- foreign keys, deliberately: a history outlives what it names, and walls and
-- themes are Programming's, held here as opaque references. `detail` is JSON
-- carrying the words the event is read by, copied at the time.
CREATE TABLE IF NOT EXISTS history_events (
    id           TEXT PRIMARY KEY,
    kind         TEXT NOT NULL,
    occurred_at  TEXT NOT NULL,
    work_id      TEXT,
    run_id       TEXT,
    wall_id      TEXT,
    theme_id     TEXT,
    detail       TEXT
);

-- Newest first is the only order the history is read in, and a wall's history
-- is the one filter narrow enough to want its own index.
CREATE INDEX IF NOT EXISTS history_events_by_time ON history_events(occurred_at);
CREATE INDEX IF NOT EXISTS history_events_by_wall ON history_events(wall_id, occurred_at) WHERE wall_id IS NOT NULL;

-- The acquisition queue's memory of each work it has started on and not
-- finished: how many attempts failed in a row, when the next may be made, why the
-- last one failed, and a source someone named for the next. Deleted once the work
-- is fetched and prepared, so the table holds only the works still owing
-- something. "Gave up" is `failures` reaching the queue's limit, read rather than
-- stored, and what is in flight or why the queue is paused is not stored at all.
-- A new table, so `CREATE TABLE IF NOT EXISTS` reaches a file written before it
-- and no migration is needed.
--
-- `outcome`, `plugin`, `settled_qid` and `failed_at` were widened onto it later,
-- nullable, so an older file gains them on open and its rows read null: a
-- failure "not classified" and "not recorded when", tried on the schedule as
-- before. What the last failed fetch said, and which plugin said it, decide when
-- the work is tried again and the group Queue lists it under; `settled_qid` is
-- the work's item when an answer settled it; `failed_at` is when the last
-- failure was recorded, the one given up on included. `failure_kind`, widened the
-- same way, is what kind of failure a scheduled one was: what Queue groups it by
-- in place of its words, which carry per-work detail. No retry rule reads it.
-- `better_only`, widened with a default, is whether the fetch from `source_id` may
-- replace the held image only with a bigger one; a release from before it makes that
-- fetch without the check.
CREATE TABLE IF NOT EXISTS acquisition_queue (
    artwork_id   TEXT PRIMARY KEY REFERENCES artworks(id),
    failures     INTEGER NOT NULL DEFAULT 0 CHECK (failures >= 0),
    next_try_at  TEXT,
    detail       TEXT,
    source_id    TEXT REFERENCES sources(id),
    outcome      TEXT,
    plugin       TEXT,
    settled_qid  TEXT,
    failed_at    TEXT,
    failure_kind TEXT,
    better_only  INTEGER NOT NULL DEFAULT 0
);

-- What was last asked to fill a work's empty facts, or an artist's: the item the
-- registry answered about, the sources whose museum's record was read (a JSON
-- list of their addresses; NULL is none), and when. A
-- subject with a row is asked about again only when one of the two changes or the
-- answer has aged, so a fact nobody publishes is not looked for every day.
-- `had` is a JSON list of the fields known to have held a value: one of them
-- found empty was emptied by a person, and is not filled again. `from_item` is a
-- JSON object, field to value, of what was learned through the item, and goes with
-- it when a person says it was the wrong one; NULL is none. `subject_id` is an
-- artwork's id or an artist's, so it references neither table.
CREATE TABLE IF NOT EXISTS fact_lookups (
    subject_id   TEXT PRIMARY KEY,
    looked_at    TEXT NOT NULL,
    wikidata_qid TEXT,
    sources      TEXT,
    had          TEXT NOT NULL,
    from_item    TEXT
);
"""

#: The queue's table is keyed by the work alone: one row per work it owes something.
_BY_ARTWORK: Final[tuple[str, ...]] = ("artwork_id",)

#: The join's own key. A work appears at most once in a theme.
_MEMBERSHIP_KEY: Final[tuple[str, ...]] = ("theme_id", "artwork_id")

#: Tables that hang off a wall are keyed by it alone, which is what makes "one
#: theme per wall" a key rather than a claim.
_BY_WALL: Final[tuple[str, ...]] = ("wall_id",)

#: What a curator scans by, then a tie-break that makes paging repeatable.
_BY_TITLE: Final[tuple[OrderBy, ...]] = (OrderBy("title", ignore_case=True), OrderBy("id"))
_BY_NAME: Final[tuple[OrderBy, ...]] = (OrderBy("name", ignore_case=True), OrderBy("id"))

#: Displays and label outputs, by the client's name for them, then by id. Not by
#: client: a listing groups them by client itself, and a null client sorts first.
_BY_OUTPUT: Final[tuple[OrderBy, ...]] = (OrderBy("output"), OrderBy("id"))

#: The source that produced the held original leads; the rest are alternates.
_BY_PRIMARY: Final[tuple[OrderBy, ...]] = (
    OrderBy("is_primary", descending=True),
    OrderBy("url", ignore_case=True),
    OrderBy("id"),
)

#: Grouped by what the output is for, then by how big it is.
_BY_GEOMETRY: Final[tuple[OrderBy, ...]] = (
    OrderBy("kind"),
    OrderBy("target_width"),
    OrderBy("target_height"),
    OrderBy("id"),
)

#: Newest first, because a mat colour list is a history and the current choice
#: is the one at the top of it.
_BY_RECENCY: Final[tuple[OrderBy, ...]] = (OrderBy("chosen_at", descending=True), OrderBy("id"))

#: The only order a set of rows keyed by a wall has. Stated rather than left to
#: the file, because a listing with no ORDER BY is a different order on a
#: different day and every caller here is comparing sets.
_BY_WALL_ID: Final[tuple[OrderBy, ...]] = (OrderBy("wall_id"),)

#: Oldest exclusion first, the work id breaking a tie, so the list is the same twice.
_BY_EXCLUDED: Final[tuple[OrderBy, ...]] = (OrderBy("excluded_at"), OrderBy("artwork_id"))

#: Oldest scene first, the id breaking a tie, so the list is the same twice.
_BY_CREATED: Final[tuple[OrderBy, ...]] = (OrderBy("created_at"), OrderBy("id"))

#: A scene's pins, by wall.
_BY_SCENE_WALL: Final[tuple[OrderBy, ...]] = (OrderBy("scene_id"), OrderBy("wall_id"))
_PIN_KEY: Final[tuple[str, ...]] = ("scene_id", "wall_id")

#: Grouped by kind so a work's facets read as a vocabulary rather than a list.
_BY_KIND_VALUE: Final[tuple[OrderBy, ...]] = (OrderBy("kind"), OrderBy("value", ignore_case=True), OrderBy("id"))

#: Curated order, with the entries nobody placed after the ones somebody did.
_BY_POSITION: Final[tuple[OrderBy, ...]] = (
    OrderBy("position", nulls_last=True),
    OrderBy("added_at"),
    OrderBy("artwork_id"),
)


#: The artist table, joined only when something is searched across its name. The
#: join is `LEFT` because an unattributed work is ordinary and must still be
#: listed, and it cannot multiply rows — `artists.id` is a primary key — which is
#: what lets the count beside a page be a plain `COUNT(*)`.
_JOIN_ARTISTS: Final[str] = " LEFT JOIN artists ar ON ar.id = a.artist_id"

#: Where a work's derived `artist` facet says it came from: the Library's own
#: record of who made the work, `artworks.artist_id`.
ARTIST_FACET_SOURCE_NOTE: Final[str] = "the Library"

#: Every facet a work carries, as every read of facets sees them: the
#: `work_facets` rows, and one `artist` facet per work that has an artist,
#: derived here from `artworks.artist_id` and never written. **This is the one
#: definition of the derived row**, and every read (the filter, the vocabulary,
#: the counts, the topic reads, a work's own list) selects `FROM` it. The writes
#: (`add_facet`, `remove_facet`, `list_facet_rows`) touch `work_facets` alone.
#:
#: Derived rather than stored because a stored row would be a second copy of
#: `artworks.artist_id` that a rename, a merge or a reassignment would have to
#: keep current; this cannot go stale. Its id names the work (`artist:<work id>`)
#: and is no row's id, so nothing can delete it; its instant is the work's own.
#:
#: **Still one row per (work, kind, value)**, which the counts' `COUNT(*)` relies
#: on (`work_facets_once_per_work`): a work has at most one artist, so it gets at
#: most one derived row, and a stored `artist` row (nothing writes one, and
#: `CatalogueService` refuses to) is left out so it cannot double one. **The
#: stored half comes first, and must**: a compound's columns take their collation
#: from its first SELECT, so the artist's name is compared, grouped and filtered
#: ignoring case because `work_facets.value` is `COLLATE NOCASE`.
_FACETS: Final[str] = (
    "(SELECT wf.id AS id, wf.artwork_id AS artwork_id, wf.kind AS kind, wf.value AS value, "  # noqa: S608 -- constants only
    "wf.derivation AS derivation, wf.source_note AS source_note, wf.created_at AS created_at, "
    f"wf.value_qid AS value_qid FROM work_facets wf WHERE wf.kind <> '{VocabularyKind.ARTIST}' "
    f"UNION ALL SELECT '{VocabularyKind.ARTIST}:' || aw.id, aw.id, '{VocabularyKind.ARTIST}', "
    f"ar3.name, '{FacetDerivation.SOURCED}', '{ARTIST_FACET_SOURCE_NOTE}', aw.created_at, "
    "ar3.wikidata_qid FROM artworks aw JOIN artists ar3 ON ar3.id = aw.artist_id)"
)

#: What a curator scans by, then a tie-break that makes paging repeatable — the
#: same decision `_BY_TITLE` carries, spelled for the joined statement.
_WORKS_ORDER: Final[str] = 'a."title" COLLATE NOCASE, a."id"'

#: The artist's name, read by a correlated lookup rather than through
#: `_JOIN_ARTISTS`, which the statement carries only when a search needs it.
_ARTIST_NAME: Final[str] = '(SELECT ar2."name" FROM artists ar2 WHERE ar2."id" = a."artist_id")'

#: What SQL calls `search_fold` by, on both sides of every searched `LIKE`.
_FOLD: Final[str] = "search_fold"

#: What SQL calls `surname_fold` by, in the artist order.
_SURNAME: Final[str] = "surname_fold"

#: The artist's surname, folded, by `surname_fold`: the key Library › Artists
#: shelves by, so one artist sorts to one place on both screens.
_ARTIST_SURNAME: Final[str] = (
    f'(SELECT {_SURNAME}(ar2."name", ar2."family_name") FROM artists ar2 WHERE ar2."id" = a."artist_id")'  # noqa: S608 -- constants only
)

#: The artist's whole name folded, the tie-break inside one surname.
_ARTIST_FOLDED_NAME: Final[str] = (
    f'(SELECT {_FOLD}(ar2."name") FROM artists ar2 WHERE ar2."id" = a."artist_id")'  # noqa: S608 -- constants only
)

#: Every order the toolbar's Sort offers, each ending in a tie-break so a page
#: boundary falls in the same place on every request.
_WORKS_ORDERS: Final[dict[WorkOrder, str]] = {
    WorkOrder.TITLE: _WORKS_ORDER,
    # By surname, as Library › Artists shelves them. Unattributed last: `IS NULL`
    # sorts false before true. The folded strings compare as bytes, as the
    # Artists index compares them in Python, so no collation is named.
    WorkOrder.ARTIST: f"{_ARTIST_NAME} IS NULL, {_ARTIST_SURNAME}, {_ARTIST_FOLDED_NAME}, {_WORKS_ORDER}",
    # `rowid` breaks a tie between works added within one clock tick, in the
    # order they were inserted; the id, a random uuid, would not.
    WorkOrder.NEWEST: 'a."created_at" DESC, a.rowid DESC',
}

#: What free text is searched across, and it is the work's own words plus its
#: artist's name. **Facet values are deliberately not among them**: a facet is
#: chosen from a control that shows its count, and folding it into the text box
#: would give the same word two meanings — one exact and counted, one fuzzy and
#: not — with nothing on screen to say which had been used. The search results
#: page, which does say what matched, reads them (`library/services/held_search.py`).
_SEARCHED: Final[tuple[str, ...]] = (
    "a.title",
    "a.description",
    "a.commentary",
    "a.medium",
    "a.date_created",
    "ar.name",
)


#: The searched columns as one string, so the fold is one call and one
#: remembered entry per work rather than six (see `_FOLDS_REMEMBERED` in `folding.py`). They are
#: joined by the unit separator, which `str.split` treats as whitespace, so no
#: term can contain it and no match can run from one column into the next.
_SEARCHED_TEXT: Final[str] = " || char(31) || ".join(f"coalesce({column}, '')" for column in _SEARCHED)

#: `LIKE`'s own wildcards, which have to survive a curator typing one. Escaped
#: with a backslash declared per-clause as `ESCAPE '\'`; SQLite has no default
#: escape character, so without the clause a searched `%` would match everything.
_LIKE_SPECIAL: Final[str] = "\\%_"


def _like_pattern(term: str) -> str:
    """One search term as a contains-match, with its wildcards defused."""
    escaped = "".join(f"\\{character}" if character in _LIKE_SPECIAL else character for character in term)
    return f"%{escaped}%"


def _known_kind(value: str) -> VocabularyKind | None:
    try:
        return VocabularyKind(value)
    except ValueError:
        log.warning("Ignoring facet of unknown kind %r; this build knows %s.", value, ", ".join(VocabularyKind))
        return None


@dataclass(frozen=True, slots=True)
class _Restriction:
    """A `WorkQuery` rendered for SQL: which works, and how to ask for them."""

    #: The WHERE body over `artworks a`. `"1"` when nothing narrows.
    where: str
    values: tuple[Any, ...]
    #: True when the clause reads `ar.name`, so the artist table has to be joined.
    #: Tracked rather than always joining: on this catalogue the unconditional
    #: join cost measurably more than the search clause it exists for.
    reads_the_artist: bool

    @property
    def narrows(self) -> bool:
        """False when this selects the whole catalogue, and every caller checks it.

        A restriction that narrows nothing still renders as valid SQL — but a
        `WHERE artwork_id IN (SELECT id FROM artworks)` over a table of facets
        makes SQLite build an ephemeral index of every work and probe it once per
        facet row, to arrive at "all of them". Measured on the 4,000-work corpus,
        dropping that subquery took a facet count from 7.0 ms to 0.5 ms — and the
        unnarrowed case is the collection's *first* screen, so it is the one a
        curator meets before they have asked for anything.
        """
        return self.where != "1"

    def over_works(self, *, column: str) -> str:
        """The tail restricting a facet-table read to the works this selects.

        Empty when nothing narrows — see `narrows`.
        """
        if not self.narrows:
            return ""
        return f" AND {column} IN (SELECT a.id {self.source} WHERE {self.where})"

    @property
    def source(self) -> str:
        return "FROM artworks a" + (_JOIN_ARTISTS if self.reads_the_artist else "")


def _matching(query: WorkQuery) -> _Restriction:
    """Render `query` as a WHERE clause over `artworks a`, with its values to bind.

    One renderer for the page, its total, the facet counts and the vocabulary —
    which is the point. Four statements describing the same set in four
    hand-written clauses is four chances for the numbers beside a grid to be
    right about a different set from the one on screen.

    Every value is bound; nothing a caller typed is interpolated. `"1"` is the
    clause for an unnarrowed query, so the caller can always write `WHERE {where}`
    rather than deciding whether to write `WHERE` at all.
    """
    clauses: list[str] = []
    values: list[Any] = []

    if query.status is not None:
        clauses.append('a."status" = ?')
        values.append(str(query.status))

    if query.artist_id is not None:
        clauses.append('a."artist_id" = ?')
        values.append(query.artist_id)

    # One bound JSON array rather than a placeholder per id: a theme may hold
    # more works than SQLite will bind variables to one statement. `json_each`
    # is JSON1, part of every SQLite build since 3.38 and optional before it.
    # The server runs only on a uv-managed CPython (the Dockerfile's `uv python
    # install`), which bundles its own SQLite: 3.53.1 under 3.14.6, 2026-10-04.
    if query.within is not None:
        clauses.append('a."id" IN (SELECT value FROM json_each(?))')
        values.append(json.dumps(sorted(query.within)))

    # ANDed across terms, ORed across columns: "blue harbour" means both words
    # appear somewhere about the work, which is what a person typing two words
    # means. ORing the terms instead would make every extra word widen the
    # result, so a search would get less useful the more precisely it was asked.
    #
    # Folded on both sides by `search_fold`, and the term before its wildcards
    # are escaped, so the escaping is the last thing done to it.
    for term in query.terms:
        clauses.append(f"{_FOLD}({_SEARCHED_TEXT}) LIKE ? ESCAPE '\\'")
        values.append(_like_pattern(search_fold(term)))

    # ORed within a kind, ANDed across kinds — see `WorkQuery.facets`. A kind
    # present with nothing chosen narrows nothing, rather than selecting nothing:
    # an empty list is what a control sends when the curator has cleared it.
    for kind, chosen in query.facets.items():
        if not chosen:
            continue
        placeholders = ", ".join("?" for _ in chosen)
        clauses.append(
            f'a."id" IN (SELECT f.artwork_id FROM {_FACETS} f WHERE f.kind = ? AND f.value IN ({placeholders}))'  # noqa: S608 -- constants and ? placeholders only
        )
        values.append(str(kind))
        values.extend(chosen)

    return _Restriction(
        where=" AND ".join(clauses) if clauses else "1",
        values=tuple(values),
        reads_the_artist=bool(query.terms),
    )


#: The ids a batch read is asked about, as one bound parameter rather than a
#: placeholder per id, for the reason `_matching` gives for `within`: a theme may
#: hold more works than SQLite binds variables to one statement.
_AMONG: Final[str] = "(SELECT value FROM json_each(?))"


class SqliteCatalogue(TableAdapter):
    """The catalogue's own tables, mapped to its records."""

    def __init__(self, store: SqliteDurableStore) -> None:
        super().__init__(store)
        # Defined by the adapter whose search calls it rather than where the file
        # is opened, so every way of reaching this adapter can search.
        store.define_function(_FOLD, search_fold)
        store.define_function(_SURNAME, surname_fold, arity=2)

    def _among[R](
        self,
        table: str,
        column: str,
        ids: Collection[str],
        build: Callable[[Mapping[str, Any]], R],
        *,
        also: str = "",
        order_by: Sequence[OrderBy] = (),
    ) -> list[R]:
        """Every row of `table` whose `column` is one of `ids`, in one statement, built into records.

        The batch counterpart of `_get` and `_list`, for a caller answering a
        whole set of works at once. No ids is no statement. `table`, `column`,
        `also` and the order are this module's constants; the ids are bound.
        """
        if not ids:
            return []
        narrowed = f" AND {also}" if also else ""
        ordered = f" ORDER BY {ordering(order_by)}" if order_by else ""
        rows = self._store.select_rows(
            f'SELECT * FROM "{table}" WHERE "{column}" IN {_AMONG}{narrowed}{ordered}',  # noqa: S608 -- constants and one ? placeholder only
            (json.dumps(sorted(set(ids))),),
        )
        return [build(row) for row in rows]

    # -- artists --------------------------------------------------------------

    def add_artist(self, artist: Artist) -> None:
        self._add("artists", _artist_row(artist), subject=f"artist {artist.id!r}")

    def get_artist(self, artist_id: str) -> Artist | None:
        return self._get("artists", {"id": artist_id}, _artist)

    def get_artists(self, artist_ids: Collection[str]) -> Mapping[str, Artist]:
        return {artist.id: artist for artist in self._among("artists", "id", artist_ids, _artist)}

    def update_artist(self, artist: Artist) -> None:
        self._update("artists", BY_ID, _artist_row(artist), subject=f"artist {artist.id!r}")

    def list_artists(self) -> Sequence[Artist]:
        return self._list("artists", None, _BY_NAME, _artist)

    # -- artworks -------------------------------------------------------------

    def add_artwork(self, artwork: Artwork) -> None:
        self._add("artworks", _artwork_row(artwork), subject=f"artwork {artwork.id!r}")

    def get_artwork(self, artwork_id: str) -> Artwork | None:
        return self._get("artworks", {"id": artwork_id}, _artwork)

    def get_artworks(self, artwork_ids: Collection[str]) -> Mapping[str, Artwork]:
        return {artwork.id: artwork for artwork in self._among("artworks", "id", artwork_ids, _artwork)}

    def update_artwork(self, artwork: Artwork) -> None:
        self._update("artworks", BY_ID, _artwork_row(artwork), subject=f"artwork {artwork.id!r}")

    def get_work_note(self, artwork_id: str) -> WorkNote | None:
        row = self._store.fetch_one("artworks", {"id": artwork_id})
        if row is None or row["note"] is None:
            return None
        return WorkNote(text=row["note"], updated_at=require_datetime(row["note_updated_at"], "note_updated_at"))

    def set_work_note(self, artwork_id: str, note: WorkNote | None) -> None:
        # The whole row, because the upsert beneath cannot write a partial one
        # past the table's NOT NULL columns; read inside the transaction so
        # nothing written meanwhile is put back.
        with self._store.transaction():
            artwork = self.get_artwork(artwork_id)
            if artwork is None:
                raise StorageError(f"Could not note artwork {artwork_id!r}: it is not stored.", reason="it is not stored.")
            row = {
                **_artwork_row(artwork),
                "note": None if note is None else note.text,
                "note_updated_at": None if note is None else to_iso(note.updated_at),
            }
            self._update("artworks", BY_ID, row, subject=f"artwork {artwork_id!r}")

    def list_artworks(self, query: WorkQuery, *, limit: int, offset: int, order: WorkOrder = WorkOrder.TITLE) -> ArtworkPage:
        selects = _matching(query)
        # Counted first and from the same clause as the page, so "showing 20 of
        # 84" cannot describe a different 84 from the twenty beside it.
        total = int(
            self._store.select_rows(f"SELECT COUNT(*) AS total {selects.source} WHERE {selects.where}", selects.values)[0][
                "total"
            ]
        )
        rows = self._store.select_rows(
            f"SELECT a.* {selects.source} WHERE {selects.where} ORDER BY {_WORKS_ORDERS[order]} LIMIT ? OFFSET ?",
            (*selects.values, limit, offset),
        )
        return ArtworkPage(artworks=[_artwork(row) for row in rows], total=total)

    def artwork_ids_matching(self, query: WorkQuery) -> frozenset[str]:
        selects = _matching(query)
        rows = self._store.select_rows(f"SELECT a.id AS id {selects.source} WHERE {selects.where}", selects.values)
        return frozenset(row["id"] for row in rows)

    def held_artists(self) -> Sequence[tuple[Artist, int, str | None]]:
        accepted = str(ArtworkStatus.ACCEPTED)
        rows = self._store.select_rows(
            'SELECT ar.*, COUNT(a."id") AS held, '
            '(SELECT a2."id" FROM artworks a2 WHERE a2."artist_id" = ar."id" AND a2."status" = ? '
            'AND EXISTS (SELECT 1 FROM originals o WHERE o."artwork_id" = a2."id") '
            'ORDER BY coalesce(a2."accepted_at", a2."created_at"), a2.rowid LIMIT 1) AS pictured '
            'FROM artists ar JOIN artworks a ON a."artist_id" = ar."id" '
            'WHERE a."status" = ? GROUP BY ar."id" ORDER BY ar."name" COLLATE NOCASE, ar."id"',
            (accepted, accepted),
        )
        return [(_artist(row), int(row["held"]), row["pictured"]) for row in rows]

    def circulating_ids_by_qid(self) -> Mapping[str, Sequence[str]]:
        rows = self._store.select_rows(
            'SELECT a."wikidata_qid" AS qid, a."id" AS id FROM artworks a '
            'WHERE a."wikidata_qid" IS NOT NULL AND a."status" = ? ORDER BY a."created_at", a.rowid',
            (str(ArtworkStatus.ACCEPTED),),
        )
        found: dict[str, list[str]] = {}
        for row in rows:
            found.setdefault(row["qid"], []).append(row["id"])
        return found

    def circulating_without_qid(self) -> Sequence[tuple[str, str, str | None]]:
        rows = self._store.select_rows(
            'SELECT a."id" AS id, a."title" AS title, a."artist_id" AS artist_id FROM artworks a '
            'WHERE a."wikidata_qid" IS NULL AND a."status" = ? '
            'AND (a."wikidata_qid_set_by" IS NULL OR a."wikidata_qid_set_by" != ?) ORDER BY a."created_at", a.rowid',
            (str(ArtworkStatus.ACCEPTED), str(IdentitySetBy.CURATOR)),
        )
        return [(row["id"], row["title"], row["artist_id"]) for row in rows]

    def works_by_title_and_maker(self) -> Sequence[tuple[str, str, str | None, str | None]]:
        rows = self._store.select_rows(
            'SELECT a."id" AS id, a."title" AS title, r."name" AS maker, a."wikidata_qid" AS qid FROM artworks a '
            'LEFT JOIN artists r ON r."id" = a."artist_id" ORDER BY a."status" != ?, a."created_at", a."id"',
            (str(ArtworkStatus.ACCEPTED),),
        )
        return [(row["id"], row["title"], row["maker"], row["qid"]) for row in rows]

    def accepted_artwork_ids(self) -> Sequence[str]:
        # Oldest first, `rowid` breaking a tie within one clock tick, so a catch-up
        # joins works to a theme in the order they arrived.
        rows = self._store.select_rows(
            'SELECT a."id" AS id FROM artworks a WHERE a."status" = ? ORDER BY a."created_at", a.rowid',
            (str(ArtworkStatus.ACCEPTED),),
        )
        return [row["id"] for row in rows]

    # -- what a work is, and what a filter would select -----------------------

    def add_facet(self, facet: WorkFacet) -> None:
        # Named by what it claims rather than by its id, for the reason `add_wall`
        # gives: the id is a fresh uuid4 and can never collide, so the only way
        # this refuses is the (artwork_id, kind, value) uniqueness — and a refusal
        # quoting a uuid nobody has seen would name the wrong thing entirely.
        self._add("work_facets", _facet_row(facet), subject=f"facet {facet.kind}={facet.value!r} on artwork {facet.artwork_id!r}")

    def remove_facet(self, facet_id: str) -> None:
        self._store.delete("work_facets", {"id": facet_id})

    def list_facets(self, artwork_id: str) -> Sequence[WorkFacet]:
        # Unknown kinds skipped, the same way `facet_vocabulary` and
        # `count_facet_values` skip them and for the same downgrade case: a file
        # written by a later build must not make one work unreadable when it
        # already cannot make the collection unreadable. Raising here was the
        # inconsistency — and it raised `ValueError`, which is not a
        # `StorageError`, so it reached the HTTP layer as a 500 rather than as
        # the sentence a refusal owes its caller.
        rows = self._store.select_rows(
            f"SELECT f.* FROM {_FACETS} f WHERE f.artwork_id = ? "  # noqa: S608 -- constants and ? placeholders only
            f"ORDER BY f.kind, f.value COLLATE NOCASE, f.id",
            (artwork_id,),
        )
        return [_facet(row) for row in rows if _known_kind(row["kind"]) is not None]

    def list_facet_rows(self, artwork_id: str) -> Sequence[WorkFacet]:
        # Skipped for the reason `list_facets` gives.
        rows = self._list("work_facets", {"artwork_id": artwork_id}, _BY_KIND_VALUE, dict)
        return [_facet(row) for row in rows if _known_kind(row["kind"]) is not None]

    def facet_values_of(
        self, artwork_ids: Collection[str], kinds: Collection[VocabularyKind]
    ) -> Mapping[str, Sequence[tuple[VocabularyKind, str]]]:
        if not artwork_ids or not kinds:
            return {}
        # `rowid` is the order of writing, and a palette is withdrawn and written
        # again as one act, so its rows stand in the order it was read in.
        rows = self._store.select_rows(
            'SELECT "artwork_id", "kind", "value" FROM work_facets '  # noqa: S608 -- constants and ? placeholders only
            f'WHERE "artwork_id" IN {_AMONG} AND "kind" IN {_AMONG} ORDER BY rowid',
            (json.dumps(sorted(set(artwork_ids))), json.dumps(sorted(str(kind) for kind in kinds))),
        )
        named = {str(kind): kind for kind in kinds}
        found: dict[str, list[tuple[VocabularyKind, str]]] = {}
        for row in rows:
            found.setdefault(row["artwork_id"], []).append((named[row["kind"]], row["value"]))
        return found

    def facet_vocabulary(self, *, status: ArtworkStatus | None) -> Mapping[VocabularyKind, Sequence[str]]:
        selects = _matching(WorkQuery(status=status))
        rows = self._store.select_rows(
            f"SELECT f.kind AS kind, f.value AS value FROM {_FACETS} f "  # noqa: S608 -- constants and ? placeholders only
            f"WHERE 1{selects.over_works(column='f.artwork_id')} "
            f"GROUP BY f.kind, f.value ORDER BY f.kind, f.value COLLATE NOCASE",
            selects.values,
        )
        vocabulary: dict[VocabularyKind, list[str]] = {}
        for row in rows:
            # A row whose kind this build does not know is skipped rather than
            # raising: a file written by a later version is a thing a downgrade
            # meets, and one unrecognised value must not make the whole
            # collection unreadable.
            kind = _known_kind(row["kind"])
            if kind is not None:
                vocabulary.setdefault(kind, []).append(row["value"])
        return vocabulary

    def count_facet_values(self, kinds: Sequence[VocabularyKind], query: WorkQuery) -> Mapping[VocabularyKind, Mapping[str, int]]:
        if not kinds:
            return {}
        selects = _matching(query)
        placeholders = ", ".join("?" for _ in kinds)
        rows = self._store.select_rows(
            # `COUNT(*)` and not `COUNT(DISTINCT ...)`: `work_facets_once_per_work`
            # makes a second row for the same work and value impossible, and
            # `_FACETS` derives at most one artist row per work and drops any
            # stored one, so the two are the same number and the cheaper one says so.
            f"SELECT f.kind AS kind, f.value AS value, COUNT(*) AS tally FROM {_FACETS} f "  # noqa: S608 -- constants and ? placeholders only
            f"WHERE f.kind IN ({placeholders}){selects.over_works(column='f.artwork_id')} "
            f"GROUP BY f.kind, f.value",
            (*(str(kind) for kind in kinds), *selects.values),
        )
        counted: dict[VocabularyKind, dict[str, int]] = {kind: {} for kind in kinds}
        for row in rows:
            kind = _known_kind(row["kind"])
            if kind is not None:
                counted[kind][row["value"]] = int(row["tally"])
        return counted

    def topic_tallies(self, *, status: ArtworkStatus | None, qid: str | None = None) -> Sequence[TopicTally]:
        selects = _matching(WorkQuery(status=status))
        narrowed, bound = ("", ()) if qid is None else (" AND f.value_qid = ?", (qid,))
        rows = self._store.select_rows(
            # `COUNT(DISTINCT ...)` here, unlike `count_facet_values`: the
            # uniqueness is per value, and two values on one work may name one
            # item. `MIN` picks one label deterministically where two rows wrote
            # the item's name differently.
            f"SELECT f.kind AS kind, f.value_qid AS qid, MIN(f.value) AS label, COUNT(DISTINCT f.artwork_id) AS tally "  # noqa: S608 -- constants and ? placeholders only
            f"FROM {_FACETS} f WHERE f.value_qid IS NOT NULL{narrowed}{selects.over_works(column='f.artwork_id')} "
            f"GROUP BY f.kind, f.value_qid ORDER BY f.kind, label COLLATE NOCASE, f.value_qid",
            (*bound, *selects.values),
        )
        tallies: list[TopicTally] = []
        for row in rows:
            # Skipped, as everywhere a facet kind is read: a later build's kind
            # must not make the index unreadable.
            kind = _known_kind(row["kind"])
            if kind is not None:
                tallies.append(TopicTally(kind=kind, qid=row["qid"], label=row["label"], works=int(row["tally"])))
        return tallies

    def works_with_topic(self, qid: str, *, status: ArtworkStatus | None, kinds: Sequence[VocabularyKind]) -> Sequence[str]:
        if not kinds:
            return []
        selects = _matching(WorkQuery(status=status))
        placeholders = ", ".join("?" for _ in kinds)
        rows = self._store.select_rows(
            f"SELECT a.id AS id {selects.source} WHERE {selects.where} "  # noqa: S608 -- constants and ? placeholders only
            f"AND a.id IN (SELECT f.artwork_id FROM {_FACETS} f WHERE f.value_qid = ? AND f.kind IN ({placeholders})) "
            f"ORDER BY {_WORKS_ORDERS[WorkOrder.TITLE]}",
            (*selects.values, qid, *(str(kind) for kind in kinds)),
        )
        return [row["id"] for row in rows]

    # -- sources --------------------------------------------------------------

    def add_source(self, source: Source) -> None:
        self._add("sources", _source_row(source), subject=f"source {source.id!r}")

    def get_source(self, source_id: str) -> Source | None:
        return self._get("sources", {"id": source_id}, _source)

    def update_source(self, source: Source) -> None:
        self._update("sources", BY_ID, _source_row(source), subject=f"source {source.id!r}")

    def list_sources(self, artwork_id: str) -> Sequence[Source]:
        return self._list("sources", {"artwork_id": artwork_id}, _BY_PRIMARY, _source)

    # -- originals ------------------------------------------------------------

    def add_original(self, original: Original) -> None:
        self._add("originals", _original_row(original), subject=f"original for artwork {original.artwork_id!r}")

    def get_original(self, artwork_id: str) -> Original | None:
        # Addressed by the work rather than by its own id: one work holds at most
        # one original, and every caller arrives holding the work.
        rows = self._store.scan("originals", {"artwork_id": artwork_id})
        return _original(rows[0]) if rows else None

    def get_originals(self, artwork_ids: Collection[str]) -> Mapping[str, Original]:
        return {original.artwork_id: original for original in self._among("originals", "artwork_id", artwork_ids, _original)}

    def update_original(self, original: Original) -> None:
        self._update("originals", BY_ID, _original_row(original), subject=f"original for artwork {original.artwork_id!r}")

    def get_replaced_original(self, artwork_id: str) -> ReplacedOriginal | None:
        return self._get("replaced_originals", {"artwork_id": artwork_id}, _replaced)

    def set_replaced_original(self, replaced: ReplacedOriginal) -> None:
        # `update`: a work keeps one, and the next replacement is what drops it.
        self._store.upsert("replaced_originals", _replaced_row(replaced), pk=_BY_ARTWORK, on_conflict="update")

    def original_sizes(self) -> Mapping[str, tuple[int, int]]:
        rows = self._store.select_rows('SELECT o."artwork_id" AS id, o."width" AS width, o."height" AS height FROM originals o')
        return {row["id"]: (int(row["width"]), int(row["height"])) for row in rows}

    # -- renditions -----------------------------------------------------------

    def add_rendition(self, rendition: Rendition) -> None:
        self._add("renditions", _rendition_row(rendition), subject=f"rendition {rendition.id!r}")

    def update_rendition(self, rendition: Rendition) -> None:
        self._update("renditions", BY_ID, _rendition_row(rendition), subject=f"rendition {rendition.id!r}")

    def list_renditions(self, artwork_id: str) -> Sequence[Rendition]:
        return self._list("renditions", {"artwork_id": artwork_id}, _BY_GEOMETRY, _rendition)

    def list_renditions_of(self, artwork_ids: Collection[str]) -> Mapping[str, Sequence[Rendition]]:
        grouped: dict[str, list[Rendition]] = {}
        for rendition in self._among("renditions", "artwork_id", artwork_ids, _rendition, order_by=_BY_GEOMETRY):
            grouped.setdefault(rendition.artwork_id, []).append(rendition)
        return grouped

    def find_renditions_by_content(self, content_sha256: str) -> Sequence[Rendition]:
        return self._list("renditions", {"content_sha256": content_sha256}, _BY_GEOMETRY, _rendition)

    # -- mat colours ----------------------------------------------------------

    def add_mat_color(self, mat_color: MatColor) -> None:
        self._add("mat_colors", _mat_color_row(mat_color), subject=f"mat colour {mat_color.id!r}")

    def update_mat_color(self, mat_color: MatColor) -> None:
        self._update("mat_colors", BY_ID, _mat_color_row(mat_color), subject=f"mat colour {mat_color.id!r}")

    def list_mat_colors(self, artwork_id: str) -> Sequence[MatColor]:
        return self._list("mat_colors", {"artwork_id": artwork_id}, _BY_RECENCY, _mat_color)

    def current_mat_colors(self, artwork_ids: Collection[str]) -> Mapping[str, MatColor]:
        current: dict[str, MatColor] = {}
        for mat_color in self._among(
            "mat_colors", "artwork_id", artwork_ids, _mat_color, also='"is_current" = 1', order_by=_BY_RECENCY
        ):
            current.setdefault(mat_color.artwork_id, mat_color)
        return current

    # -- the acquisition queue ------------------------------------------------

    def works_to_acquire(self) -> Sequence[WorkToAcquire]:
        # Oldest acceptance first, so a backlog is worked in the order it was
        # asked for. `accepted_at` is null on rows written before it existed,
        # which then fall back to when the work was catalogued; `rowid` breaks a
        # tie within one clock tick.
        rows = self._store.select_rows(
            'SELECT a."id" AS work_id, a."wikidata_qid" AS work_qid, o."id" IS NOT NULL AS held, q."artwork_id" AS queued_id, '
            'q."failures", q."next_try_at", q."detail", q."source_id", '
            'q."outcome", q."plugin", q."settled_qid", q."failed_at", q."failure_kind", q."better_only" '
            "FROM artworks a "
            'LEFT JOIN originals o ON o."artwork_id" = a."id" '
            'LEFT JOIN acquisition_queue q ON q."artwork_id" = a."id" '
            'WHERE a."status" = ? AND (o."id" IS NULL OR q."artwork_id" IS NOT NULL) '
            'ORDER BY coalesce(a."accepted_at", a."created_at"), a.rowid',
            (str(ArtworkStatus.ACCEPTED),),
        )
        return [
            WorkToAcquire(
                artwork_id=row["work_id"],
                holds_original=bool(row["held"]),
                queued=None if row["queued_id"] is None else _queued({**row, "artwork_id": row["queued_id"]}),
                wikidata_qid=row["work_qid"],
            )
            for row in rows
        ]

    def files_of_accepted_works(self, rule: str) -> Sequence[HeldFiles]:
        # The master by the same test `works_owing_a_presentation_master` makes:
        # recorded from the Original held now, by `rule`. A work with none is
        # that read's to owe; this one says only which files rows name.
        rows = self._store.select_rows(
            'SELECT a."id" AS work_id, o."relative_path" AS original_path, '
            'r."relative_path" AS master_path FROM artworks a JOIN originals o ON o."artwork_id" = a."id" '
            'LEFT JOIN renditions r ON r."artwork_id" = a."id" AND r."kind" = ? '
            'AND r."source_content_hash" = o."content_hash" AND r."layout" = ? '
            'WHERE a."status" = ? ORDER BY coalesce(a."accepted_at", a."created_at"), a.rowid',
            (str(RenditionKind.PRESENTATION_MASTER), rule, str(ArtworkStatus.ACCEPTED)),
        )
        return [
            HeldFiles(
                artwork_id=row["work_id"],
                original_path=row["original_path"],
                master_path=row["master_path"],
            )
            for row in rows
        ]

    def sources_of_accepted_works(self) -> Sequence[SourceOfAnAcceptedWork]:
        rows = self._store.select_rows(
            'SELECT s."id" AS source_id, s."artwork_id", '
            'coalesce(o."source_id" = s."id" AND o."fetch_status" = ?, 0) AS partial '
            "FROM sources s "
            'JOIN artworks a ON a."id" = s."artwork_id" '
            'LEFT JOIN originals o ON o."artwork_id" = a."id" '
            'WHERE a."status" = ?',
            (str(FetchStatus.PARTIAL_TILES), str(ArtworkStatus.ACCEPTED)),
        )
        return [
            SourceOfAnAcceptedWork(source_id=row["source_id"], artwork_id=row["artwork_id"], holds_partial=bool(row["partial"]))
            for row in rows
        ]

    def works_owing_a_presentation_master(self, rule: str) -> Sequence[str]:
        # Recorded from the Original held now, which is what `is_current` means
        # for every Rendition, and by the rule masters are made by now: a master
        # made from a replaced Original, or the old way, is owed again, as a
        # missing one is.
        rows = self._store.select_rows(
            'SELECT a."id" AS work_id FROM artworks a JOIN originals o ON o."artwork_id" = a."id" WHERE a."status" = ? '
            'AND NOT EXISTS (SELECT 1 FROM renditions r WHERE r."artwork_id" = a."id" AND r."kind" = ? '
            'AND r."source_content_hash" = o."content_hash" AND r."layout" = ?) '
            'ORDER BY coalesce(a."accepted_at", a."created_at"), a.rowid',
            (str(ArtworkStatus.ACCEPTED), str(RenditionKind.PRESENTATION_MASTER), rule),
        )
        return [row["work_id"] for row in rows]

    def works_owing_a_palette(self, rule: str) -> Sequence[str]:
        # Any master will do: a palette is read from the master preparation makes,
        # and preparation reads it again whenever it makes a new one, so a work
        # whose master is owed is owed its palette by the same preparation.
        rows = self._store.select_rows(
            'SELECT a."id" AS work_id FROM artworks a WHERE a."status" = ? '
            'AND EXISTS (SELECT 1 FROM renditions r WHERE r."artwork_id" = a."id" AND r."kind" = ?) '
            'AND NOT EXISTS (SELECT 1 FROM work_facets f WHERE f."artwork_id" = a."id" AND f."kind" = ? '
            'AND f."derivation" = ? AND f."source_note" = ?) '
            'ORDER BY coalesce(a."accepted_at", a."created_at"), a.rowid',
            (
                str(ArtworkStatus.ACCEPTED),
                str(RenditionKind.PRESENTATION_MASTER),
                str(VocabularyKind.PALETTE),
                str(FacetDerivation.INFERRED),
                rule,
            ),
        )
        return [row["work_id"] for row in rows]

    def current_mats_of_works_with_a_master(self) -> Sequence[tuple[str, str | None]]:
        rows = self._store.select_rows(
            'SELECT a."id" AS work_id, m."hex_rgb" AS hex_rgb FROM artworks a '
            'LEFT JOIN mat_colors m ON m."artwork_id" = a."id" AND m."is_current" = 1 '
            'WHERE a."status" = ? '
            'AND EXISTS (SELECT 1 FROM renditions r WHERE r."artwork_id" = a."id" AND r."kind" = ?) '
            'ORDER BY coalesce(a."accepted_at", a."created_at"), a.rowid',
            (str(ArtworkStatus.ACCEPTED), str(RenditionKind.PRESENTATION_MASTER)),
        )
        return [(row["work_id"], row["hex_rgb"]) for row in rows]

    def get_queued_acquisition(self, artwork_id: str) -> QueuedAcquisition | None:
        return self._get("acquisition_queue", {"artwork_id": artwork_id}, _queued)

    def set_queued_acquisition(self, entry: QueuedAcquisition) -> None:
        # `update` rather than `raise`: the row is the queue's working memory of
        # one work, rewritten after every attempt, and there is no "add" that a
        # second write could be a mistaken repeat of.
        self._store.upsert("acquisition_queue", _queued_row(entry), pk=_BY_ARTWORK, on_conflict="update")

    def remove_queued_acquisition(self, artwork_id: str) -> None:
        self._delete("acquisition_queue", {"artwork_id": artwork_id})

    # -- what was asked to fill empty facts -----------------------------------

    def get_fact_lookup(self, subject_id: str) -> FactLookup | None:
        return self._get("fact_lookups", {"subject_id": subject_id}, _fact_lookup)

    def set_fact_lookup(self, lookup: FactLookup) -> None:
        self._store.upsert(
            "fact_lookups",
            {
                "subject_id": lookup.subject_id,
                "looked_at": to_iso(lookup.looked_at),
                "wikidata_qid": lookup.wikidata_qid,
                "sources": json.dumps(sorted(lookup.sources)),
                "had": json.dumps(sorted(lookup.had)),
                "from_item": json.dumps(dict(lookup.from_item), sort_keys=True),
            },
            pk=("subject_id",),
            on_conflict="update",
        )

    # -- themes ---------------------------------------------------------------

    def add_theme(self, theme: Theme) -> None:
        self._add("themes", _theme_row(theme), subject=f"theme {theme.id!r}")

    def get_theme(self, theme_id: str) -> Theme | None:
        return self._get("themes", {"id": theme_id}, _theme)

    def update_theme(self, theme: Theme) -> None:
        self._update("themes", BY_ID, _theme_row(theme), subject=f"theme {theme.id!r}")

    def list_themes(self) -> Sequence[Theme]:
        return self._list("themes", None, _BY_NAME, _theme)

    def remove_theme(self, theme_id: str) -> None:
        self._store.delete("themes", {"id": theme_id})

    # -- theme membership -----------------------------------------------------

    def add_membership(self, membership: ThemeMembership) -> None:
        self._add(
            "theme_memberships",
            _membership_row(membership),
            subject=f"artwork {membership.artwork_id!r} in theme {membership.theme_id!r}",
            key=_MEMBERSHIP_KEY,
        )

    def get_membership(self, theme_id: str, artwork_id: str) -> ThemeMembership | None:
        return self._get("theme_memberships", {"theme_id": theme_id, "artwork_id": artwork_id}, _membership)

    def update_membership(self, membership: ThemeMembership) -> None:
        self._update(
            "theme_memberships",
            _MEMBERSHIP_KEY,
            _membership_row(membership),
            subject=f"artwork {membership.artwork_id!r} in theme {membership.theme_id!r}",
        )

    def remove_membership(self, theme_id: str, artwork_id: str) -> None:
        self._store.delete("theme_memberships", {"theme_id": theme_id, "artwork_id": artwork_id})

    def list_memberships(self, theme_id: str) -> Sequence[ThemeMembership]:
        return self._list("theme_memberships", {"theme_id": theme_id}, _BY_POSITION, _membership)

    def is_arranged(self, theme_id: str) -> bool:
        # The order the rows were written in, which is the order the works joined
        # in: a move updates its row where it is, and `VACUUM` keeps their order.
        # Not `added_at`, which every work of one bulk add shares. An unplaced row
        # stands nowhere in particular, so it says nothing either way.
        rows = self._store.select_rows(
            "SELECT position FROM theme_memberships WHERE theme_id = ? AND position IS NOT NULL ORDER BY rowid", (theme_id,)
        )
        places = [row["position"] for row in rows]
        return places != sorted(places)

    # -- the default theme ----------------------------------------------------

    def get_default_theme(self) -> Theme | None:
        marked = self._list("themes", {"is_default": 1}, _BY_NAME, _theme)
        return marked[0] if marked else None

    def mark_default_theme(self, theme_id: str) -> None:
        # Cleared before set, in one transaction: the partial unique index
        # refuses a second mark, so setting first would be refused, and a clear
        # without its set would leave no default that anybody chose.
        with self._store.transaction():
            for theme in self._list("themes", {"is_default": 1}, _BY_NAME, _theme):
                if theme.id != theme_id:
                    self._update("themes", BY_ID, {**_theme_row(theme), "is_default": 0}, subject=f"theme {theme.id!r}")
            chosen = self.get_theme(theme_id)
            if chosen is None:
                reason = "it is not stored."
                raise StorageError(f"Could not mark theme {theme_id!r} the default: {reason}", reason=reason)
            self._update("themes", BY_ID, {**_theme_row(chosen), "is_default": 1}, subject=f"theme {theme_id!r}")

    def record_offer(self, artwork_id: str, offered_at: datetime) -> None:
        self._add(
            "default_theme_offers",
            {"artwork_id": artwork_id, "offered_at": to_iso(offered_at)},
            subject=f"the default theme's offer of artwork {artwork_id!r}",
            key=("artwork_id",),
        )

    def record_removal(self, theme_id: str, artwork_id: str, removed_at: datetime) -> None:
        # `update`: a work put back by hand and taken out again was removed when it last was.
        self._store.upsert(
            "theme_removals",
            {"theme_id": theme_id, "artwork_id": artwork_id, "removed_at": to_iso(removed_at)},
            pk=("theme_id", "artwork_id"),
            on_conflict="update",
        )

    def removed_work_ids(self, theme_id: str) -> set[str]:
        rows = self._store.select_rows("SELECT artwork_id FROM theme_removals WHERE theme_id = ?", (theme_id,))
        return {row["artwork_id"] for row in rows}

    def offered_work_ids(self) -> set[str]:
        return {row["artwork_id"] for row in self._store.scan("default_theme_offers")}

    # -- reported screens -----------------------------------------------------

    def record_screen(self, display_id: str, width_px: int, height_px: int, reported_at: datetime) -> None:
        self._store.upsert(
            "reported_screens",
            {"display_id": display_id, "width_px": width_px, "height_px": height_px, "last_reported_at": to_iso(reported_at)},
            pk=("display_id", "width_px", "height_px"),
        )

    def reported_screens(self, display_id: str) -> Sequence[tuple[int, int, datetime]]:
        return [
            (row["width_px"], row["height_px"], require_datetime(row["last_reported_at"], "last_reported_at"))
            for row in self._store.scan("reported_screens", {"display_id": display_id})
        ]

    def forget_screen(self, display_id: str, width_px: int, height_px: int) -> None:
        self._store.delete("reported_screens", {"display_id": display_id, "width_px": width_px, "height_px": height_px})

    # -- what each wall has shown ---------------------------------------------

    def save_showing(self, showing: Showing) -> None:
        self._store.upsert("showings", _showing_row(showing), pk=("wall_id", "started_at"))

    def latest_showing(self, wall_id: str) -> Showing | None:
        # `started_at` is stored as UTC ISO text (`to_iso`), whose order is the
        # order of the instants, so the latest start is the largest string.
        rows = self._store.select_rows(
            "SELECT * FROM showings WHERE wall_id = ? ORDER BY started_at DESC LIMIT 1",
            (wall_id,),
        )
        return _showing(rows[0]) if rows else None

    def last_shown_by_work(self) -> Mapping[str, datetime]:
        rows = self._store.select_rows("SELECT work_id, MAX(last_seen_at) AS last_seen_at FROM showings GROUP BY work_id", ())
        return {row["work_id"]: require_datetime(row["last_seen_at"], "last_seen_at") for row in rows}

    def last_shown_before(self, moment: datetime) -> Mapping[str, datetime]:
        rows = self._store.select_rows(
            "SELECT work_id, MAX(MIN(last_seen_at, ?)) AS last_seen_at FROM showings WHERE started_at < ? GROUP BY work_id",
            (to_iso(moment), to_iso(moment)),
        )
        return {row["work_id"]: require_datetime(row["last_seen_at"], "last_seen_at") for row in rows}

    def hangings_of(self, work_id: str) -> Sequence[WallHangings]:
        rows = self._store.select_rows(
            "SELECT wall_id, COUNT(*) AS times, MIN(started_at) AS first_at, MAX(last_seen_at) AS last_at "
            "FROM showings WHERE work_id = ? GROUP BY wall_id ORDER BY times DESC, last_at DESC, wall_id",
            (work_id,),
        )
        return [
            WallHangings(
                wall_id=row["wall_id"],
                times=int(row["times"]),
                first_at=require_datetime(row["first_at"], "first_at"),
                last_at=require_datetime(row["last_at"], "last_at"),
            )
            for row in rows
        ]

    def first_showing_at(self) -> datetime | None:
        rows = self._store.select_rows("SELECT MIN(started_at) AS first_at FROM showings", ())
        return None if rows[0]["first_at"] is None else require_datetime(rows[0]["first_at"], "first_at")

    # -- walls ----------------------------------------------------------------

    def add_wall(self, wall: Wall) -> None:
        # Named rather than identified, unlike every neighbour here. The id is a
        # fresh uuid4 and can never be the thing already stored, so the only way
        # this insert refuses is the UNIQUE on `name` — and "could not store wall
        # '<uuid>'" would report a collision on a value nobody has ever seen, to
        # a curator who typed a room's name. The refusal has to name what
        # collided.
        self._add("walls", _wall_row(wall), subject=f"wall {wall.name!r}")

    def get_wall(self, wall_id: str) -> Wall | None:
        return self._get("walls", {"id": wall_id}, _wall)

    def list_walls(self) -> Sequence[Wall]:
        return self._list("walls", None, _BY_NAME, _wall)

    def update_wall(self, wall: Wall) -> None:
        self._update("walls", BY_ID, _wall_row(wall), subject=f"wall {wall.name!r}")

    def remove_wall(self, wall_id: str) -> None:
        self._store.delete("walls", {"id": wall_id})

    # -- clients --------------------------------------------------------------

    def add_client(self, client: Client) -> None:
        # Named rather than identified, for the reason `add_wall` gives.
        self._add("clients", _client_row(client), subject=f"client {client.name!r}")

    def get_client(self, client_id: str) -> Client | None:
        return self._get("clients", {"id": client_id}, _client)

    def update_client(self, client: Client) -> None:
        self._update("clients", BY_ID, _client_row(client), subject=f"client {client.name!r}")

    def list_clients(self) -> Sequence[Client]:
        return self._list("clients", None, _BY_NAME, _client)

    def remove_client(self, client_id: str) -> None:
        self._store.delete("clients", {"id": client_id})

    # -- displays -------------------------------------------------------------

    def add_display(self, display: Display) -> None:
        self._add("displays", _display_row(display), subject=f"display {display.identity!r}")

    def get_display(self, display_id: str) -> Display | None:
        return self._get("displays", {"id": display_id}, _display)

    def update_display(self, display: Display) -> None:
        self._update("displays", BY_ID, _display_row(display), subject=f"display {display.identity!r}")

    def list_displays(self) -> Sequence[Display]:
        return self._list("displays", None, _BY_OUTPUT, _display)

    def remove_display(self, display_id: str) -> None:
        self._store.delete("displays", {"id": display_id})

    # -- label outputs --------------------------------------------------------

    def add_label_output(self, label: LabelOutput) -> None:
        self._add("label_outputs", _label_output_row(label), subject=f"label output {label.output!r}")

    def get_label_output(self, label_id: str) -> LabelOutput | None:
        return self._get("label_outputs", {"id": label_id}, _label_output)

    def update_label_output(self, label: LabelOutput) -> None:
        self._update("label_outputs", BY_ID, _label_output_row(label), subject=f"label output {label.output!r}")

    def list_label_outputs(self) -> Sequence[LabelOutput]:
        return self._list("label_outputs", None, _BY_OUTPUT, _label_output)

    def remove_label_output(self, label_id: str) -> None:
        self._store.delete("label_outputs", {"id": label_id})

    # -- what is hanging ------------------------------------------------------

    def get_assignment(self, wall_id: str) -> ThemeAssignment | None:
        return self._get("theme_assignments", {"wall_id": wall_id}, _assignment)

    def set_assignment(self, assignment: ThemeAssignment) -> None:
        # `update` rather than `raise`, because hanging a theme on a wall that
        # already holds one replaces it. That is the whole operation — there is
        # no take-down-then-hang pair a reader could be caught between.
        self._store.upsert("theme_assignments", _assignment_row(assignment), pk=_BY_WALL, on_conflict="update")

    def remove_assignment(self, wall_id: str) -> None:
        self._store.delete("theme_assignments", {"wall_id": wall_id})

    def list_assignments(self) -> Sequence[ThemeAssignment]:
        return self._list("theme_assignments", None, _BY_WALL_ID, _assignment)

    # -- the work last asked for by name on a wall ----------------------------

    def get_asked_work(self, wall_id: str) -> AskedWork | None:
        return self._get("asked_works", {"wall_id": wall_id}, _asked_work)

    def set_asked_work(self, asked: AskedWork) -> None:
        row = {"wall_id": asked.wall_id, "work_id": asked.work_id}
        self._store.upsert("asked_works", row, pk=_BY_WALL, on_conflict="update")

    def remove_asked_work(self, wall_id: str) -> None:
        self._store.delete("asked_works", {"wall_id": wall_id})

    # -- works kept off every wall --------------------------------------------

    def add_exclusion(self, exclusion: WorkExclusion) -> None:
        self._add(
            "work_exclusions",
            {"artwork_id": exclusion.artwork_id, "excluded_at": to_iso(exclusion.excluded_at)},
            subject=f"the exclusion of artwork {exclusion.artwork_id!r}",
            key=_BY_ARTWORK,
        )

    def remove_exclusion(self, artwork_id: str) -> None:
        self._delete("work_exclusions", {"artwork_id": artwork_id})

    def list_exclusions(self) -> Sequence[WorkExclusion]:
        return self._list("work_exclusions", None, _BY_EXCLUDED, _exclusion)

    # -- scenes ---------------------------------------------------------------

    def add_scene(self, scene: Scene) -> None:
        self._add("scenes", _scene_row(scene), subject=f"scene {scene.id!r}")

    def get_scene(self, scene_id: str) -> Scene | None:
        return self._get("scenes", {"id": scene_id}, _scene)

    def update_scene(self, scene: Scene) -> None:
        self._update("scenes", ("id",), _scene_row(scene), subject=f"scene {scene.id!r}")

    def list_scenes(self, status: SceneStatus | None = None) -> Sequence[Scene]:
        return self._list("scenes", None if status is None else {"status": str(status)}, _BY_CREATED, _scene)

    def remove_scene(self, scene_id: str) -> None:
        self._delete("scenes", {"id": scene_id})

    def set_pin(self, pin: ScenePin) -> None:
        self._store.upsert(
            "scene_pins",
            {"scene_id": pin.scene_id, "wall_id": pin.wall_id, "work_id": pin.work_id},
            pk=_PIN_KEY,
        )

    def remove_pin(self, scene_id: str, wall_id: str) -> None:
        self._delete("scene_pins", {"scene_id": scene_id, "wall_id": wall_id})

    def list_pins(self, scene_id: str) -> Sequence[ScenePin]:
        return self._list("scene_pins", {"scene_id": scene_id}, _BY_SCENE_WALL, _pin)

    # -- the history ----------------------------------------------------------

    def add_event(self, event: HistoryEvent) -> None:
        self._add("history_events", _event_row(event), subject=f"the {event.kind} event {event.id!r}")

    def list_events(
        self,
        *,
        kinds: Sequence[EventKind] = (),
        wall_id: str | None = None,
        work_id: str | None = None,
        limit: int,
        offset: int,
    ) -> EventPage:
        clauses: list[str] = []
        values: list[Any] = []
        if kinds:
            clauses.append(f"kind IN ({', '.join('?' for _ in kinds)})")
            values.extend(str(kind) for kind in kinds)
        if wall_id is not None:
            clauses.append("wall_id = ?")
            values.append(wall_id)
        if work_id is not None:
            clauses.append("work_id = ?")
            values.append(work_id)
        where = " AND ".join(clauses) if clauses else "1"
        # Counted from the same clause as the page, so the total describes the
        # rows beside it. `rowid` breaks a tie between two acts in one clock tick
        # in the order they were written.
        counted = f"SELECT COUNT(*) AS total FROM history_events WHERE {where}"  # noqa: S608 -- constants and ? placeholders only
        total = int(self._store.select_rows(counted, values)[0]["total"])
        rows = self._store.select_rows(
            f"SELECT * FROM history_events WHERE {where} ORDER BY occurred_at DESC, rowid DESC LIMIT ? OFFSET ?",  # noqa: S608 -- constants and ? placeholders only
            (*values, limit, offset),
        )
        return EventPage(events=[_event(row) for row in rows], total=total)


# -- record to row ------------------------------------------------------------


def _showing_row(showing: Showing) -> dict[str, Any]:
    return {
        "wall_id": showing.wall_id,
        "started_at": to_iso(showing.started_at),
        "work_id": showing.work_id,
        "last_seen_at": to_iso(showing.last_seen_at),
        "ended_at": to_iso(showing.ended_at),
    }


def _showing(row: Mapping[str, Any]) -> Showing:
    return Showing(
        wall_id=row["wall_id"],
        work_id=row["work_id"],
        started_at=require_datetime(row["started_at"], "started_at"),
        last_seen_at=require_datetime(row["last_seen_at"], "last_seen_at"),
        ended_at=from_iso(row["ended_at"]),
    )


def _artist_row(artist: Artist) -> dict[str, Any]:
    return {
        "id": artist.id,
        "name": artist.name,
        "nationality": artist.nationality,
        "born": artist.born,
        "died": artist.died,
        "lifespan_text": artist.lifespan_text,
        "biography": artist.biography,
        "family_name": artist.family_name,
        "given_name": artist.given_name,
        "display_nationality": artist.display_nationality,
        "wikidata_qid": artist.wikidata_qid,
        "wikidata_qid_set_by": None if artist.wikidata_qid_set_by is None else str(artist.wikidata_qid_set_by),
    }


def _artwork_row(artwork: Artwork) -> dict[str, Any]:
    return {
        "id": artwork.id,
        "title": artwork.title,
        "artist_id": artwork.artist_id,
        "date_created": artwork.date_created,
        "medium": artwork.medium,
        "dimensions": artwork.dimensions,
        "description": artwork.description,
        "rights": artwork.rights,
        "status": str(artwork.status),
        "accepted_at": to_iso(artwork.accepted_at),
        "created_at": to_iso(artwork.created_at),
        "commentary": artwork.commentary,
        "wikidata_qid": artwork.wikidata_qid,
        "wikidata_qid_set_by": None if artwork.wikidata_qid_set_by is None else str(artwork.wikidata_qid_set_by),
        "description_source": None if artwork.description_credit is None else artwork.description_credit.source,
        "description_url": None if artwork.description_credit is None else artwork.description_credit.url,
        "description_licence": None if artwork.description_credit is None else artwork.description_credit.licence,
    }


def _facet_row(facet: WorkFacet) -> dict[str, Any]:
    return {
        "id": facet.id,
        "artwork_id": facet.artwork_id,
        "kind": str(facet.kind),
        "value": facet.value,
        "derivation": str(facet.derivation),
        "source_note": facet.source_note,
        "created_at": to_iso(facet.created_at),
        "value_qid": facet.value_qid,
    }


def _source_row(source: Source) -> dict[str, Any]:
    return {
        "id": source.id,
        "artwork_id": source.artwork_id,
        "url": source.url,
        "provider": source.provider,
        "source_class": str(source.source_class),
        "acquisition_method": str(source.acquisition_method),
        "rights_status": str(source.rights_status),
        "is_primary": int(source.is_primary),
        "confidence": source.confidence,
        "selection_rationale": source.selection_rationale,
        "last_fetch_status": None if source.last_fetch_status is None else str(source.last_fetch_status),
        "last_fetched_at": to_iso(source.last_fetched_at),
        "last_fetch_outcome": None if source.last_fetch_outcome is None else str(source.last_fetch_outcome),
    }


def _original_row(original: Original) -> dict[str, Any]:
    return {
        "id": original.id,
        "artwork_id": original.artwork_id,
        "source_id": original.source_id,
        "relative_path": original.relative_path,
        "width": original.width,
        "height": original.height,
        "byte_size": original.byte_size,
        "content_hash": original.content_hash,
        "fetch_status": None if original.fetch_status is None else original.fetch_status.value,
    }


def _replaced_row(replaced: ReplacedOriginal) -> dict[str, Any]:
    return {
        "artwork_id": replaced.artwork_id,
        "source_id": replaced.source_id,
        "relative_path": replaced.relative_path,
        "width": replaced.width,
        "height": replaced.height,
        "byte_size": replaced.byte_size,
        "content_hash": replaced.content_hash,
        "fetch_status": None if replaced.fetch_status is None else replaced.fetch_status.value,
        "replaced_at": to_iso(replaced.replaced_at),
    }


def _queued_row(entry: QueuedAcquisition) -> dict[str, Any]:
    return {
        "artwork_id": entry.artwork_id,
        "failures": entry.failures,
        "next_try_at": to_iso(entry.next_try_at),
        "detail": entry.detail,
        "source_id": entry.source_id,
        "outcome": None if entry.outcome is None else str(entry.outcome),
        "plugin": entry.plugin,
        "settled_qid": entry.settled_qid,
        "failed_at": to_iso(entry.failed_at),
        "failure_kind": None if entry.failure_kind is None else str(entry.failure_kind),
        "better_only": int(entry.better_only),
    }


def _rendition_row(rendition: Rendition) -> dict[str, Any]:
    return {
        "id": rendition.id,
        "artwork_id": rendition.artwork_id,
        "kind": str(rendition.kind),
        "target_width": rendition.target_width,
        "target_height": rendition.target_height,
        "relative_path": rendition.relative_path,
        "source_content_hash": rendition.source_content_hash,
        "generated_at": to_iso(rendition.generated_at),
        "content_sha256": rendition.content_sha256,
        "byte_size": rendition.byte_size,
        "layout": rendition.layout,
    }


def _mat_color_row(mat_color: MatColor) -> dict[str, Any]:
    return {
        "id": mat_color.id,
        "artwork_id": mat_color.artwork_id,
        "hex_rgb": mat_color.hex_rgb,
        "method": str(mat_color.method),
        "is_current": int(mat_color.is_current),
        "lab_l": mat_color.lab_l,
        "lab_a": mat_color.lab_a,
        "lab_b": mat_color.lab_b,
        "reason": mat_color.reason,
        "model_id": mat_color.model_id,
        "chosen_at": to_iso(mat_color.chosen_at),
    }


def _theme_row(theme: Theme) -> dict[str, Any]:
    return {
        "id": theme.id,
        "name": theme.name,
        "description": theme.description,
        "created_at": to_iso(theme.created_at),
        # `is_default` is not written from the record: only `mark_default_theme`
        # writes it, so saving a theme leaves the mark where it is.
        "is_hidden": int(theme.hidden),
        "cover_work_id": theme.cover_work_id,
        "arranged_by": None if theme.arranged_by is None else theme.arranged_by.value,
        "holds_all": int(theme.holds_all),
    }


def _membership_row(membership: ThemeMembership) -> dict[str, Any]:
    return {
        "theme_id": membership.theme_id,
        "artwork_id": membership.artwork_id,
        "position": membership.position,
        "added_at": to_iso(membership.added_at),
        "placed_in": membership.placed_in,
    }


def _client_row(client: Client) -> dict[str, Any]:
    return {
        "id": client.id,
        "name": client.name,
        "created_at": to_iso(client.created_at),
        "token_verifier": client.token_verifier,
        "token_issued_at": to_iso(client.token_issued_at),
    }


def _wall_row(wall: Wall) -> dict[str, Any]:
    return {
        "id": wall.id,
        "name": wall.name,
        "created_at": to_iso(wall.created_at),
        "display_id": wall.display_id,
        "mat_mode": wall.mat_mode,
        "rotation_interval_seconds": wall.rotation_interval_seconds,
        # None survives as null — "the deployment default" — where int(None)
        # would raise and bool(None) would silently write a decision the curator
        # never made.
        "shuffle": None if wall.shuffle is None else int(wall.shuffle),
        "min_aspect_ratio": wall.min_aspect_ratio,
        "max_aspect_ratio": wall.max_aspect_ratio,
        "dark_from": wall.dark_from,
        "dark_until": wall.dark_until,
    }


def _display_row(display: Display) -> dict[str, Any]:
    return {
        "id": display.id,
        "identity": display.identity,
        "client_id": display.client_id,
        "output": display.output,
        "kind": display.kind,
        "first_seen": to_iso(display.first_seen),
    }


def _label_output_row(label: LabelOutput) -> dict[str, Any]:
    return {"id": label.id, "client_id": label.client_id, "output": label.output, "wall_id": label.wall_id}


def _assignment_row(assignment: ThemeAssignment) -> dict[str, Any]:
    return {
        "wall_id": assignment.wall_id,
        "theme_id": assignment.theme_id,
        "assigned_at": to_iso(assignment.assigned_at),
    }


def _artist(row: Mapping[str, Any]) -> Artist:
    return Artist(
        id=row["id"],
        name=row["name"],
        nationality=row["nationality"],
        born=row["born"],
        died=row["died"],
        lifespan_text=row["lifespan_text"],
        biography=row["biography"],
        family_name=row["family_name"],
        given_name=row["given_name"],
        display_nationality=row["display_nationality"],
        wikidata_qid=row["wikidata_qid"],
        wikidata_qid_set_by=_set_by(row["wikidata_qid_set_by"]),
    )


def _artwork(row: Mapping[str, Any]) -> Artwork:
    return Artwork(
        id=row["id"],
        title=row["title"],
        created_at=require_datetime(row["created_at"], "created_at"),
        status=ArtworkStatus(row["status"]),
        artist_id=row["artist_id"],
        date_created=row["date_created"],
        medium=row["medium"],
        dimensions=row["dimensions"],
        description=row["description"],
        rights=row["rights"],
        accepted_at=from_iso(row["accepted_at"]),
        commentary=row["commentary"],
        wikidata_qid=row["wikidata_qid"],
        wikidata_qid_set_by=_set_by(row["wikidata_qid_set_by"]),
        description_credit=(
            None
            if row["description_source"] is None
            else TextCredit(source=row["description_source"], url=row["description_url"], licence=row["description_licence"])
        ),
    )


def _fact_lookup(row: Mapping[str, Any]) -> FactLookup:
    return FactLookup(
        subject_id=row["subject_id"],
        looked_at=require_datetime(row["looked_at"], "looked_at"),
        wikidata_qid=row["wikidata_qid"],
        sources=frozenset(json.loads(row["sources"] or "[]")),
        had=frozenset(json.loads(row["had"])),
        from_item=json.loads(row["from_item"] or "{}"),
    )


def _set_by(value: str | None) -> IdentitySetBy | None:
    return None if value is None else IdentitySetBy(value)


def _facet(row: Mapping[str, Any]) -> WorkFacet:
    return WorkFacet(
        id=row["id"],
        artwork_id=row["artwork_id"],
        kind=VocabularyKind(row["kind"]),
        value=row["value"],
        derivation=FacetDerivation(row["derivation"]),
        created_at=require_datetime(row["created_at"], "created_at"),
        source_note=row["source_note"],
        value_qid=row["value_qid"],
    )


def _source(row: Mapping[str, Any]) -> Source:
    status = None if row["last_fetch_status"] is None else FetchStatus(row["last_fetch_status"])
    outcome = FetchOutcome.read(row.get("last_fetch_outcome"))
    if outcome is not None and outcome.fetch_status is not status:
        # The coarse status was written after the outcome, by a release that
        # writes no outcome (a rollback, then this one again): the coarse status
        # is the newer fact, and the outcome beside it is about an older fetch.
        outcome = None
    return Source(
        id=row["id"],
        artwork_id=row["artwork_id"],
        url=row["url"],
        provider=row["provider"],
        source_class=SourceClass(row["source_class"]),
        acquisition_method=AcquisitionMethod(row["acquisition_method"]),
        rights_status=RightsStatus(row["rights_status"]),
        is_primary=bool(row["is_primary"]),
        confidence=row["confidence"],
        selection_rationale=row["selection_rationale"],
        last_fetch_status=status,
        last_fetched_at=from_iso(row["last_fetched_at"]),
        last_fetch_outcome=outcome,
    )


def _original(row: Mapping[str, Any]) -> Original:
    return Original(
        id=row["id"],
        artwork_id=row["artwork_id"],
        source_id=row["source_id"],
        relative_path=row["relative_path"],
        width=row["width"],
        height=row["height"],
        byte_size=row["byte_size"],
        content_hash=row["content_hash"],
        # `.get`, not `[...]`: a catalogue file written before this column existed
        # is widened on open, but a row read through a mapping built from an older
        # file's columns would raise KeyError where the contract is "unrecorded".
        fetch_status=None if row.get("fetch_status") is None else FetchStatus(row["fetch_status"]),
    )


def _replaced(row: Mapping[str, Any]) -> ReplacedOriginal:
    return ReplacedOriginal(
        artwork_id=row["artwork_id"],
        source_id=row["source_id"],
        relative_path=row["relative_path"],
        width=row["width"],
        height=row["height"],
        byte_size=row["byte_size"],
        content_hash=row["content_hash"],
        fetch_status=None if row["fetch_status"] is None else FetchStatus(row["fetch_status"]),
        replaced_at=require_datetime(row["replaced_at"], "replaced_at"),
    )


def _queued(row: Mapping[str, Any]) -> QueuedAcquisition:
    return QueuedAcquisition(
        artwork_id=row["artwork_id"],
        failures=row["failures"],
        next_try_at=from_iso(row["next_try_at"]),
        detail=row["detail"],
        source_id=row["source_id"],
        # `.get`: `works_to_acquire` builds this mapping from the columns it selects.
        outcome=FetchOutcome.read(row.get("outcome")),
        plugin=row.get("plugin"),
        settled_qid=row.get("settled_qid"),
        failed_at=from_iso(row.get("failed_at")),
        failure_kind=FailureKind.read(row.get("failure_kind")),
        better_only=bool(row.get("better_only")),
    )


def _rendition(row: Mapping[str, Any]) -> Rendition:
    return Rendition(
        id=row["id"],
        artwork_id=row["artwork_id"],
        kind=RenditionKind(row["kind"]),
        target_width=row["target_width"],
        target_height=row["target_height"],
        relative_path=row["relative_path"],
        source_content_hash=row["source_content_hash"],
        generated_at=require_datetime(row["generated_at"], "generated_at"),
        content_sha256=row["content_sha256"],
        byte_size=row["byte_size"],
        # `.get` for the reason `fetch_status` uses it: a row read through a
        # mapping built from an older file's columns has no such key.
        layout=row.get("layout"),
    )


def _mat_color(row: Mapping[str, Any]) -> MatColor:
    return MatColor(
        id=row["id"],
        artwork_id=row["artwork_id"],
        hex_rgb=row["hex_rgb"],
        method=MatMethod(row["method"]),
        chosen_at=require_datetime(row["chosen_at"], "chosen_at"),
        is_current=bool(row["is_current"]),
        lab_l=row["lab_l"],
        lab_a=row["lab_a"],
        lab_b=row["lab_b"],
        reason=row["reason"],
        model_id=row["model_id"],
    )


def _theme(row: Mapping[str, Any]) -> Theme:
    return Theme(
        id=row["id"],
        name=row["name"],
        created_at=require_datetime(row["created_at"], "created_at"),
        description=row["description"],
        is_default=bool(row["is_default"]),
        hidden=bool(row["is_hidden"]),
        cover_work_id=row["cover_work_id"],
        arranged_by=None if row["arranged_by"] is None else ArrangedBy(row["arranged_by"]),
        holds_all=bool(row["holds_all"]),
    )


def _wall(row: Mapping[str, Any]) -> Wall:
    return Wall(
        id=row["id"],
        name=row["name"],
        created_at=require_datetime(row["created_at"], "created_at"),
        display_id=row["display_id"],
        mat_mode=row["mat_mode"],
        rotation_interval_seconds=row["rotation_interval_seconds"],
        shuffle=None if row["shuffle"] is None else bool(row["shuffle"]),
        min_aspect_ratio=row["min_aspect_ratio"],
        max_aspect_ratio=row["max_aspect_ratio"],
        dark_from=row["dark_from"],
        dark_until=row["dark_until"],
    )


def _asked_work(row: Mapping[str, Any]) -> AskedWork:
    return AskedWork(wall_id=row["wall_id"], work_id=row["work_id"])


def _display(row: Mapping[str, Any]) -> Display:
    return Display(
        id=row["id"],
        identity=row["identity"],
        client_id=row["client_id"],
        output=row["output"],
        kind=row["kind"],
        first_seen=require_datetime(row["first_seen"], "first_seen"),
    )


def _label_output(row: Mapping[str, Any]) -> LabelOutput:
    return LabelOutput(id=row["id"], client_id=row["client_id"], output=row["output"], wall_id=row["wall_id"])


def _client(row: Mapping[str, Any]) -> Client:
    return Client(
        id=row["id"],
        name=row["name"],
        created_at=require_datetime(row["created_at"], "created_at"),
        token_verifier=row["token_verifier"],
        token_issued_at=from_iso(row["token_issued_at"]),
    )


def _assignment(row: Mapping[str, Any]) -> ThemeAssignment:
    return ThemeAssignment(
        wall_id=row["wall_id"],
        theme_id=row["theme_id"],
        assigned_at=require_datetime(row["assigned_at"], "assigned_at"),
    )


def _scene_row(scene: Scene) -> dict[str, Any]:
    return {
        "id": scene.id,
        "status": str(scene.status),
        "lifetime": None if scene.lifetime is None else str(scene.lifetime),
        "starts_at": to_iso(scene.starts_at),
        "until": to_iso(scene.until),
        "created_at": to_iso(scene.created_at),
        "ended_at": to_iso(scene.ended_at),
    }


def _scene(row: Mapping[str, Any]) -> Scene:
    return Scene(
        id=row["id"],
        status=SceneStatus(row["status"]),
        lifetime=None if row["lifetime"] is None else SceneLifetime(row["lifetime"]),
        starts_at=from_iso(row["starts_at"]),
        until=from_iso(row["until"]),
        created_at=require_datetime(row["created_at"], "created_at"),
        ended_at=from_iso(row["ended_at"]),
    )


def _pin(row: Mapping[str, Any]) -> ScenePin:
    return ScenePin(scene_id=row["scene_id"], wall_id=row["wall_id"], work_id=row["work_id"])


def _exclusion(row: Mapping[str, Any]) -> WorkExclusion:
    return WorkExclusion(artwork_id=row["artwork_id"], excluded_at=require_datetime(row["excluded_at"], "excluded_at"))


def _event_row(event: HistoryEvent) -> dict[str, Any]:
    return {
        "id": event.id,
        "kind": str(event.kind),
        "occurred_at": to_iso(event.occurred_at),
        "work_id": event.work_id,
        "run_id": event.run_id,
        "wall_id": event.wall_id,
        "theme_id": event.theme_id,
        "detail": None if event.detail is None else json.dumps(event.detail, sort_keys=True),
    }


def _event(row: Mapping[str, Any]) -> HistoryEvent:
    return HistoryEvent(
        id=row["id"],
        kind=EventKind(row["kind"]),
        occurred_at=require_datetime(row["occurred_at"], "occurred_at"),
        work_id=row["work_id"],
        run_id=row["run_id"],
        wall_id=row["wall_id"],
        theme_id=row["theme_id"],
        detail=None if row["detail"] is None else json.loads(row["detail"]),
    )


def _membership(row: Mapping[str, Any]) -> ThemeMembership:
    return ThemeMembership(
        theme_id=row["theme_id"],
        artwork_id=row["artwork_id"],
        added_at=require_datetime(row["added_at"], "added_at"),
        position=row["position"],
        placed_in=row["placed_in"],
    )
