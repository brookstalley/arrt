---
artifact: api-contract
version: 1
depends_on:
  - artifact: product-brief
  - artifact: data-model
last_validated: null
---

# API Contract

> **Landed (waves 2 to 5, `re-architecture.md`).** The product is a **server**
> (Library and Programming, on the operator's NAS) and a **Player** per wall, and
> the curation-to-display contract is a network surface: an HTTP manifest per
> wall, immutable media and a heartbeat POST (§ The Server↔Player surface, and
> `player-contract.md`, the `arrt-contract` package). The MCP tool surface, the
> HTTP API for the curation UI, the error model and the versioning rules for tools
> are unchanged.

> **Status: operations decided 2026-07-19.** This artifact was deliberately
> incomplete on first authoring — the operations table was left empty because a tool
> surface is a contract external clients bind to, and guessing one into existence is
> the expensive kind of wrong. The granularity question has since been answered
> against three inputs: the operator's two production MCP servers
> (`cordyceps`, public and in wide use; `hallucinote`, private), Anthropic's
> published tool-design guidance, and the Model Context Protocol specification at
> revision `2025-11-25`. What remains open is named as open.

## Overview & Surface Type

Three surfaces, and they are not the same kind of thing:

| Surface | Consumers | Kind | Stability obligation |
|---|---|---|---|
| **MCP tool surface** | **External** — Claude Code, the in-UI agent, any MCP client | Model Context Protocol tools | **Real.** Clients bind to tool names, argument schemas, and result shapes. |
| **HTTP API** | Internal — the curation UI's direct controls | JSON over HTTP on the LAN | None. Shipped and deployed with its only consumer. |
| **curation↔display contract** | Internal — the display plane | Theme manifest: a versioned JSON document on a shared filesystem | **Bounded.** Additive changes are free; a breaking change bumps the major version, and display refuses an unrecognised major and keeps the manifest it has. |

> **Amended 2026-07-20.** This row read *"To be designed. None. Single consumer,
> deployed together."* — the blanket exemption `architecture.md` § Deployment &
> Version Skew explicitly recorded as owed an edit here, and which Critic findings
> flagged as still standing.
>
> The exemption was incompatible with the ratified availability norm:
> *deployed-together* and *survives-independently* cannot both be true without
> saying what display holds and how stale it may be. And skew is real even with
> both planes on one host — the two processes restart independently, so an upgrade
> leaves a window where new curation has written a manifest an old display is still
> reading, and a reboot mid-upgrade widens that to "until someone notices".
>
> The obligation is deliberately small rather than a full compatibility regime:
> without a version field the failure is a misparse rendering wrong art or a crash
> loop blanking the wall; with one, it is a logged refusal and yesterday's theme
> still on the wall.

> **Landed (waves 2 to 5, `re-architecture.md`).** The third row is a versioned JSON
> document served over HTTP per wall, plus content-addressed media and a heartbeat
> POST, which the Player pulls into a local cache; its consumer is the **Player**,
> in its own repository since wave 5, so "deployed together" no longer holds even
> in practice and the major-refusal rule is what stands between a new server and
> an old Player. The stability obligation is unchanged. See § The Server↔Player
> surface.

### Transport: streamable HTTP, not stdio

**Decided, and effectively forced.** Claude Code runs on the operator's laptop
while the catalogue and `ART_ROOT` live on the curation host, reached over the
network. stdio transport requires the client to *spawn* the server locally,
which cannot work across that boundary. So the MCP server is an ASGI application
served over streamable HTTP.

**It is mounted in the same application as the curation UI's HTTP API.** One
process, both surfaces binding the same in-memory service layer — which is what
makes the thin-binding norm below structurally easy to hold rather than a rule
someone has to remember. The alternative, a separate MCP process, would need its
own path to the catalogue and would reintroduce exactly the divergence the norm
exists to prevent. The cost accepted: the MCP surface goes down when the UI process
does. That is tolerable because both live on the curation plane, whose downtime is
already defined as invisible to the household (`product-brief.md` → Platform).

> **Landed (wave 3, `re-architecture.md`).** "The curation host" is the operator's
> NAS, running the server as a container. The reasoning above holds: stdio still
> cannot cross the boundary, and the MCP surface still mounts in the same
> application as the HTTP API, which also serves the Player surface. The server's
> downtime is invisible to the household because the Player plays from its local
> cache.

### The in-UI agent is an MCP client

**Decided 2026-07-19**, and it is the reason the surface has to be good rather than
merely present. Either way the agent must be taught a surface; MCP describes itself,
so the teaching is free. The stronger argument is scope: making the server the unit
of "an art library on a system" lets one agent manage several, which promotes
multiple libraries from an accommodate-only concern toward a design driver.

What this does **not** imply is routing the UI's own controls through MCP. Tool
results are shaped for a model to read; a UI wants typed, paginated, partial data,
and forcing it through MCP would produce either awkward results or a parallel read
path anyway. Location transparency belongs in the service layer, beneath both
surfaces.

**Each surface carries its own obligation — re-deriving it per surface is the
point.** The MCP surface carries the real versioning obligation. The HTTP API
keeps the original "none — internal-only" answer. The curation↔display contract
does **not**: its exemption was narrowed 2026-07-20 to the bounded obligation in
the table above — additive changes free, a breaking change bumps a major that
display refuses. *(This paragraph previously said the "none" decision "still
holds for the other two" — corrected 2026-07-20; it contradicted the amended
table fifty lines above it, and was one of three surviving sites of the retired
exemption.)* A blanket policy would either over-engineer the HTTP API or
under-protect the other two.

**Built 2026-10-08 as Ask's agent (`build-plan-ask-agent.md` Chunk 03), in
process rather than as a client over HTTP.** It is offered the MCP surface's own
tool definitions, whole, and each call goes to the same `dispatch` an MCP
client's call reaches (`arrt/ask/agent.py`). That keeps the property argued
for above, one definition of each tool, which the MCP layer owns, without a
loopback HTTP hop or an MCP session per thread. Its scope is
`arrt.ask.prompt.ASK_SCOPE`: the read actions it names, which are not every read
(the MCP read twins added in audit wave 3, `artists`, `artist`, `mat`, `placements`,
`source_yields` and `budget`, are outside it; whether Ask is offered them is
open), plus `art_taste`'s `list` and
`set` since 2026-11-08 (`agents-and-memory.md` ruling 1,
`build-plan-taste-in-ask.md`). `set` writes only `stated`, because the service
refuses the other two derivations, and `delete` stays out of Ask, because
forgetting is not recoverable. `art_discovery`'s `source_plugins` is in it since
2026-12-29, so Ask can say which museums art comes from, and so are `art_theme`'s `list` and
`propose`: `propose` writes nothing, and the theme it shows is made by the curator's press on Ask's
card, never by the agent. **`art_scans`' `small`, `look` and `status` are in it since the same day,
and `look` is the one action there that reaches outside this machine without being a lookup the
curator worded**: it asks every image source about up to 100 held works a call, on the model's word.
It spends nothing and changes nothing held, and what it finds is taken only by the curator's press:
`take` and `go_back` stay outside the scope. An action outside the scope is answered with a
teaching error and never dispatched. Each reply's system prompt carries the
household's taste, read afresh for every reply
(`arrt.library.services.taste.describe_taste`).

Built on the **official `mcp` SDK** (`mcp>=1.28.1`), not `3tears-mcp` — that package
would drag NATS in via `3tears-epoch`, and its RBAC-gated server has nothing to
gate in a single-principal product. See `project-state.yaml` →
`technical_decisions.technology`.

## Operations

### The framing that was wrong

This artifact previously posed the choice as intention-shaped tools versus
fine-grained primitives, and claimed the coarse option made the Dalí request "one
call". **It cannot be one call, for two independent reasons already committed
elsewhere.** Phase 2 of discovery takes minutes, so a blocking call is the wrong
shape regardless of granularity. And review requires a human, so — as
`product-brief.md` says plainly — an agent cannot literally finish the request; it
stages works and the wall changes when the curator looks. The most a coarse tool
can do is *start* something. That is a much smaller claim than the one this
artifact made, and it dissolves most of the supposed trade.

### The surface

**Each tool is a noun, each dispatches on a required `action` string, and the
table below is the whole set.** This follows the pattern proven in the operator's
two production servers: cordyceps exposes 7 tools with 5–30 actions each;
hallucinote exposes 13. Both sit inside the 1–15 range Anthropic's MCP-authoring
guidance identifies as the point where one tool per action stops paying and
consolidation starts, and so does this table.

*That sentence opened with "Five tools" until 2026-08-11, when `art_taste` made it
six and nothing but a reader would have noticed. The claim worth making is
containment in the range, which the table can be read against; the tally was a copy
of the table sitting four lines above it. The paragraph below records the same
lesson from a different count, which is why this one is stated as a shape.*

| Tool | Actions | Notes |
|---|---|---|
| `art_discovery` | `estimate`, `start`, `status`, `approve`, `decline`, `cancel`, `resolve_images`, `get`, `look`, `search`, `find_topics`, `artist`, `similar_artists`, `work`, `topic`, `list_runs`, `spend`, `source_plugins`, `source_yields`, `budget`, `help` | **The only tool that spends money in amounts worth authorising** — see the correction below. `search`, `find_topics`, `artist`, `similar_artists`, `work` and `topic` (added 2026-10-08, `build-plan-ask-agent.md` Chunk 02) are the registry's pages, read-only and free, in their routes' field names, because Ask's agent finds art with them; see each route's row. `source_plugins` (added 2026-10-06; not `sources`, which is `art_catalogue`'s provenance read) answers what `GET /api/sources` does, in its field names and values (`test_source_plugins_surface.py`, `test_surface_parity.py`), the could-not-be-asked, answered and search-record counts included since wave 2b (2026-11-20, Chunk 53). `spend` answers `unknown_cost_calls` and `summary` ("at least $X, and N calls whose cost is unknown") as `GET /api/runs/{id}/spend` does, from the same wave. `look` (added 2026-10-06, `build-plan-look-before-get.md`) is `GET /api/registry/works/{qid}/look`, in its field names, and spends and records nothing; see that route's row. `source_yields` and `budget` (added in audit wave 3, Chunk 75, 2026-11-25) are `GET /api/sources/yields` and `GET /api/budget`, in their field names and values (`test_surface_parity.py`, whole answer against the route); `budget` is here, not on `art_spend`, because it reads the provider's key and this tool is the open-world one. To fit them, this tool's action descriptions were shortened (2,046 bytes before, 2,036 after); no name, argument or key changed. |
| `art_review` | `list_works`, `get_work`, `list_images`, `set_canonical`, `set_verdict`, `reject_image`, `want`, `list_wanted`, `sighting_hosts`, `wikidata_matches`, `set_wikidata_item`, `help` | Returns thumbnails; see Inputs & Outputs. Never spends. `want` and `list_wanted` (added 2026-10-02, `build-plan-after-review.md` Chunk 03) are the one way into `wanted` and Wanted's listing; see § `set_verdict` cannot set `wanted`. `wikidata_matches` offers Wikidata's items for a work's title and stores nothing; `set_wikidata_item` records the curator's pick, refused on a decided work (added 2026-10-02, `build-plan-after-review.md` Chunk 04). `sighting_hosts` counts, by host, the open works with a page there that no installed source plugin reads, and returns no address (added 2026-10-03, `build-plan-source-plugins.md` Chunk 03). |
| `art_catalogue` | `list`, `get`, `sources`, `archive`, `restore`, `retry_acquisition`, `queue`, `failures`, `retry_failures`, `set_mat_color`, `set_work_qid`, `set_artist_qid`, `regenerate`, `topics`, `topic`, `history`, `artists`, `artist`, `mat`, `mat_candidates`, `set_commentary`, `help` | `sources` is the provenance read; see below. `set_work_qid` and `set_artist_qid` (added 2026-10-01) are the curator's word on a Wikidata identity; matching itself is the hand-run `python -m arrt.identify`, not a tool. `topics` and `topic` (added 2026-10-02) are `GET /api/topics` and `GET /api/topics/{qid}`, the library's half only. `retry_acquisition` **queues** the work and returns at once (changed 2026-10-02, `build-plan-after-review.md` Chunk 02; breaking, see § Versioning): it fetched in the call until then, for up to half an hour, beside the acquisition queue's own fetch. `get` carries the work's `acquisition` state. `history` (added 2026-10-07) is `GET /api/history`: `kinds` (array), `wall_id` and, since wave 2b, `artwork_id` narrow it. *(Wave 2b, 2026-11-20, Chunk 53, all additive: `get` answers `get` {`run_id`, `accepted_at`}, the Get the work was accepted from, as `GET /api/works/{id}` does, and its `acquisition` carries `outcome`, `plugin` and `failed_at`; `queue`, `failures` and `retry_failures` are Activity › Queue's `GET /api/acquisitions`, `GET /api/acquisitions/causes` (with `cause`, `…/causes/works`) and `POST /api/acquisitions/causes/retry`, in their field names; the title is *Art Library*.)* *(Wave 4g, 2026-10-10: `regenerate` makes the work's presentation master and chooses a mat if it has none, composing nothing, and `force=true` makes the master again; `set_mat_color` records the colour and makes nothing, because the colour rides each wall's feed.)* *(Audit wave 3, Chunk 75, 2026-11-25, additive: `artists` (with `q`) and `artist` are `GET /api/artists` and `GET /api/artists/{artist_id}`, and `mat` is `GET /api/works/{artwork_id}/mat`, each in its route's field names and held whole against it (`test_surface_parity.py`); `set_mat_color` and `POST /api/works/{id}/mat` both map onto one service act, `PreparationService.set_work_mat`, so a colour beside a preset, or a colour beside `preset='derived'`, is refused in the service's sentence on both surfaces, and an empty `hex_rgb` is refused as a colour where it used to ask the model. The description was shortened to fit: 1,999 bytes before, 2,019 after.)* *(Backlog wave 2, 2026-12-22, #126, additive: `set_commentary` is `POST /api/works/{id}/commentary`, the work's commentary written or, with none given, cleared, answering the work as `get` carries it. To fit it, the descriptions of `sources`, `archive`, `failures`, `regenerate`, `topics` and `topic` were shortened, saying what each did before; no name, argument or key changed.)* *(Backlog wave 2, 2026-12-22, #379, additive: `mat_candidates` is `POST /api/works/{id}/mat/candidates`, three colours offered and kept for a pick; `set_mat_color` takes `offer_id` and `index` to pick one; `mat` answers `candidates_estimate`, as `GET /api/works/{id}/mat` does, and is the twin of `GET /api/works/{id}/mat/candidates/estimate`. The summary names three actions reaching outside, and the descriptions of `queue`, `retry_failures`, `set_work_qid`, `set_artist_qid` and `history` were shortened to fit, saying what each did before; 2,045 bytes of 2,048. No name, argument or key changed.)* |
| `art_theme` | `list`, `get`, `create`, `update`, `delete`, `make_default`, `add`, `remove`, `reorder`, `placements`, `propose`, `help` | Themes as sets of works: membership, order, name, the default new works join. **`propose`** *(2026-12-29)* shows the whole collection arranged by `year`, `school` or `subject` and writes nothing; `create` with the same `arranged_by` and `placings` makes what it showed, and `update` takes `arranged_by` too, where `hand` is the curator's own order (null over HTTP). It has no HTTP twin: the page chooses an order for a theme it has, and Ask's card makes the one proposed by `POST /api/themes`. `placements` (audit wave 3, Chunk 75, 2026-11-25) is `GET /api/works/{artwork_id}/placements` in its field names: every theme holding a work, selections included, the walls hanging each, and `excluded_at`. `list` says each wall hanging a theme, its display and who shows it from one reading (`DisplayService.read_themes`) since the same chunk. `make_default` (added 2026-10-01) moves the mark new works join, and changes no wall; `list` leaves selections out, and every theme carries `hidden`. `remove` is also how a work leaves what hangs on one wall, by the wall's `hanging.theme_id` (*Not this one again*, from this theme). **Until wave 2b (2026-11-20) it carried every act on a wall**: `activate`, `hang_selection`, `not_again`, `kept_off`, `allow_again`, `unhang` (2026-10-07) and the seven scene actions (2026-10-26, wave 4f); each is refused here now naming `art_display`, where it went unrenamed (§ Versioning, *The one break*). |
| `art_display` | `walls`, `add_wall`, `rename_wall`, `delete_wall`, `set_mat_mode`, `set_playback`, `set_dark_hours`, `status`, `about`, `logs`, `tasks`, `preview`, `activate`, `hang_selection`, `unhang`, `sync`, `show_now`, `next`, `not_again`, `kept_off`, `allow_again`, `scenes`, `draft_scene`, `pin_scene`, `unpin_scene`, `discard_scene`, `apply_scene`, `release_scene`, `help` | **Every wall, and every act on one** (the owner's ruling 3 of 2026-11-19, built in wave 2b): what hangs there, how it plays, what is kept off it, and scenes across walls. Every wall action goes through the theme manifest — see below. `walls` is where every `wall_id` comes from. `activate`, `hang_selection`, `sync`, `show_now`, `next` and `apply_scene` change a wall as they return; `unhang` leaves the wall showing what it was showing. `hang_selection`, `not_again`, `kept_off` and `allow_again` are § History, selections and *Not this one again*'s routes on this surface; `not_again` keeps a work off every wall and takes no `scope` since wave 2b (its `theme` scope was `art_theme(action='remove')` under a second name). The scene actions are the `/api/scenes` routes. `preview` (added 2026-11-19, `build-plan-audit-wave-1.md`) is `GET /api/manifest`'s read-only twin: `wall_id`, and `theme_id` to look at a theme that is not hanging there, answering the report `sync` and `activate` give with a notice in the conditional ("would be on the wall"); it writes no feed and records no hang. `sync` takes `wall_id` alone: a `theme_id` is refused by name, because a sync that took one published a theme no wall was recorded as hanging. Destructive, because `delete_wall` (2026-10-30) cannot be undone. **Every work in its answers is `artwork_id`** since wave 2b, where `GET /api/walls`, `/api/scenes` and `POST …/next` keep `work_id` (`test_surface_parity.py`'s `WALL_RENAMES`); `status`' `reported` is the Player's heartbeat as sent, in the contract's names, with the instant the server received it (`received_at`). The Player actions it carried until then moved to `art_players`, and are refused here naming it. `status` answers, since wave 2b's Chunk 53, what `GET /api/health` does of the one health model: `players`, `failed_fetches`, `troubles`, `setup_steps` and each wall's `display_state`, in its field names and values (`test_client_tools.py`), and since #451 `heresay`, in that answer's names and values (`test_surface_parity.py`). `about`, `logs` (`level`, `limit`) and `tasks` (2026-12-22, `build-plan-backlog-wave-2.md` Chunk 10) are `GET /api/system/about`, `/logs` and `/tasks`, each the same service call and the same fields (`arrt/tests/integration/test_system_reads.py`); read-only. |
| `art_players` | `clients`, `add_client`, `rename_client`, `remove_client`, `issue_client_token`, `assign_wall`, `assign_display`, `add_label`, `remove_label`, `unassign_wall`, `help` | The installed Players (*clients*) and where each wall shows. Added in wave 2b (2026-11-20) from `art_display`'s client actions (added 2026-10-02, `build-plan-clients.md` Chunk 02, § Clients' routes on this surface) and its assignment actions, unrenamed, because every act on a wall would not fit `art_display`'s 2 KB description beside them (§ Versioning, *The one break*, has the count). `clients` is where every `client_id`, output name and `display_id` comes from; `issue_client_token` answers the token once. Destructive, because `remove_client` and `issue_client_token` cannot be undone. `clients` answers each Player's `state` (with each output's) and `settings_url`, as `GET /api/clients` does, since Chunk 53. |
| `art_settings` | `list`, `set`, `unattended`, `help` | The household's settings, read and changed as Settings › General does; a setting the environment gives is locked and `set` refuses it naming the variable. `unattended` is `GET /api/unattended`, in its field names. Local, not destructive (a value can be set back). Added 2026-11-09 (`build-plan-unattended-settings.md`). |
| `art_taste` | `list`, `brief`, `set`, `delete`, `help` | The curator's standing judgments about artists, movements and subjects. Never spends. Added 2026-08-11 by operator decision — see below, and § The routes the interface design requires. |
| `art_watches` | `list`, `get`, `create`, `update`, `delete`, `help` | The household's Watches, read and written as Settings › Watches does (`build-plan-watches.md`, 2026-11-09): a request in words, a cadence, an optional monthly cap under the unattended allowance, and on/off. Each write records its surface (`created_by`, `updated_by`). Spends only through the scheduler, with nobody watching, out of the unattended allowance; nothing a Watch runs writes a verdict. Not in Ask's scope. |
| `art_spend` | `history`, `help` | System › Spend's twin: `GET /api/spend`, in its field names and values (`test_surface_parity.py`, `test_mcp_surface.py`). Read-only, closed world. Added in wave 2b (2026-11-20, Chunk 53) as an addition, never a rename: a history of every kind of spending is not discovery, `art_discovery`'s description is at its budget, and no other tool was the honest home; the cost is one more tool in every listing. `art_discovery(action='spend')` still answers one Get's or one month's figure. |
| `art_scans` | `small`, `status`, `look`, `take`, `go_back`, `help` | A bigger scan of a work already held (2026-12-29): the `/api/works/{id}/better-scans` routes and `earlier-image`, in the same fields, `status` and `look` for up to 100 works at once. **`small`** lists the held works whose picture does not fill a wall, the smallest first: `works` of `{artwork_id, title, artist, width, height, walls}`, `walls` each `{wall, fills_percent}`, with `total` and `held`. Each wall is judged by the largest screen its Player reported lately (`adequacy.py`), and with none reported a 4K television stands in, `wall` is null and `notice` says so. It joins Programming's screens to the Library's sizes, so it is composed where the tool is bound, and neither side learns of the other. **`take` with `compared: true` is the curator's word, never the agent's judgement**, and the tool's help says so. A tool of its own because `art_catalogue`'s description was at its 2,048 bytes. |
| `art_wander` | `today`, `finds`, `related`, `beyond`, `life`, `help` | What to look at, and where to go from it: `GET /api/today`, `/api/today/finds`, and a work's `/related`, `/beyond` and `/life`, in their field names and values (`test_wander_surface.py`). A work is a shorter card than the browser's: `artwork_id`, `title`, `artist` (the name), `date_created`, `medium`, `status`, `year`, `height_cm`, `width_cm`, `palette`, `mat`. `beyond` takes `artwork_id` or `qid`, one of them. Read-only; open world, because `beyond` asks Wikidata. A tool of its own because its neighbours' descriptions are at their budget. Not in Ask's scope yet: adding it changes the prompt Ask's evaluation was measured on. |

**This table is the surface as built.** Each row's actions are the ones
`arrt/src/arrt/mcp/tools.py`'s `TOOLS` declares for that tool, `help` included,
which every tool serves (compared action by action on 2026-11-20, audit wave 2b's
Chunk 54; nothing but review holds the table to the code). *(Until then this
sentence said the table was the surface as designed and that no row stated what was
built, which was deliberate while tools declared fewer actions than they listed;
wave 2b's Chunk 53 brought every row to `TOOLS`.)* **The surface answers the
as-built question itself, at runtime and without ambiguity:** `action='help'` returns exactly the actions a tool serves,
and a tool with none carries `unavailable_note` saying so. A caller therefore
cannot be misled into calling something that does not exist, which is the failure
a build-status column would exist to prevent.

*The sentence above carried a count until 2026-08-03, and the count was wrong —
it had said "three of the five" since before `art_discovery`'s last action landed,
and nothing could notice. A tally in prose about work in progress is stale by
construction; the shape of the claim is what belongs here, and `help` is what
answers the question a number was pretending to.*

**Unbuilt actions are never declared.** Action values are additive and a
declaration is a promise, so an action appears in the registry on the day it
works — a model reading the menu has no way to tell a declared action from a
working one, and finding out by calling it is the expensive way.

### What the review surface must show about an image

`list_images` and `get_work` carry two derived values per candidate image, both
computed by the service layer rather than stored (`data-model.md` → Original):

- **`display_fit`** — `native`, `matted_small`, or `below_floor`, computed from the
  image's pixel dimensions against the configured panel geometry and mat width.
- **The rendered physical size**, in inches, on the configured panel — *"would show
  at 8.6 inches"*. This is the number a curator can actually judge. **A thumbnail
  cannot convey resolution**: a 900 px image and a 6000 px image look identical in a
  review grid, which is exactly why the review gate ("a human saw the artwork")
  does not by itself protect against hanging a postage stamp.

> **Landed (waves 4b, 4e and 4g, `re-architecture.md` § Compositing moves to the
> Player).** The server holds no panel geometry or mat width. The fit is judged
> against the Library's quality profile (`QUALITY_MINIMUM_PX`, in pixels, naming no
> device) and, per wall, against the screens each Player reported; the Library
> stores only panel-independent width and height. These two fields describe the
> code as built.
>
> *(Wave 4g, 2026-10-10: the server reads no `TV_PANEL_*`, `MAT_WIDTH_INCHES` or
> `MAT_BOTTOM_WEIGHT` now; those are the Player's settings under the same names.
> The fit is judged against `QUALITY_MINIMUM_PX` (wave 4b) and each wall's
> reported screens (wave 4e).)*

> **The browser stopped showing the inches, 2026-10-02** (the owner's ruling,
> `build-plan-topics-and-destinations.md` Chunk 07). A review card states the
> scan's own pixels — `InstanceOut.width` and `height`, the provider's reported
> size, null where none was reported — and the fit badge keeps only the verdict's
> word, everywhere it draws. `rendered_long_edge_inches` stays on the API and
> `renders_at_inches` on MCP, where a reader is told what the figure is about; it
> was a card beside a picture, with no panel named, where it read as a fact about
> the picture. The selection sentence phase 2 writes names pixels for runs from
> then on; a sentence already stored is a record and stays as written.

> **Built 2026-10-08 (wave 4b): the verdict is judged against the quality
> profile, and both inch fields are retired.** `display_fit` (MCP) and
> `fit.verdict` (HTTP) are `meets_minimum` or `below_minimum`, against
> `QUALITY_MINIMUM_PX` on the scan's long edge, or null when no size was
> recorded. The size a curator judges by is the scan's own pixels: `width` and
> `height` on HTTP; `size_px` (`WxH`) on an MCP listing row, and
> `estimated_width` and `estimated_height` on `list_images`. Retired, with the
> panel they described: `native`, `matted_small`, `below_floor` as fit values;
> `FitOut.rendered_width`, `rendered_height` and `rendered_long_edge_inches`;
> MCP's `renders_at_inches`, `renders_at_pixels` and `regenerate`'s
> `rendered_long_edge_inches`. A look picture's `below_floor` became
> `below_minimum`. A breaking change to result fields that
> `api_versioning_approach` calls additive-only, announced as its deprecation
> policy says: in the tool tips and the change-log, with no shim (the decision
> is `build-plan-wave-4b-master-quality.md`'s). The fields above this note
> describe the code before that date. The open question in the direction note
> above is answered: before any wall hangs a work, a review card shows its
> pixels and its verdict against the minimum; per-wall adequacy is wave 4e.

A `below_minimum` image (`below_floor` before 2026-10-08) is **shown, labelled, and selectable** — never auto-selected
by phase 2, and never hidden. The curator may take it anyway; that judgement is the
product.

**"Never hidden" binds the listing too, and that took a decision at build
(2026-08-03).** `list_works` carries one picture per work, and the obvious choice —
the *selected* instance — has no answer for a work where nothing was selected,
which is exactly the below-floor case. Such a row would have arrived with no image
at all: not withheld by any rule, just absent, and indistinguishable to a curator
from a work no picture exists for. So the row falls back to the best surviving
instance and reports `is_on_offer: false` beside it. The two states a curator must
not confuse are then still distinct — "this is what you would accept" versus "this
is all there is, and nothing chose it" — and the only row that carries no picture
is one whose instances are all rejected or absent, where there is genuinely
nothing to show. *(2026-12-24, `build-plan-second-walk.md` Chunk 01.)* There is a third: a
work somebody asked to keep whose best copy is small is pictured by that copy, though a
search has a larger scan of something else on offer. `is_on_offer` is false of the picture
there too, and an acceptance is refused until the curator chooses, so that no verdict takes
a scan nobody was shown (`ReviewService.set_verdict`).

**A work the library already holds says so (2026-09-30).** A run refuses only a
work the curator rejected, so it can propose one an earlier run acquired.
`list_works` and `get_work` (and the browser's candidate listing) carry
`held_artwork_id`: the catalogue artwork it already is, or null: the one with its
Wikidata item, or that an earlier proposal of the same `work_dedup_key` became, or
(since 2026-12-24, `build-plan-art-first.md` Chunk 15) the one with its title and
maker, however it came to be held. Two different items are never one work, and a title
that names nothing (*Untitled*) finds nothing by itself. It is additive, and a caller that ignores it
behaves as before. The browser shows *Already in your collection*, makes opening
that artwork the card's first control and keeps a quieter *Accept anyway*,
following Sonarr's Add New
(`information-architecture.md` § The *arr layout). An earlier proposal
is found by the dedup key, with that key's limits: two works sharing a title and an
artist read as one.

**A work waiting for a verdict says when it was made and of what (2026-12-24,
`build-plan-art-first.md` Chunk 15).** `GET /api/runs/{id}/candidates` and
`GET /api/candidates/{id}` carry `date_created` and `medium` on each card, and
`art_review(action='get_work')` the same: from the pictured scan's own record, else
from what the registry last said of the work's item, else from the same work held.
Nothing is asked for them, so each is null where none of the three says.
Beside them on the HTTP card is **`registry_image`** (`build-plan-second-walk.md` Chunk
01): the picture Wikidata names for the work, by its address on Commons, while that answer
is kept, for a client to show of a work no scan was found of. It is no scan, and no verdict
can accept it. **`registry_image_doubted`** beside it is that picture's `image_doubted`
(*`image_doubted` on registry works*, in the table of routes below): where it is true, a
client that shows the picture says that it may not be of the work; where it is null, nobody
could look into it and nothing is said.
`list_works` leaves them out: thirty rows of them put a page past the size at which a
client warns (§ Token budget).

**`rights_status` is returned alongside**, as a provenance and source-quality
signal. It gates nothing (`data-model.md` constraint 13).

**Listings carry less per instance than `list_images` does**, by the same rule the
catalogue already follows: enough to choose, with the record behind a second call.
This is a budget constraint rather than a stylistic one — see § Token budget.

### How `art_display` reaches the display plane

**Corrected 2026-07-20 (Critic R-17).** This tool's actions were specified before
the manifest-only channel was ratified, and `show_now`/`next` were left with no
route to the plane that would execute them — unimplementable as written, and tool
names are frozen, so it was cheap to settle now and expensive later.

Every action resolves against the manifest. **The curation plane never sends the
display plane a command; it writes desired state, and display converges on it.**

> **Landed (waves 2 and 4g, `re-architecture.md`).** The mechanism changed and the
> principle did not: "desired state, never a command" is what makes the network hop
> safe, since an act issued while a Player is unreachable is still just state,
> waiting to be read. These actions belong to **Programming**. The tool names are
> frozen and stay as they are.
>
> **Wave 4g, 2026-10-10: the directive is retired.** Manifest major 1, the only
> document that carried it, is no longer published, and the `directives` table
> is dropped. `sync` writes the wall's major 2 feed only
> (`theme-manifest-{wall_id}.v2.json`, served at `/walls/{wall_id}/manifest/v2`).
> `show_now` and `next` republish the wall's schedule starting now, with the
> named work or with the one after the work on the wall, and answer
> `{wall_id, work_id, notice}`: the work the feed now starts with, and a sentence
> saying this is what was published, not a confirmation the screen changed. Both
> are refused by name on a wall with no published feed (nothing hung yet) and, for
> `next`, on one whose feed holds no work. The principle is unchanged: desired
> state, never a command. The table below is current; the paragraphs after it
> that speak of a directive, its sequence or its pin are its history.

| Action | What curation does | What display does |
|---|---|---|
| `status` | Reads the display plane's heartbeat file | Nothing — it wrote the heartbeat already |
| `sync(wall_id)` *(takes no `theme_id` since 2026-11-19; one is refused by name, and `preview` is the read-only look)* | Rebuilds and rewrites **that wall's** feed from the theme hanging on it: its major 2 document, `theme-manifest-{wall_id}.v2.json`. *(Until wave 4g it also wrote major 1, `theme-manifest-{wall_id}.json`.)* | Picks up the new feed on its next poll and reconciles. Each Player pulls only the walls `GET /client` names, so syncing one wall cannot disturb another |
| `show_now(wall_id, artwork_id)` | Republishes **that wall's** feed starting now with that work, and answers `{wall_id, work_id, notice}`. Refused by name if the work could not reach the wall, is kept off every wall, or the wall has no feed. On a wall in its dark hours the work is the first up when it is lit again, and a republish later that night keeps it, whether or not the theme holds it. *(Until wave 4g it also advanced the wall's directive `sequence` and set its `pinned_work_id`.)* | Shows that work, then follows the schedule from there |
| `next(wall_id)` | Republishes **that wall's** feed starting now with the work after the one on it, and answers `{wall_id, work_id, notice}`. In its dark hours a wall opens on the work after the one it would have opened on. Refused by name on a wall with no feed or an empty one. *(Until wave 4g it also advanced the wall's directive `sequence` with no pin.)* | Shows that work, then follows the schedule from there |

> **Built 2026-09-30 (wave 2b Chunk 02): the directive reaches the manifest.**
> Until then `show_now` and `next` advanced the stored directive and nothing
> wrote it into the manifest, so neither reached the wall until something else
> synced. The write patches the published document's `directive` block and
> nothing else. It is not a sync, so a step publishes no work added to the theme
> since the last one. A wall with nothing published yet carries the directive
> out with its first sync. A write that fails refuses the step, so a directive
> is never recorded as issued when it never reached the wall.

**Every action but `status` takes a required `wall_id`**, built 2026-08-12. The
directive is a row per wall rather than a singleton *(since wave 4g, each wall's
feed is its own document)*, so a `next` in the living
room does not step the study — which is the whole point of naming a wall, and
which the earlier form of this table could not express. `status` is the exception
and takes none, but for the opposite reason to the one it used to give: the
heartbeat is per wall now, and `status` answers with `walls[]` — every wall's
reading in one call — so a `wall_id` would narrow an answer that is cheap whole
and is read by a screen showing all of them. It also carries `pictures`, the
picture store's files and bytes, as `GET /api/health` does (added 2026-10-06): it
is the health panel's twin on this surface.

> **Both this row and that paragraph described the pre-per-wall behaviour until
> 2026-08-12**, when Critic review found them — after the split had landed, and
> with the correction already written 1,150 lines further down this file. The
> `sync` cell was the expensive one: it told an external consumer that a second
> wall's sync overwrites the first wall's manifest, which is a data-loss
> behaviour that no longer exists, in the table that is this tool's canonical
> description. A correction placed after the claim does not reach a reader who
> stopped at the claim.

`show_now` **refuses any work that could not reach the wall**, rather than pinning
one, and archiving the pinned work withdraws the pin without advancing the
sequence. Both rules and their reasoning live in `data-model.md` § Directive and
are deliberately not restated here; what this table owes is that a caller sees a
refusal, not a silent no-op.

**Widened from "refuses an archived work" 2026-07-31.** Archiving is what
`data-model.md` specifies, but the neighbouring causes fail identically from the
curator's side: a work with no original, no render, a stale render or no current
mat colour is equally unshowable, and pinning one wrote a directive naming
something the manifest does not carry. The caller was answered "the directive is
written" and the wall never moved — the exact silence the exclusion report exists
to break, arriving through the one action that did not consult readiness. So the
refusal applies the whole readiness rule and returns the same sentence the
manifest build would have given, which tells the curator what to fix.

**This does not discharge the display plane's obligation, and the residual is the
default path rather than a rare race.** `show_now` checks *readiness*, not theme
membership: a perfectly displayable work that simply is not in the active theme
can be pinned, and the manifest's `entries` will not contain it. That is available
on every call, not a timing window. (Readiness changing between the pin and the
read is a second, rarer route to the same state.)

The membership check is deliberately **not** added here: only the display plane
can decide what to do with a pin it cannot resolve, and choosing at the writing
end would design that behaviour from the wrong plane.

**Settled 2026-08-06, when that plane was built.** Display logs one WARNING
naming the work and carries on rotating — the same posture as a missing render
file, and for the same reason: the wall going black is always worse than the wall
being incomplete. Two consequences are worth stating here rather than leaving to
the implementation, because a caller can observe both:

- **The directive is consumed.** The sequence advances on this plane's side even
  though nothing moved, so the manifest is not re-read as a standing instruction.
  Without that, an unresolvable pin would warn once per poll — every second,
  forever — about a condition that will not change until somebody switches theme.
- **A pin issued while the television is asleep is *not* consumed**, and that
  asymmetry is deliberate. An unresolvable pin has been answered; an undelivered
  one has not, and since the manifest does not change, a sequence marked
  acted-on during an outage is a `show_now` the curator never gets. An outage
  therefore delays a jump rather than eating it.

Two consequences worth stating because they surprise:

- **These actions are not synchronous confirmations.** They return "the directive
  is written", not "the wall changed". *(Since wave 4g they return the work the
  republished feed starts with, and a `notice` saying so.)* Actual latency is bounded by display's poll
  interval (~1 s). A result claiming the TV has changed would be asserting
  something curation cannot observe — the same false-success pattern this contract
  already refuses elsewhere.
- **If the display plane is down, the directives queue harmlessly.** *(Since
  wave 4g, the republished feed waits the same way.)* The manifest
  holds the latest desired state; display converges whenever it comes back. There
  is no command to be lost, because there is no command — only state.

### Rejecting an image does not re-search — that is a separate call

`art_review(action='reject_image')` marks the instance rejected and, when it was
the scan on offer, moves the work to `wanted`; `art_review(action='want')` does the
same for a work named directly. Neither goes looking for a replacement.
`art_discovery(action='resolve_images', work_ids=[...])` does. **It costs nothing
today** (corrected 2026-10-02, `build-plan-after-review.md` Chunk 05b): phase 2
asks open museum and Commons APIs and makes no model call, so
`RunnerSettings.phase2_estimate_usd` is zero, measured on 2026-08-02. Until then
this section, the review page and MCP's tips called it the paid operation. A paid
image provider added later brings the price back, in that one method.

**This split keeps searching out of the review tool.** Letting `reject_image`
trigger a search inline would put minutes of museum requests, and any future
provider's cost, inside `art_review`, the tool a curator clicks through. It also
means a curator can reject several images while reviewing and re-resolve them in
one batch, rather than firing a search per click.

**`resolve_images` returns a run handle, exactly like `start` (decided 2026-07-20).**
It creates a `DiscoveryRun` with `kind='resolve'` and `parent_run_id` set to the run
that originally proposed the works, and returns immediately with its id. It takes
minutes; it previously created no row, which left it without a handle to poll, a
`cancel`, a cost of its own, or any guard against the same ids being submitted
twice concurrently. `status`,
`cancel`, and `spend` accept a resolve run id with no special-casing.

**It refuses work ids already covered by an in-flight resolve run**, naming them in
the error rather than silently deduplicating — a curator who double-submitted should
find out, not be quietly corrected. Coverage is recorded in `ResolveRunWork`
(`data-model.md`), which is also what lets `status` on a resolve run report *which*
works it is resolving rather than only that it is running.

Spend from a re-search attributes to the **resolve run**, which is what having a row
is for, and rolls up to the originating run through `parent_run_id` so "what did
asking for Dalí cost?" stays answerable. **This supersedes the earlier rule that
re-search spend attributed directly to the originating run** — that rule existed
only because there was no other row to attribute it to. The originating run still
never reopens: a `completed` run stays completed. See `data-model.md` → SpendRecord.

### `set_verdict` cannot set `wanted`

*Renamed and amended 2026-10-02 (`build-plan-after-review.md` Chunk 03, the owner's
#168). This section was "`set_verdict` cannot set `awaiting_better_image`", and its
one entry point was `reject_image`. Both changes below are **breaking** by
§ Versioning — a result enum value renamed, and an action's description and
behaviour changed — and are made with no shim, annotated inline at the replacing
site (`mcp/tools.py`, above `want`), and announced to the operator in the PR.*

**`want` is the one way into `wanted`.** `art_review(action='want', work_id,
turning_down?)` and `POST /api/candidates/{work_id}/want` record that the curator
wants a work and holds no scan of it they would accept. `wanted` covers every
reason a work is wanted — its scan on offer was turned down, nothing was found, or
the only scans found are too small for the wall — because they are one wish; which
it was is read from the work's instances, never stored, and `list_wanted` reports
it as `scans_turned_down` and `shown` together (a work wanted from a below-floor
card has `scans_turned_down` 0 and a `shown` scan). `set_verdict` accepts
`accepted` and `rejected` only, and its refusal of `wanted` names `want`.

**Turning a scan down is still the only way to suppress one.** `want` with
`turning_down` suppresses that scan and fills the vacancy in the same transaction
as the verdict; `want` without it suppresses nothing, because wanting a work found
with no scan is not a judgement about any scan, and a scan nobody turned down must
stay offerable to the re-search that looks for one. `reject_image` turns a scan
down: the scan on offer goes through `want`, so the work becomes `wanted`; an
alternate is only suppressed, and the verdict stands — a curator who turns down a
poor alternate under a scan they like has not asked for a better one.

**`want` takes a `work_id` and, optionally, an `image_id`, and refuses a pair that
disagrees.** § The arity of the three write actions declines a second id beside an
`image_id` because the pair can disagree. `want` is work-scoped — a work found with
no scan has no `image_id` to name — so its scan is the optional one, and a scan
found for a different work is refused by name rather than resolved by a rule about
which id wins.

**The old spelling is not accepted anywhere.** `awaiting_better_image` is an
unknown verdict on HTTP and on MCP, and the stored rows are rewritten by a
migration on open (`persistence/migrations.py`). Both surfaces have one client
each and ship with the server, which is what § Deprecation's no-shims rule rests
on.

**This constrains the target value only — never the source state** (clarified
2026-07-20). `set_verdict` is available from any non-terminal state, including
`wanted`: the curator may accept the best instance on offer or give up on the work
without waiting for a re-search, and must never be blocked on a background job.
`want` is refused on a work already accepted or rejected. The corresponding guard
on the *other* writer: a resolve run completing returns a work to `pending` when it
finds a scan, and never writes over a terminal verdict — it reports its result
without applying it. See `data-model.md` → CandidateWork, "Terminal verdicts are
never overwritten".

**A path to the verdict that skips the suppression is the failure this prevents.**
When two paths reached the old `awaiting_better_image` and only `reject_image` set
`rejected_at`, a work sent there via `set_verdict` had no suppressed instance, and
the re-search could legitimately hand back the image the curator had just turned
down — the suppression failure **Q11** exists to prevent, on the instance scope
instead of the work scope. One entry point that suppresses exactly the scan it is
told about makes it impossible rather than defended against.

### `art_taste`, and the derivation a caller may not claim

Placed beside `set_verdict` above because it carries the same shape of rule: a
write action that accepts most of an enum and refuses one value, because that value
is a claim only another path can honestly make.

**Added 2026-08-11 by operator decision, against the recommendation recorded in
§ The routes the interface design requires** — which argued for deferring the tool
until discovery begins weighting `Affinity`. That section now records the decision
and what the deferral would have bought; this one is the tool it obliges.

**It stands on `Affinity`, and both were built on 2026-08-12.** Until then nothing
here was declared at runtime — "unbuilt actions are never declared" governed it, and
the tool answered `action='help'` with its `unavailable_note`. The paragraphs below
fixed meaning and rules and left field-level shapes to the chunk that built the
service method under them; that chunk has landed, the three actions it designed are declared (`brief` joined them on 2026-11-08),
and `FROZEN_TOOL_NAMES` now pins the name it could not reach before. The rules
below are therefore descriptions of built behaviour rather than instructions to a
future builder, with one exception marked where it occurs: the `inferred` invariant
is enforced on the write path only, and deliberately not as a stored constraint.

**Four actions and no `get`.** `list` returns the taste, narrowed by `kind`,
`sentiment` or `derivation`; `brief` returns it as text; `set` writes one judgment;
`delete` forgets one. The
single-affinity read is omitted rather than overlooked — `list` returns a
household's entire taste, which is tens of rows, so a `get` would be a second way
to read what one call already hands back whole. § Conditional Patterns' limit-and-
report-the-total rule bounds the listing if that ever stops being true.

**`brief` is the taste as Arrt's own agents are told it**, added 2026-11-08 for a
household's own agent (`agents-and-memory.md` item 3). It answers `{"brief": …}`,
the text `TasteService.brief()` renders for Ask's prompt and discovery's phase 1:
the same lines, ordered the same way, bounded the same way, and saying how many
judgments it leaves out. It is empty when nothing is recorded. An outside agent
working from `list`'s rows would weigh taste by rules of its own; one working from
the brief weighs it as Ask does. It has no `count`, because the text is the
answer, and a count would be a second read of the store that could disagree with
it.

**`set` is an upsert, and is named `set` for that reason.** `data-model.md` makes
`Affinity` unique on (`kind`, `value`) — one live judgment per thing, corrected in
place rather than accumulating contradictions. `create` would be a lie on the
second call and `update` a lie on the first, so this takes the verb the surface
already uses for "write this fact over whatever was there": `set_canonical`,
`set_verdict`, `set_mat_color`. A correction therefore needs no id — `kind` plus
`value` is the handle, and it is the handle a model has, since the thing being
judged is a name in a sentence rather than a row it fetched. `delete` takes the id
`list` returns, matching `DELETE /api/affinities/{id}` rather than giving one
entity two identities.

**`set` may not write `derivation='observed'`, and the refusal names the path that
can.** *(Direction, 2026-11-08, `agents-and-memory.md` item 2: review's verdicts
become that path. The refusal stands for every other caller.)* The three derivations are claims about where a judgment came from: `stated`
is the curator saying it, `inferred` is a model reading it out of what they said,
`observed` is the product reading it out of accept-and-reject behaviour in review.
Only the review path can assert the third truthfully, and an `observed` row written
by a caller is a fabricated observation — indistinguishable afterwards from one the
product earned. That matters beyond tidiness because `data-model.md` makes
derivation load-bearing (Q14), and a row claiming behaviour that never happened
cannot be audited.

**`set` may not write `derivation='inferred'` either, since 2026-10-09.** An
inferred judgment had to cite the conversation turn it was read out of (Critic
R-11, 2026-08-11: guarding `observed` alone left any client able to write "the
model read this out of what they said" citing nothing). Conversations are no
longer stored, so there is nothing to cite, and the refusal names `stated`,
which needs no citation because the curator saying a thing is the whole
provenance. The `inferred` rows already held stay readable with their
`rationale`. The wave that saves Ask's threads decides how a judgment cites one,
and this paragraph changes with it.

**An upsert replaces the row's provenance with its own.** `set` lands on
(`kind`, `value`), and that row may already carry `derivation='inferred'` and a
`rationale`. A `set` **replaces the judgment** (`sentiment`, `open_to_more`) and
**replaces the provenance with its own**: `derivation` becomes what the caller
wrote and `rationale` what it sent, or null. Keeping the old rationale under the
new judgment is the cheap default, and it produces a row explained by an
account that did not produce it (Critic R-17, 2026-08-11). With only `stated`
writable, a write can never weaken a row's provenance, so the earlier rule
against that has nothing left to refuse.

**Sentiment and openness are both required, because the pair is the entity's
point.** `data-model.md` keeps `sentiment` and `open_to_more` apart so that "meh on
Magritte, but open to learning more" is writable at all; a tool taking sentiment
and defaulting openness would put a default in the way of the one sentence the two
fields exist for, and the default that reads as safe — don't offer more — is the
one that silently blacklists an artist the curator asked to keep hearing about.

**Annotations:** `title` "Art taste", `readOnlyHint: false`, `destructiveHint:
true`, `openWorldHint: false`. Destructive because `delete` drops a judgment and
`set` overwrites one, and neither is recoverable — unlike `art_catalogue`'s
`archive`, which is annotated non-destructive precisely because `restore` exists.
Closed-world because nothing here leaves the machine.

### The arity of the three write actions (settled at build, 2026-08-03)

The rules above specify what these actions *mean*; their argument shape was left
open and is recorded here rather than only in a schema.

**`set_verdict` judges one work per call.** "Requires explicit work ids" is
satisfied by there being no action that omits one — a batch parameter would
satisfy it too, and one call per work is chosen because the payload differs per
work (an `artwork_id`, a minted artist, its near-misses) and a batch result would
either flatten those or invent a per-item envelope this surface has nowhere else.
The accepted cost is the friction the security section already accepts: accepting
a good run's whole output is one call each. A UI's select-all sends the ids either
way.

**`set_canonical` and `reject_image` take an `image_id` and no second id.** An
instance already carries its work, so accepting a `work_id` beside it would create
a pair that can disagree and a rule about which wins — for an argument the caller
would have to fetch anyway. `list_images` is where an `image_id` comes from, which
is also the call that shows the picture being judged. `set_canonical` also takes
an optional `rationale`, which is not an identifier but the curator's reason: it
is persisted on the instance and carried onto the `Source` at promotion, so why
this scan was chosen survives into the catalogue. HTTP's `/verdict`
takes an `image_id` too, so that New arrivals can hold a Keep of another scan for its
*Undo* and then send one act; an agent holds nothing and makes the two calls. `reject_image` takes no reason,
and that asymmetry is deliberate — "this one" is a judgement worth keeping, while
"not this one" is followed by a re-search whose result is the record.

### `sources` is its own action, not a field on `get` (settled at build, 2026-08-03)

`art_catalogue` had no way to read where a catalogued work came from. The gap was
not an unbuilt action but a missing one: the table above listed none, so `get`
returned artwork fields and the resolved artist, and `url`, `provider`,
`rights_status`, `is_primary`, `confidence`, `selection_rationale` and
`last_fetch_status` were unreachable over MCP while `GET /api/works/{id}` had been
returning them to the browser all along.

The blind spot opened exactly at acceptance. Before it, scans are inspectable via
`art_review(list_images)` under a run's `work_id`; the promotion that mints an
`Artwork` re-keys them by `artwork_id`, and at that moment they left the surface.
So an agent could not say which source is primary or whether the last fetch failed
— and `retry_acquisition` would have acted on a source its caller could not read.

**Two shapes were available and the round trip is not what decided it.** Folding
`sources` into `get`'s result is *Additive* under the compatibility table below, so
it was compatible and would have cost no extra call. It was rejected because `get`
is the payload every list-then-detail hop pulls, and provenance is not what that
hop is for: rights, fetch status and primacy are acquisition-time concerns, read
when a caller is about to act on a source, not when it is reading a title and a
date. Fattening the common read to spare a call on the rare one is the wrong trade
in a surface whose § Token budget is a standing constraint.

**It reads through `CatalogueService.list_sources()` — the same service method the
browser detail view already uses.** No second projection of "a work's sources"
exists, which is the service-layer norm doing its job: the two surfaces cannot
drift because there is nothing to drift.

### Why not split reads from writes

Anthropic's connector Directory review criteria require read and write tools to be
separate, and would reject a tool that multiplexes both. **That rule is not binding
here** — this product will never be listed — and the operator's own servers
demonstrably do multiplex (`gh_canvas` carries `add`/`delete`/`move` alongside
`list`/`info`).

The mechanism behind the rule is real, though: a multiplexed tool cannot honestly
declare `readOnlyHint: true`, and Claude Code auto-approves read-only tools while
prompting on everything else. For a single operator that cost is retired by
allowlisting the server once.

What remains worth isolating is not reads-versus-writes but **the operation that
spends money**, and that falls on a tool boundary anyway: `art_discovery` is the
only tool with a cost, so it can be gated independently without splitting anything
else. Note the consequence — because MCP annotations are per *tool*, not per
action, an operation needing its own confirmation must be its own tool. That is the
real constraint on how far consolidation can go.

> **Corrected 2026-08-03, when the mat engine landed: `art_discovery` is no
> longer the only tool with a cost.** `art_catalogue(action='set_mat_color')`
> asks a vision model whenever it is given no `hex_rgb`, at about $0.000063 a
> call — **and so does `action='regenerate'`, for a work that has never had a
> mat**. That second path was missed when this block was first written and two
> Critic reviewers found it independently: a work cannot be rendered without a
> mat, `acquire` does not prepare, so the first `regenerate` on every acquired
> work is the paying one. It is the *normal* case, not an edge, which is what
> made the omission worth correcting rather than footnoting. Both actions now
> report `cost_usd` on every answer, including the zeroes. The paragraph above is left standing because its *reasoning* survives
> intact and only its premise moved, and because the reasoning is what a reader
> needs: a boundary is worth drawing where an operation needs its own
> confirmation.
>
> **A mat call does not need one, and the difference is four orders of
> magnitude.** A discovery run is the operation with a priced estimate and
> its tier, a run handle, a stored estimate and a monthly ceiling behind it; a mat call is a
> fraction of a cent spent on one work at the curator's explicit request, and
> re-preparing an entire collection spends nothing at all because a work that
> already has a mat keeps it. Splitting `set_mat_color` onto its own tool to
> carry an annotation would buy a confirmation prompt nobody wants and a seventh
> tool on a surface this artifact argues should be small.
>
> **What did have to change is `openWorldHint`.** `art_catalogue` declared a
> closed world while `retry_acquisition` was already fetching arbitrary museum
> URLs — understating it to every client that reads the hint, since Chunk 18A.
> It is now `true`. The lesson generalises past this instance: an annotation is
> per tool, so **adding an action can falsify a flag the tool has carried
> correctly for months**, and nothing about the new action's own code review
> would look at that flag.

### Argument shape

**`action` first and required; every other parameter flat and optional.** Not a
discriminated union — the union of all actions' parameters is *flattened* onto one
schema, with per-action validation at dispatch. hallucinote's rationale for this is
worth carrying: a nested `params: {...}` envelope is agent-hostile, and a wire-level
discriminated union forces callers to widen to `str` anyway because the valid set is
runtime data.

**The tool definitions are generated from a registry, not hand-maintained.** One
record per action carries its description, parameters, example, and tips; the wire
schema, the argument validation, the `help` output, and the error messages are all
derived from it. This is what makes them provably consistent instead of consistent
by discipline, and it is the single most transferable thing from the operator's
existing servers.

### Help is an action, not a tool

**Every tool answers `action='help'`**, returning its action menu with per-action
required/optional parameters, a worked example, and tips. It must work with no other
arguments and without touching the catalogue.

Two reasons this beats a dedicated `help` tool: it keeps the tool count down, and —
because help is generated from the same registry as the schema — help cannot drift
from the contract. There is also a hard client constraint behind it: **Claude Code
truncates tool descriptions and server instructions at 2KB each**, so the description
cannot carry the detail. Put the action menu in the description and the depth behind
`help`.

**The budget is 2,048 bytes, measured in UTF-8** (`DESCRIPTION_BUDGET_BYTES` in
`arrt/src/arrt/mcp/registry.py`; `test_every_description_fits_the_clients_budget`
reads it off the wire). It is the client's truncation limit, not a number this
repository chose, so a tool that outgrows it is split or shortened, never given a
larger one. Measured at the wave 2b break (2026-11-20): `art_display` 1,999 bytes,
`art_discovery` 2,046, `art_theme` 1,023, `art_players` 1,272. After Chunk 53's
additions the same day: `art_discovery` 2,046, `art_display` 1,999, `art_catalogue`
1,999, `art_review` 1,367, `art_players` 1,272, `art_theme` 1,023, `art_watches`
862, `art_settings` 854, `art_taste` 669, `art_spend` 502; the edge is held
by `test_the_budget_is_met_at_2048_bytes_and_broken_at_2049`. With `set_dark_hours`, `about`, `logs` and `tasks` (2026-12-22),
`art_display` measures 2,044 bytes, room made by tightening its own lines ("a
named wall" is "a wall"), none of what an action's line says dropped. `art_wander` (2026-12-23)
measures 1,036 bytes.

## Inputs & Outputs

**Provenance binds.** Tool results must carry enough for the curator to reconstruct
what an agent did. A `DiscoveryRun` records `initiated_by`, every candidate work
carries its `rationale`, and every candidate image carries its
`selection_rationale` — so "why did forty Dalí candidates appear, and why this scan"
is answerable after the fact, not just during.

### Images are returned inline, and this departs from the operator's other servers

**Decided 2026-07-19.** `art_review` returns candidate thumbnails as image content
blocks.

This is a deliberate departure worth recording, because both of the operator's
production MCP servers do the opposite: cordyceps writes captures to disk and
returns `{filePath, width, height, hint: "Use Read tool to view image"}`;
hallucinote returns absolute paths to its audio captures and reports. Neither ever
emits an image block.

**That pattern does not transfer, because both of those servers are local.**
cordyceps binds `127.0.0.1`; hallucinote is stdio. A returned path works because
client and server share a filesystem. Ours do not — the curation host is reached
over the network, so a path it returns is meaningless on the client. Worse,
it fails by returning a plausible-looking result the client cannot act on.

This requirement is not a preference. `product-brief.md` makes "a curator never
accepts a work without having been shown its image" a success criterion (amended
2026-07-20 — over MCP the enforceable claim is that the image was present in the
transcript; see `security-model.md` § Content Appropriateness), and the review
gate's whole justification is content appropriateness — which only a person
looking at the picture can judge. Inline thumbnails are what make that possible
at all on this surface.

### Token budget

Claude Code caps MCP tool output at **25,000 tokens** and warns above 10,000. A
server may raise its own ceiling via `_meta["anthropic/maxResultSizeChars"]` up to
500,000 characters, but **that applies to text only — images do not benefit.**

Image cost is approximately `(width × height) / 750` tokens:

| Thumbnail | Per image | × 40 works |
|---|---|---|
| 256×256 | ~87 | ~3,500 |
| 400×300 | ~160 | ~6,400 |
| 512×512 | ~350 | ~14,000 |

**Thumbnails are capped at 400px on the long edge**, which keeps a full 40-work
batch comfortably inside the budget. That resolution is sufficient for the judgement
the gate exists to make; it is *not* sufficient for judging mat colour, which
happens after acceptance on a real screen.

**Measured at build, 2026-08-03 — and the text turned out to be half the bill.**
A full 40-work page costs about **10,200 tokens**: 6,400 of picture, exactly as the
table above predicts, and **3,800 of text**. The first shape of the listing put the
text at ~7,000, which took the page past 10,000 with the images alone still inside
it — so the row was narrowed to what a caller needs in order to *choose*, and the
instance record moved behind `list_images`. The lesson generalises past this
surface: a cap sized from the pictures alone is not a cap, because the rows scale
with the same batch and nothing was watching them.

**Two thresholds, held with two different knobs.** Above 25,000 the client
truncates — which takes the *pictures* and leaves the rows, turning this surface
into the metadata listing `security-model.md` § Content Appropriateness forbids —
while above 10,000 it merely warns. So the page **ceiling** is 40, sized against
the hard cap and served to any caller who asks for it; the **default** page is 30,
about 7,700 tokens, sized so a caller who asked for nothing never trips the
warning. The remaining 2% overshoot at the ceiling is deliberate: closing it means
dropping `resolution_status` or `instances_held` from the row, and both carry the
distinction between "nothing was found" and "we could not look".

**The row gains `confirmation` (2026-10-07, #276)**: `confirmed`, `unconfirmed`
or `unknown`, whether a source confirms the work exists (`data-model.md`
§ CandidateWork, `source_confirmed`). A proposed work's is read off the sources
themselves, and never from what the model said of them (#478). On every candidate work, in the browser's
`CandidateWorkOut` and in the MCP work summary alike. **Within each resolution
group the listing now orders confirmed, then unknown, then unconfirmed**, each by
title, so a title the model may have invented is never the first card judged.
Not re-measured against the token budget: one short enum per row.

**The row gains `unresolved_reason` beside `resolution_status`** — which kind of
nothing, null unless the work is unresolved, **with the one exception
`data-model.md` § CandidateWork records: a row whose attempt predates the
column reads null beside `unresolved`.** The column was added nullable and
existing files are widened without backfill, so a null there means "this
attempt happened before the reason was recorded", never "no reason applies". It
is a short enum and it is the answer to the question `resolution_status` raises, so
a caller that has one and not the other has to fetch each work to act.

**Re-measured when it was added, 2026-08-04, because the figures above were taken
without it.** A full 40-row page is now **10,522 tokens** — 6,400 of picture,
unchanged, and **4,122 of text**, up from 3,800. The default 30-row page is
**7,933**, against the 10,000 the client warns at. Both thresholds still hold and
neither cap moved; the field cost about 8 tokens a row, which is roughly a third of
the headroom the default page had. The two budget tests in
`tests/integration/test_review_surface.py` assert each figure against its own
threshold on a live server, so this is a measurement with a mechanism behind it
rather than a number in prose — the next field added to this row fails there before
it costs a curator their images.

**The row also carries `provenance`** — whether the model named this work or a
wired collection offered it (`data-model.md` § CandidateWork). It is on every row
rather than only on offered ones, because a label that appears sometimes is one a
reader learns to stop looking for, and the whole value of the distinction is that
a curator can trust it without checking.

**Re-measured again when that field was added, 2026-08-04.** A full 40-row page is
**10,842 tokens** — 6,400 of picture, still unchanged, and **4,442 of text**, up
from 4,122. The default 30-row page is **8,173** against the 10,000 warning. So
this field cost about 8 tokens a row, the same as the last one, and both
thresholds still hold with neither cap moved. **The pattern across two additions
is the thing to carry forward**: the pictures are fixed and every field lands on
the text, so the default page's headroom is what each one spends — it has gone
from 2,067 tokens to 1,827 across these two, and roughly seven more fields of this
size would exhaust it. The next addition should say what it displaces rather than
assume there is room.

**Two fields were added 2026-08-10, and they displace nothing because they were
spent from the headroom — not because anything was deleted to pay for them.**
`offered_for_artist` and `offered_artist_matched` (issue #95) are a **net add of
two keys on every row**. An earlier draft of this paragraph claimed they were
paid for by shortening `rationale`; that was wrong on its own terms, since
`rationale` is not in this row at all (`_work_summary`'s docstring says so), so no
deletion here funded anything.

**`offered_by` was added 2026-10-08** (on the HTTP work and this row alike): the
source that offered an offered work, by provider id, recorded at the offer and
null on every other work. A Get's page names the offering museum from it, which
it cannot take from the work's scans once the first is turned down. One more
key, null on most rows, so the same order of cost as the pair above.

**What that costs, by the rate this section already establishes rather than by a
fresh count.** The two additions above measured ~8 tokens a row each. These two
are a null pair on every proposed row and an artist name plus a small integer on
offered ones, so the same order applies. On the precedent rate the default 30-row
page moves from **8,173** toward roughly **8,650**, against the 10,000 warning —
still inside it, with headroom falling from 1,827 to something near 1,350.
**Stated as an estimate, and it is not a measurement**: the runs that would
produce one are the operator's, and the number above should be replaced with a
counted one the next time a full page is measured.

**The headroom sentence above still governs, and now bites sooner.** At this rate
roughly four or five more fields of this size exhaust the default page's room,
not seven. The next addition should say what it displaces and mean it.

**Image content blocks correlate by position and by nothing else.** The protocol
gives a block no identity, and a result's blocks are only the instances that had a
local copy — so block *n* is not row *n* the moment one preview is missing. Every
row therefore carries `image_block_index`, null when it contributed no block, and
every result that carries pictures says so in its notice.

**`list_images` is capped at 12 instances, and it is the third capped result on
this surface** — a work's scans accumulate across every re-search, rejected ones
stay as the record of a judgement, and the growth is driven by a curator asking
for something better rather than by anything that stops. Measured 2026-08-03: a
full card is about **3,600 tokens**, 1,920 of picture and 1,700 of text.

**It offers no paging, and that is a different decision from the page's.** The
still-choosable instances get first claim on the card's slots, so a truncated card
omits scans the curator has already turned down, and reaches choosable ones only
once those alone outrun the cap. **The invariant is not that what fell off ranks
lowest — it is that nothing omitted is both choosable and better than what is
shown.** Those differ, and only the weaker one is true: once the choosable scans
fill the card no refused scan is on it at all, and a refused scan is typically the
*highest*-confidence one there is, since being the best on offer is why it was
offered and turned down. A notice claiming the omitted scans rank below the shown
ones is therefore false in exactly that state. It names the two kinds of omission
separately instead, which is also what makes an offset not worth having — unlike a
page, where what falls off is arbitrary and paging is the remedy.

**The rows keep the store's ranking, and the notice must not imply otherwise.**
Filling by preference and ordering by rank are different operations: a card can
legitimately read [choosable, refused, …, choosable], so a sentence promising the
choosable ones "first" would send a caller to the top of a list where the
alternate they want sits last. Which scans are still open is a per-row fact and is
reported as one.

Truncation is always explicit. A result that omits rows says so and says how many —
never a silent cut. Where the action takes an `offset` the notice names paging as
the remedy; `art_discovery(action='status')` deliberately does not, because it has
no offset to point at — `art_review(action='list_works')` is the paged listing it
defers to — and `art_review(action='list_images')` does not, because paging its
list would be an affordance pointing the wrong way.

**Every cap on this surface is measured by a test, not argued in prose.** The
reason is recorded above: the page cap was first sized from its images alone, and
the rows — which scale with the same batch — came to nearly as much again.

### Long-running operations: start, then poll

**Discovery must not block.** `art_discovery(action='start')` returns a run handle
immediately; `action='status'` polls it.

Three client facts force this, all verified rather than assumed:

1. **MCP's own Tasks primitive is unusable here.** SEP-1686 landed in spec revision
   `2025-11-25` marked experimental, and Claude Code closed the request to support
   it as *not planned*. Declaring `execution.taskSupport: "required"` would break
   Claude Code outright. `"optional"` is safe and forward-looking; `"required"` is
   not.
2. **Claude Code aborts a call that goes silent.** No response and no progress
   notification for 5 minutes on HTTP transport ends the call.
3. **A call still running after 2 minutes is auto-backgrounded** by Claude Code
   (≥ 2.1.212). Start-and-poll is correct either way, and does not depend on that
   version.

hallucinote reaches the same conclusion independently and supplies a calibrated
number: its status action long-polls for 45s, sized to sit under a 60s tool timeout.

> **Built 2026-08-02, and the hold is keyed on work in flight rather than on the
> run's state.** The obvious implementation — hold while the run is in a
> process-held state — was written first and was wrong in a way worth recording,
> because it looked right and failed silently. A run's status can name a phase
> that *nothing in the current build advances*: after phase 1 lands a work list,
> a run sits in `resolving_images` because that is truthfully where it is, and
> image resolution is a later chunk. Every `status` call on such a run waited out
> the full 45 seconds to report something that had been true for minutes, and the
> only symptom was a slow surface.
>
> Asking instead whether *this process has the run in hand* is both correct and
> the one formulation that cannot go stale: a phase this process does not run is
> a phase it does not register, with nobody having to remember to say so. It also
> answers `interrupted` correctly for free — after a restart nothing is in flight,
> so the call returns at once.
>
> **The whole dispatch moved off the event loop** to make the hold safe
> (`mcp/server.py`; since audit wave 3, 2026-11-25, on a pool of MCP's own,
> `MCP_CALL_THREADS` (16) in `arrt/src/arrt/services/threads.py`, where it was
> asyncio's default executor, shared with Ask, so eight held calls on a four-core
> machine made the ninth MCP call and an Ask reply wait; Ask has its own,
> `ASK_CALL_THREADS` (8), and a call that finds its pool full waits and writes
> `tool_call.queued`, `observability-strategy.md`). A 45-second hold on the loop would
> stop every other request in the process, the browser surface included. The
> synchronous service layer was already reached this way from HTTP, because
> Starlette runs a synchronous endpoint in a worker thread, and the catalogue is
> built for it — one connection behind a reentrant lock.

> **Amended 2026-07-20 — a "must" withdrawn.** Point 2 previously continued: *"So
> the server **must** emit `notifications/progress` during phase 2 — this is what
> keeps the connection alive, not a nicety."* That is withdrawn on two findings from
> reading the SDK.
>
> **It can silently do nothing.** `Context.report_progress` no-ops when the client
> did not send a `progressToken` (`mcp/server/fastmcp/server.py:1170-1173`). A
> keep-alive that depends on client behaviour we do not control, and fails
> invisibly, cannot be the thing a design rests on.
>
> **It is unnecessary.** The run handle returns immediately, so the only long call
> is the status long-poll capped at 45 s — nowhere near either threshold. Nothing
> is ever idle long enough to need keeping alive. The start-and-poll shape was
> already doing the whole job.
>
> Corroboration: neither of the operator's production servers emits progress
> notifications at all. hallucinote backgrounds work behind a blocking `status`
> action; cordyceps is stateless JSON with no SSE stream, so mid-call
> server-to-client notifications are structurally impossible there. Both reached
> polling independently.
>
> Progress notifications remain **permitted as a UX nicety** where a client does
> send a token. They are not a correctness dependency, and nothing may be designed
> as though they were.

### `estimate` answers two different questions, by arity

**Specified 2026-08-02.** The action appeared in the surface table from the start
and its behaviour was never written down. Every artifact frames the estimate as
*post*-phase-1 ("the moment phase 1 finishes, the work count is known and the
phase-2 cost is computable"), which left `estimate` with nothing to return when
called before a run exists — while issue #12 simultaneously requires a "pre-run
estimate" that phase-1 searches count inside. Both are real, and they are two
questions:

- **`estimate` with no `run_id`** — "what will it cost me to ask this?" Returns the
  **phase-1** figure: one model call plus the flat phase-1 search allowance. It is
  computable before anything runs, which is what makes it the number shown at the
  point of decision. Bounded rather than typical, per the cap.
- **`estimate` with a `run_id`** — "what will it cost to resolve what I found?"
  Returns that run's stored `estimated_cost_usd`, the **phase-2** figure. **That
  figure is zero as of 2026-08-02**, when phase 2 was built against museum APIs:
  they are open and unmetered, and whether a result is the requested work is
  decided locally, so resolving a work list makes no model call and no paid
  search. The action, the arity and the stored value all stay — a zero that a
  caller can read is the answer to the question, and the `basis` alongside it says
  *why* it is zero so it cannot be misread as a missing estimate. **The approval
  gate is unaffected: it fires on the work count and never was on the price.**

Both are *read-only and free*. `estimate` is the one `art_discovery` action that
spends nothing, which is worth stating explicitly on the tool that is otherwise
defined as the one that spends: an agent must be able to price an intent without
committing to it.

The phase-2 figure is **stored, not recomputed on read**, for the same reason
`approval_required` is stored — prices and caps are configuration, and a run
reviewed later must still report the estimate it was actually authorised against.

> **Built 2026-08-02, with one thing settled that this section had left open.**
> The phase-1 figure has to come from *somewhere* before any engine exists, and
> the answer is arithmetic over deployment values — the assumed per-run token
> basis at the configured prices, plus the flat phase-1 allowance at the
> configured search price. So `estimate` reaches no engine, which is what makes
> it answerable on a deployment where discovery itself is not wired up, and is
> the sharper form of "free": it is not merely unbilled, it is incapable of
> spending.
>
> **Refusing is part of the contract too.** `estimate` with a run id that has not
> finished phase 1 is refused rather than answered with a zero or a null — there
> is no work count yet, so there is no figure — and the refusal names the
> run's state and points at the no-argument form.

> **A run reports how its intent was read (added 2026-08-02).** Every payload
> carrying a run carries `strategy` beside the verbatim `intent`: one or two
> sentences, in the engine's own words, on what it took to be in scope and what
> it searched for. It is `null` until phase 1 finishes, because nothing has read
> the intent yet, and it stays `null` on a run whose engine offered no account.
>
> The two fields answer different questions and neither substitutes for the
> other. A work list is judged against the *reading* of a request rather than its
> wording, so "you asked for recent, I took that to mean 2026 prize winners" is
> what makes a surprising list explicable instead of merely wrong — and a curator
> who disagrees with the reading can decline at the gate rather than working
> through works that were never going to match.

> **A run names the Watch that started it (added 2026-11-09, `build-plan-watches.md`).**
> Every payload carrying a run carries `watch_id`: the Watch whose scheduled pass
> started it, or `null` for a run a person or an agent started. It may name a
> Watch deleted since. The client says such a run is a Watch's on its Get and
> Review, and names its kind *Get from a Watch* where runs are listed.

> **A run says why its worker ended it (added 2026-10-05, #207).** Every payload
> carrying a run carries `end_reason`: on `failed` and `halted_by_budget`, the
> sentence the worker composed when it ended the run, stored with the ending in
> the same write; `null` on every other ending, and on a run that ended before
> the field existed. It is prose for a reader, never a code to branch on, and it
> sits beside the terminal state rather than replacing it: the state says which
> response is right (constraints 1 and 3 under § Error Model), and the reason says
> what to investigate. A halt's reason quotes the provider's refusal, which names
> the limit that refused; a request the provider declined as unaffordable fails
> the run instead, and its reason carries what was asked for against what was
> left. A fault nothing anticipated
> records a fixed sentence pointing at the server log and never the exception's
> text, for the reason stack traces stay out of tool results. The MCP `status`
> notice for a failed run names `end_reason` when it is set, and the log only when
> it is not.

### Partial success is the normal case

A run that resolves 34 of 40 works succeeded partially. Bulk actions return a
per-item breakdown rather than a single verdict — the shape cordyceps uses for its
bulk operations: `{success: failed == 0, changedCount, failedCount, results[],
error}`, where `results[]` carries a per-id outcome. Unresolvable items are
*reported as failures*, never silently skipped.

## Error Model

**Envelope: decided 2026-07-19.** Errors are returned as **tool results with
`isError: true`**, never as JSON-RPC protocol errors — with one exception: an
unknown *tool* stays a protocol error, because the client addressed something that
does not exist. Everything past that point concerns a known tool, and a known tool's
failure is information the model should be able to act on. The MCP specification
supports this directly: execution errors are meant to "contain actionable feedback
that language models can use to self-correct and retry", and clients SHOULD feed
them back to the model.

> **The unknown-tool exception is retired, 2026-07-27, on building it.** It is
> not implementable on the official SDK: `Server.call_tool`'s request handler
> wraps the registered function in an unconditional `except Exception` and
> converts anything raised into a normal `CallToolResult(isError=True)`
> (`mcp/server/lowlevel/server.py`, 1.28.1). No exception survives that
> boundary, so a protocol error cannot be raised from the point a tool name is
> first seen. Independently confirmed in `3tears`' changelog, which records the
> same behaviour *"confirmed directly against that dispatch path, not just by
> reading its source"* after it swallowed a graph interrupt.
>
> **What ships instead:** an error result naming the unknown tool and
> enumerating every tool the server has registered — `[known.name for known in
> TOOLS]`, so the list is whatever is declared on the day rather than a number
> written here. *(This read "the five real names" until 2026-08-11 — Critic R-10 —
> which was the third stale tool count in this artifact and the only one stating
> what a shipped payload contains. Between 2026-08-11 and
> 2026-08-12 "registered" was not the same set as § The surface, `art_taste` being
> designed and undeclared; it shipped on the 12th and the two sets agree again.)* The same
> teach-don't-guess shape as every
> other error here. The exception's own reasoning is what makes this cheap: a
> client only calls names `list_tools` returned, so the case is defensive
> rather than live. Stated as a retirement rather than quietly implemented
> differently, because a future reader finding the old rule would otherwise
> take the code for a bug.

`isError` is **derived from the payload**, not set by hand at each call site — a
result is an error iff its `success` field is boolean `false`. Both of the
operator's servers do this, and the reason is that a hand-set flag drifts from the
body it is supposed to describe.

> **Implemented as the negative — "an error unless `success` is boolean `true`"
> (2026-07-27).** The two readings agree on every payload this surface produces,
> because the two constructors always set a boolean; they differ only on a
> malformed payload with no `success` at all, and there the negative form fails
> closed. That case is a defect, and reporting a defect as a success is this
> codebase's existing failure shape — `upload_file` catches every exception,
> records a null content id, and returns with success set. Rule 4 below forbids
> exactly that, so the derivation obeys rule 4 rather than the letter of the
> "iff".

### Errors teach

Every error carries four things: **what was wrong**, the **enumerated valid set**,
a **correct example**, and a pointer to `action='help'`. Worked shape:

```json
{ "success": false,
  "error": "Unknown action: 'aprove'",
  "valid_actions": ["list_works", "get_work", "set_verdict", "..."],
  "example": "art_review(action='set_verdict', work_id='...', verdict='accepted')",
  "hint": "Use art_review(action='help') to see all actions with their parameters." }
```

**No fuzzy nearest-match suggestions.** Neither production server implements "did
you mean" — there is no Levenshtein or close-match logic in either. The substitute
is always to enumerate the full valid set inline, which is more useful to a model
than a single guess and cannot mislead.

**Log the full exception operator-side; ship the message only to the client.**
Stack traces are for the journal, not the tool result.

**These constraints were already decided and continue to bind:**

1. **`halted_by_budget` is a distinguishable outcome, not a generic failure.** An
   agent must be able to tell "you are out of money" from "the fetch failed" —
   the first means stop, the second means retry. Collapsing them makes a spend cap
   that fails closed behave, to an agent, like a transient error worth retrying.
2. **Partial success must be expressible.** Partial dezoomify tile fetches are
   normal, and a run that acquires 30 of 40 works succeeded partially. An
   ok/fail binary would force one of two lies.
3. **`interrupted` is distinguishable from `failed`, for the same reason (added
   2026-07-20).** A run reported as `interrupted` was stopped by a curation restart
   or OOM kill; a run reported as `failed` hit an error. **The correct caller
   response differs** — re-run the first unchanged, investigate the second — which
   is exactly the discriminator test this contract already applies to
   `halted_by_budget`. An agent that cannot tell them apart will either retry a real
   fault forever or escalate a routine deploy restart as a bug. `status` and
   `list_runs` therefore return the terminal state itself, never a collapsed
   ok/error flag.
4. **Never report success on a failed operation.** This is the product's existing
   defect pattern — `upload_file` catches every exception, logs, and returns
   having recorded a null content id while the retry loop sets `success = True`.
   The contract must make that shape impossible rather than merely discouraged.
5. **Errors are typed and specific.** A broad catch at a tool boundary needs
   `# prawduct:allow prawduct/broad-except -- reason`.

## Versioning

**Decided 2026-07-19: no version negotiation. Tool names are a frozen contract;
actions are the unit of evolution; changes are additive-only.**

This decision was **reopened, not silently amended**. The original — no versioning,
internal-only — carried the revisit trigger *"any consumer not deployed from this
repo"*, and the MCP requirement fired it the same day it was written. Preserving
that history matters: the trigger doing its job is the evidence the mechanism works.

### Why no scheme

**The specification has nothing to offer here.** Tool semantic versioning (SEP-1575,
proposed 2025-09-29) remains a dormant proposal, sponsored by nobody and adopted
into no spec revision. There is no standard for versioned tools to conform to, so
"adopt the standard" is not an available choice.

What the protocol *does* provide is `notifications/tools/list_changed`, which Claude
Code honours by refreshing its tool list automatically. Combined with the fact that
every client here is the operator's own, that makes evolution genuinely cheap — a
breaking change is recoverable in a way a public API's would not be.

### The rules

| Change | Verdict |
|---|---|
| Add a tool | Additive. Safe. |
| Add an action to a tool | Additive. Safe. **This is the intended growth path.** |
| Add an optional parameter | Additive. Safe. |
| Add a **required** parameter | Breaking. Add it optional with a default instead. |
| Add a field to a result | Additive — readers tolerate unknown keys, the discipline `3tears` already uses for its `--json` envelopes. |
| Add a **value** to a result field that reads as an enum | Additive, **on the condition that the new value's own meaning is carried in prose beside it** — see below. |
| Remove or rename a **tool** | **Not permitted.** |
| Remove or rename an **action** | Breaking. Announce, then retire with the retirement noted inline at the old name's site. |
| Change a tool or action **description** | **Treat as breaking.** |
| Change the prose of a result's `notice` | Additive. Not a description — see below. |

**On the `notice` row — ruled by the builder on 2026-08-17, mid-chunk, when
subject–verb agreement was corrected across nine sentences in `_run_notice`.**
That change edited prose that ships to every external client, and the plan it was
built under recorded "Artifacts consumed: none" — so the question of whether it
crossed this boundary had no recorded answer, and the next builder editing a
notice would have had to guess.

**Whose ruling this is.** Every other ruling in this document is the operator's,
and this one is not. It was taken to unblock the change that raised it and stands
until the operator rules otherwise. Naming the author here rather than only in
the change log is the point of this paragraph: a rule written in the document's
own voice reads as settled by nobody, and nobody is who a reader cannot argue
with.

The answer is that it does not, and the reason is the same property the enum row
above already leans on: **a description is switched on, a notice is relayed.** A
client chooses a tool by its description, so changing one changes what gets
called; a client hands the notice to a reader — a human or a model — so changing
one changes only what that reader is told. That is what makes "the new value's
meaning is carried in prose beside it" a workable condition at all: if callers
parsed the prose, prose could not be the escape hatch for a growing enum.

**Two things this does not license.** A notice that stops saying something a
caller was told to act on is a removal, not a rewording — the retirement rule
applies. And a notice is not a place to put a fact with no field behind it: the
prose accompanies the structured result, it does not substitute for it.

**On the enum row, added 2026-08-04 when `acquire` first grew a value.** The table
had no verdict for this and the answer is not the same as adding a *field*. An
unknown key is ignored by a reader that does not know it; an unknown **value** in a
key the reader already switches on falls through every branch it has, so the caller
carries on as though nothing happened — which is the failure mode
`retry_acquisition`'s new `kept_held` would produce exactly when it matters, a
curator told nothing while their re-fetch was refused. It is Additive only because
this surface pairs every outcome with a `notice` in prose, so a client that
understands no outcome values at all still relays a sentence saying what happened.
**A result field that reads as an enum and has no prose companion cannot grow a
value additively** — give it the companion first.

> **A related correction, same date.** `retry_acquisition`'s tip said *"A failed
> attempt replaces nothing — the work keeps whatever image it already held."* That
> was true and was read as more than it said: paired with the tip above it
> recommending retry *after a partial fetch*, it implied retrying was safe, while a
> partial re-fetch overwrote a complete master. The tip now states what the code
> enforces. By the last row of the table this is a breaking description change, and
> it is made anyway: the alternative is keeping wording whose plain reading is false,
> and the compatibility rule exists to protect callers rather than to preserve
> sentences that mislead them. (The behaviour it now describes is constraint 16 in
> `data-model.md`.)

> **`retry_acquisition` stops fetching in the call, 2026-10-02** (the builder's
> recommendation in `build-plan-after-review.md`, unopposed by the owner; Chunk 02).
> It now queues the work and answers with the work's queue state, and the fetch's
> outcome is read afterwards from `get`'s `acquisition` and from `sources`. A
> behaviour and description change, so breaking by the table, and made because the
> old shape broke a rule the owner set for the Pi: one fetch at a time. A tiled
> fetch may run half an hour, and a synchronous retry would have run beside the
> queue's own. Its `outcome`, `detail`, `relative_path`, size fields and the
> per-outcome notice (a partial fetch "has gaps; retrying may complete it") went
> with it; `sources` still reports a partial fetch as `partial_tiles`. The
> deployment faults' remedies moved from this binding's `except` clauses to
> `DEPLOYMENT_REMEDIES` in `library/acquisition/service.py`, which the queue's
> pause carries to every surface. Annotated at the action in `mcp/tools.py`, and
> announced to the operator in the PR.

> **Re-searching is said to cost nothing, 2026-10-02** (Chunk 05b). The tips of
> `art_review`'s `want` and `reject_image` and of `art_discovery`'s
> `resolve_images`, the notices `want`, `resolve_images` and the review's
> nothing-choosable listing return, the double-submit refusal, and the server's
> instructions said a re-search "spends", is "the call that spends money", or
> "would pay twice"; they now say it costs nothing, or would search twice. It costs nothing today
> (§ Rejecting an image does not re-search). By the table, a description change
> is breaking; it is made because the old wording told an agent to ration a free
> call. The server's instructions now say `art_discovery` is the only tool that
> spends money in amounts worth authorising, as its own summary already did.

> **`resolve_images` says *wanted works*, 2026-10-02** (Chunk 02, carried from
> Chunk 03's review). Its description read "works whose instances the curator
> turned down", and its example "a work_id awaiting a better image". Since
> `want` can mark a work wanted with no scan at all, and its answer sends an agent
> here, the text now says "wanted works, with or without a scan", and the example
> takes an id from `art_review(action='list_wanted')`. The behaviour is
> unchanged; by the table a description change is breaking, and it is made because
> the old wording would steer an agent away from re-searching a work that never
> had a scan. Annotated at the action in `mcp/tools.py`.
>
> **`look` and `source_plugins` shortened, 2026-10-08** (`build-plan-ask-agent.md`
> Chunk 02, recorded after the cumulative review of 2026-10-09). To fit six new
> `art_discovery` actions inside the description budget, `look` no longer says
> "of a work you do not hold", and `source_plugins`' package, version and what
> it provides moved from the description into a tip. Behaviour is unchanged: a
> `look` at a held work answers `held`, as it always has. Breaking by the table,
> and announced here and in the change-log's chunks 01 and 02 entry; no
> annotation at the actions.

> **The one break, 2026-11-20** (the owner's ruling 3 of 2026-11-19, "the MCP
> surface may break, once"; `build-plan-audit-wave-2b.md` Chunk 45). Every act on a
> wall is gathered on `art_display`, and every work id in a wall answer is
> `artwork_id`. **Measured first:** `art_display`'s description was 2,045 bytes; with
> the thirteen wall acts from `art_theme` beside its own actions it was 3,054; less
> its five client actions, 2,632; less those and its five assignment actions
> (`assign_wall`, `assign_display`, `add_label`, `remove_label`, `unassign_wall`),
> 2,173. So the plan's corrected DECISION took its second branch: the client and
> assignment actions moved, unrenamed, to a new tool, `art_players` (a tool added,
> none renamed or removed), and ten `art_display` menu lines and its summary were
> shortened to reach 1,999 bytes, none losing what tells one action from another
> (`not_again`'s was rewritten for its one scope; `art_theme`'s summary and
> `create`'s line now name `art_display` for hanging). What changed,
> name by name: the thirteen actions moved from `art_theme` to `art_display`; the ten
> moved from `art_display` to `art_players`; `not_again` lost `scope` (its `theme`
> value was `art_theme(action='remove')` under a second name; `every_wall` is all it
> does now, and its answer keeps `scope` and a null `left_theme`); `work_id` became
> `artwork_id` in `walls`' `display_state`, `display_state.last`, `last_shown` and
> `upcoming[]`, in `show_now`'s and `next`'s answers, in every scene answer's
> `walls[]` and in `not_again`'s `wall`; `status`' `display_plane_has_reported`
> became `has_reported`. **Not shims:** a moved action is refused where it was,
> naming where it went (`ToolRecord.moved`), a retired argument is refused naming
> what to send (`Action.retired`: `scope` on `not_again`, `work_id` on every action
> taking a Library work as `artwork_id`), and `help` lists each tool's moves. The
> menu shortenings are description changes, breaking by the table above, and made in
> the same break. `/api` keeps `work_id`, held to MCP by `WALL_RENAMES` in
> `test_surface_parity.py`. One thing the theme scope did that `remove` does not: it
> recorded a `work.left_theme` event in the wall's history; `remove` records none.

**Tool names never change.** hallucinote states the rule as *"stable surface — never
rename, only alias"* and enforces it at import time; cordyceps pins its seven tool
names in an explicit test whose comment reads *"a regression here silently renames
the entire MCP tool surface for every client."* Both learned it the same way:
cordyceps' one consolidation to unified tools required follow-up sweeps through
prompts, guides, and a stale tool count in its own documentation.

**That last row is the non-obvious one.** A description change alters tool-selection
probability even when the JSON Schema is untouched, so a "harmless wording fix" can
change which tool a model reaches for. This is sound reasoning rather than a
measured finding, and it is flagged as such — but it has a concrete consequence:
descriptions belong under the same review and evaluation discipline as schemas, not
treated as prose.

## Deprecation & Compatibility

**Announce, retire, and annotate — no compatibility shims.**

The asymmetry that licenses this: these MCP clients are **not** anonymous third
parties. They are the operator's own Claude Code sessions and the in-UI agent. A
breaking change means telling one person and updating one config, not a migration
window for strangers.

- **Retired actions are annotated inline** at the site that replaced them, naming
  what went and why. hallucinote does exactly this, carrying a ticket id in the
  comment and restating it in the tool description.
- **No compatibility shims for wire-shape breaks.** hallucinote's precedent is a
  strict version handshake with a documented per-call bypass, on the reasoning that
  the cost of a false positive (re-run the install) is tiny against a false negative
  (silent "unknown action" errors). That trade holds here for the same reason.
- **The 12-month deprecation window the MCP project uses for its own features is a
  precedent, not a rule that binds servers.** It is disproportionate for one
  operator and is not adopted.

## Surface Inventory & Stability Tiers

The MCP surface is the only one needing tiers. The HTTP API ships with its only
consumer and carries no obligation. The curation↔display contract is not
tier-less: it carries exactly one rule — additive changes free, a breaking change
bumps the manifest's major version, and display refuses an unrecognised major and
keeps the manifest it has. *(Corrected 2026-07-20 — this sentence previously said
both internal surfaces "ship with their only consumers", which is the retired
exemption's reasoning and must not be cited for the manifest contract.)*

> **Landed (wave 1, and wave 5 closed 2026-10-27).** The manifest contract keeps
> its one rule and has **a written schema as its authority**: JSON Schemas and
> example manifests, owned by this repository in `contract/` and released as the
> `arrt-contract` package, which Arrt Player pins by tag, so the two sides are
> tested against the same fixtures and not each its own reading.

| Element | Tier | Meaning |
|---|---|---|
| Tool names (every row of § The surface) | **Frozen** | Never renamed or removed. **Pinned by test from the day the tool is declared, and frozen by decision until then** — `FROZEN_TOOL_NAMES` in `arrt/tests/contract/test_mcp_surface.py` asserts set-equality against the live server, so it can only ever cover tools that exist. `art_players` joined it on 2026-11-20 with the one break (§ Versioning); no name was renamed or removed. Below the tool names, `arrt/tests/contract/test_mcp_break.py` holds every action, argument and result key to a recording of the surface before that break (`arrt/tests/fixtures/mcp-surface-before-the-break.json`), with the break applied, so a second one fails by name. `art_taste` was Frozen from 2026-08-11 and, for one day, was the one name nothing pinned; it shipped on 2026-08-12 and its entry joined that set with it. *(The row said only "Pinned by test" until 2026-08-11 — Critic R-16 — while widening itself to cover exactly the name the pin cannot reach.)* |
| `action` values | **Stable** | Additive; retirement is announced and annotated. |
| Required parameters | **Stable** | New ones must be optional with a default. |
| Optional parameters | **Additive** | May be added freely. |
| Result fields | **Additive** | Readers tolerate unknown keys. |
| Tool and action descriptions | **Stable** | Changing one is a behavioural change; see Versioning. |

### The HTTP surface, as built 2026-08-01

Recorded so "carries no obligation" is not read as "is undocumented". These
routes exist and are exercised end to end against a booted server by
`arrt/tests/integration/test_browser_surface.py`; nothing outside this
repository may bind to them, and they may be reshaped in any commit that reshapes
the client with them.

| Route | What it is |
|---|---|
| `GET /` and every page path in `UI_PATHS` (`arrt/src/arrt/http/pages.py`) | The client shell. Listed rather than globbed, so a mistyped `/api/...` 404s instead of returning HTML a client parses as JSON. `UI_PATHS` is the list, rather than a copy here, because it grew with every sidebar page and a copy was six paths behind it. |
| `GET /static/…` | The client: a stylesheet and a tree of ES modules under `app.js`, no build step. Every file, and the shell on every UI path, carries `Cache-Control: no-cache` (`pages.CLIENT_CACHE_CONTROL`, which says why): the modules import names from one another, so a browser holding any of them across a deploy can stop the client from starting. A `/static` file answers a conditional request with 304. **Added 2026-10-05.** |
| `GET /api/works` | A page of works, each with its fit verdict and image state. `sort` is `title` (the default), `artist` (by surname, as Library › Artists shelves them, then the folded whole name, then title; unattributed last) or `newest`, and orders the page only: the total and the facet counts describe the same set whatever the order. An unknown value is refused by name. **Two clean-up facets, added 2026-10-08** (`build-plan-lists-settings-and-scale.md` Chunk 06, #288): `fit`, repeatable, narrows to the works whose size is in a band named (`meets_minimum`, `below_minimum`, or `unknown` for a work with no master; anything else, a band retired on 2026-10-08 included, is a 400 naming it), and `not_on_wall=true` to the works no wall plays now, through the theme or selection hanging on it, less any kept off every wall. Every page carries `fits`, one `{value, count, selected, disabled}` per band in that order, and `not_on_wall`, one such option; each counted over every other filter but its own, as a facet is, and every other count (facets, themes, total) narrows by them. The binding composes them across the seam: the Library's `fit_bands` and Programming's `work_ids_on_walls` meet as id sets and the Library lists `within` the result (`architecture.md` seam rule 1). Additive. **A third, *Last shown*, added 2026-10-15** (`build-plan-shown-record.md` Chunk 03, #316): `shown`, one of `never`, `month`, `quarter`, `year` (30, 90, 365 days; anything else is a 400 naming them), narrows to the works no wall has shown in that period, the never-shown included in each; every page carries `shown`, one option per period in that order, counted the same way. Read from Programming's `last_shown_by_work` (`data-model.md` § Showing). The composition is `services/works_filter.py`, which `art_catalogue(action='list')` calls too: from the same date it takes `fit`, `not_on_wall` and `shown` and returns `fits`, `not_on_wall` and `shown`, closing a gap in which the tool surface had neither of the first two. Additive. **Card fields and three sorts, added 2026-12-23** (`build-plan-art-first.md` Chunk 03, additive). Every `WorkOut`, here and wherever a work is listed, carries `year` (the first year its date states; negative for BCE; null for a century, a period or no date), `height_cm` and `width_cm` (the picture's own, never a frame's or a sheet's where the picture's is given), `palette` (its colour words, the most present first), `mat` (the chosen mat as `#rrggbb`) and `picture` (`{width, height}` in pixels, so a page can be laid out before it loads), each null or empty where unknown. `sort` also takes `year` (oldest first), `unseen` (never on a wall first, then the longest off one) and `size` (largest real area first); a work with nothing to sort by comes last. |
| `GET /api/works/{id}` | One work with sources, renditions and mat history. *(Wave 2b, 2026-11-20, Chunk 40:)* `get`, `{run_id, accepted_at}` or null: the Get the work was accepted from (`WorkDetailOut.get`, `arrt/src/arrt/http/models.py`), on the detail answer only, so a grid does not pay a read per card. *(2026-12-23:)* `description_credit`, `{source, url, licence}` or null: whose words `work.description` is, the `https` page they stand on and their licence's short name (`CC BY 4.0`, `CC0`, `CC BY-SA 4.0`), to be shown beside the paragraph; null when nobody but a person or an older release wrote it (data-model.md § Artwork, Filled facts). `art_catalogue(action='get')` answers the same. |
| `GET /api/works/{id}/thumbnail` | The work itself, downscaled from its master to fit 480 px, for a library tile: its own aspect, never with a mat or bars. Generated on first ask and revalidated thereafter. **Drawn from the master since 2026-10-07** (ruling 7, `ia-proposal.md`); until then it was the wall render when one existed. **`?size=large`, added 2026-10-08** (#303): the same bare work fitted to 1,536 px, for Walls' lead picture, which is drawn up to 48rem wide and is soft from a tile on a 2x screen; its own cached file and rendition row. `size` is `tile` (the default) or `large`; anything else is a 422. Additive. |
| `GET /api/works/{id}/wall-preview` | The work itself, drawn from its original with no mat, downscaled to fit 1920 px, for the Work page, where it is the subject. Generated on first ask and revalidated thereafter. **Added 2026-10-07**, as the wall render, mat and all, with `image.source_kind` on the work saying whether it was the render or the master. *(Wave 4g, 2026-10-10: the server composes no render now, so the preview is the bare work and `image.source_kind` is gone; drawing the mat around it in the browser is #346.)* |
| `GET /api/works/{id}/picture` | The presentation master, the largest copy the walls are given (RGB JPEG, at most 7,680 px on its long edge), streamed from disk with the thumbnail's `ETag`, `304` and `Cache-Control`. A work with no current master answers as a thumbnail does for a missing picture. No MCP twin. |
| `PUT /api/works/{id}/note` | `{"note": string}`: write the person's private note; empty or blank clears it. Over 4,000 characters is a `400` naming the limit. **`replaces`** *(optional, 2026-12-24, `build-plan-art-first.md` Chunk 14)* says which note this one replaces: the `note_updated_at` the caller read, or null where it read none. Where another is there now nothing is written, and the answer is a `409` `{error, note, note_updated_at}` with what is there, both null where it was cleared; the same words already there are no conflict. Left out, whatever is there is replaced. Answers the work's detail, which carries `note` and `note_updated_at` (null with no note); list cards do not. No MCP twin, to write or read (`security-model.md` § The private note). |
| `GET /api/themes`, `GET /api/themes/{id}` | Themes, and one theme's works in curated order. **Each listed theme also carries `work_count` and `picture_ids`** (added 2026-10-08, `build-plan-lists-settings-and-scale.md` Chunk 03): how many works it holds, and up to four of its works that have a picture, in curated order, for the Themes index's cards; the delete and make-default answers list the themes in the same shape. *(One theme carried `shuffled`, and every theme `shuffle` and `rotation_interval_seconds`, until 2026-10-13, #353: a theme has an order and is never shuffled, and both settings are the wall's, `PUT /api/walls/{wall_id}/playback`.)* |
| `POST /api/themes` | Record a theme. |
| `POST`/`DELETE /api/themes/{id}/works[/{work_id}]`, `POST .../position` | Membership and order. Each returns the resulting order, so the surface repaints from the response. |
| `POST /api/themes/{id}/works/bulk`, `POST /api/themes/{id}/works/remove` | A selection into or out of a theme, for *Select all* on a list (`build-plan-lists-settings-and-scale.md` Chunk 05, #285). Body `{artwork_ids}` or `{filter, except_ids}`, exactly one of the two: `filter` is `GET /api/works`' narrowing as an object (`q`, `status`, `artist_id`, `theme`, `sort`, a list per facet kind, and since Chunk 06 `fit` and `not_on_wall`), resolved by the server as that route resolves it, so *Select all* reaches every work the filter matches, loaded or not; `except_ids` are the works unticked since. `bulk` appends in the listing's order and answers `{added, already}`, passing over works the theme holds; `remove` answers `{removed}`, the ids that left. One transaction each; an id the catalogue does not hold refuses the whole addition. A hung selection cannot be added to. **Built 2026-10-08.** |
| `POST /api/works/archive` | Archive a selection, by `{artwork_ids}` or `{filter, except_ids}` as above, in one transaction. Answers `{archived, already}`: the ids archived now, and how many were archived already and passed over. An id the catalogue does not hold refuses the whole act. **Built 2026-10-08.** |
| `POST /api/themes/{id}/activate` | Change the wall. Returns the manifest that was published, exclusions included. |
| `GET /api/manifest` | What a theme *would* put on the wall, evaluated without writing. `arranged` (**added 2026-12-24**) says somebody has put the theme in an order, its works no longer standing in the order they joined; with `shuffle` true the wall does not follow it, and a page says so and offers to play it in order. In the answers of `activate` and `selection` too, and as `rotation.arranged` over MCP. MCP's twin is `art_display(action='preview')`, which answers the same report `sync` and `activate` give, with its notice in the conditional. |
| `GET /api/sources` | Every installed source plugin, most preferred first, as `GET /api/health`'s `sources` reads it, with `interface_version` (`major.minor`, the plugin interface this Arrt provides). Settings › Sources reads it; `art_discovery(action='source_plugins')` answers the same. Added 2026-10-06. *(Wave 2b, 2026-11-20, Chunks 32 and 33, additive:)* each plugin also answers `unasked`, `last_unasked_at`, `last_unasked_age_seconds` and `last_unasked` (how often it could not be asked since startup, and the last time), `answered`, and from the durable search record `searched`, `searches_answered`, `searches_unasked`, `searches_owed` and `last_search_answered_at`, counted over each source's newest 100 searches (`SEARCHES_COUNTED`, `arrt/src/arrt/persistence/discovery_records.py`), so they survive a restart (`SourcePluginOut`). The interface is `1.10` since 2026-12-22 (`source-plugins.md` § Versioning and errors). *(Audit wave 3, 2026-11-25, additive:)* `searches_with_images`, how many of those answered handed over at least one image, and `searches_median_latency_seconds`, the median time to answer over those answered, null when none was; Status's *Searches*, *Answers with an image* and *Median latency* (`data-model.md` § What the source-search record answers). |
| `GET /api/health` | Every observation the panel states: **one heartbeat per wall** with the document that wall's display reported, the backup's age, **every installed source plugin** (`sources`, added 2026-10-03), and the picture store's files and bytes (`pictures`, added 2026-10-06), and the Watches a person needs to know about (`watches`: `overdue`, the words of each overdue Watch, and `allowance_spent`, whether a spent unattended allowance holds a Watch that is on; added 2026-11-09, `build-plan-watches.md`; `art_display(action='status')` leaves it off by name, because `art_watches` carries each Watch's overdue flag). There is deliberately no budget balance, settled 2026-08-04. **No `artwork_box`** since 2026-10-08 (#266): the geometry was one television's, and Status was its only reader (`art_display(action='status')` had left it off by name); a wall's own geometry returns per wall in wave 4. Shape below. *(Wave 2b, 2026-11-20, Chunks 30 and 40, additive: the one health model.)* Each wall also carries `display_state`, the object `GET /api/walls` serves; `players` lists each Player `{client_id, name, state}`, its state as `GET /api/clients` gives it; `failed_fetches` is `{count, will_retry, given_up, newest_failed_at, newest_age_seconds, age_unknown, description}`, or null when nothing has failed; `troubles` is `[{about, subject, state, words}]`, every fault the household should hear of (`about` one of `wall`, `player`, `display_fault`, `backup`, `source`, `watch`, `failed_fetches`, and since audit wave 3 `feed`: a wall keeping its feed because its next would be larger than its Player reads, and no person asked for that feed, `observability-strategy.md`; and since #451 `heresay`, with no subject: the Heresay sender has stopped, so nothing more is told until its cause is mended and the server restarted); `setup_steps` is the same shape for the steps not yet taken, never a fault (`about` `no_wall`, `wall` or `player`; `state` null, `unassigned`, or the Player's `no_token` or `awaiting_report`). **One step for one cause** (Chunk 62): a Player being set up is one step whose `words` name the walls that wait for it ("The living room Pi has no token yet, so The hall and The study wait for it"; "… is waiting for its first report, and so are …"), and those walls make no step or trouble of their own; each such wall's entry in `walls` carries `waiting_for`, `{client_id, name, state, words}` (`WallWaitOut`), whose `words` are the wall's own ("The hall waits for The living room Pi, which has no token yet"), and is null for any other wall. A waiting wall's `display_state` stays `silent`. A wall waits only while its Player has no token, or has one and nothing was ever written for that wall; a wall whose reports came and stopped is a trouble (`walls_waiting`, `arrt/src/arrt/services/health.py`). The masthead and the System badge count `troubles` and not `setup_steps` (`HealthOut`, `arrt/src/arrt/http/models.py`; `arrt/src/arrt/services/health.py`). Nothing new is persisted: each is derived on the read. *(#451, 2026-11-29, additive:)* `heresay` is what waits to be told to Heresay and whether sending is on: `{sending, problem, waiting, waiting_bytes, oldest_age_seconds, refused, sent, last_sent_at, last_sent_age_seconds, sent_bytes, retry_at, retry_in_seconds, unreadable, description}` (`HeresayOut`), read from the queue's summary and the sender's state on each read. `sending` is `off`, `starting`, `sending`, `waiting` (Heresay could not take more for now, and the sender tries again at `retry_at`, in `retry_in_seconds`; both null otherwise) or `stopped` (sent again only after a restart); `problem` says why it waits or stopped; `sent_bytes` is what the kept sent items hold, outside the waiting cap; `unreadable`, when not null, means every count is unknown rather than zero. Null only for a server given no queue, which a deployment never is. Status's Heresay panel states its `description`. *(Backlog wave 2, 2026-12-22, additive:)* each wall's `heartbeat` is aged from when the server received the report, which the kept document carries as `received_at` and so `reported` shows beside the Player's own `reported_at`; `heartbeat.reported_at` is that receipt, or for a document kept before receipts, the Player's instant (`player-contract.md` § The heartbeat). `heartbeat` and `backup` share one shape but for that instant's name (`ObservedOut`). |
| `GET /api/sources/yields` | What each installed source plugin has given the library, one row per plugin in `GET /api/health`'s `sources` order: `name`, `offered` (distinct image addresses it has offered to a search or as a held work's source; a turned-down image still counts), `chosen` (works whose primary source is it), `only_here` (of those, works no other provider offered any image for, across the work's catalogue sources and every proposal of the same work), `median_long_edge` (pixels, over its offered images whose size is known; null when none is). A plugin with nothing recorded reads as zeros; a provider no longer installed has no row. Counted from the records on each read in one SQL statement, so it survives a restart; its own route rather than a field of the health reading because the masthead reads that on every page. Status's sources table reads it; no tool carries it. Added 2026-10-08 (#265). |

Added 2026-08-05 with the run half of the browser surface, and exercised by
`arrt/tests/integration/test_browser_discovery.py`:

| Route | What it is |
|---|---|
| `GET /api/estimate` | What asking would cost, before anything is committed. Optional `run_id` asks the phase-2 question instead. Spends nothing. **`tier`** (added 2026-10-07, #290): `free` \| `$` \| `$$` \| `$$$`, the estimate as a spending control shows it before the action is taken: free only at zero, `$` under $0.05, `$$` under $0.50, `$$$` otherwise (`spending.cost_tier`, its boundaries `CENTS_BELOW` and `DIMES_BELOW`). Asking's is the tier of its bound. A Get is free by construction (its run is priced at nothing). The MCP twin `art_discovery(action='estimate')` carries the same `tier`. |
| `GET /api/budget` | **What is left of this month's budget**, for the sidebar (#290, the owner's ruling 3 of 2026-10-07). Always a 200: `{state, remaining_usd, budget_usd, spent_usd, note, tiers: {cents_below_usd, dimes_below_usd}}`, money as decimal strings. `state` is `known` (the key has a monthly limit: `remaining_usd` is the provider's `limit_remaining`, never below zero, `budget_usd` its `limit`), `configured` (the key has no limit: `MONTHLY_BUDGET_USD` less the provider's own `usage_monthly`, with a `note` that nothing enforces it), `uncapped` (no limit, no budget: `spent_usd` alone), `not_configured` (no key; nothing spends) or `unavailable` (the provider could not be asked, or did not say the month's spend). Read from `GET /api/v1/key`, never tallied from the ledger (`nonfunctional-requirements.md` § Direction), and kept for a minute; a failure is not kept. **Display only**: `/key` lags by minutes and nothing gates on it. When the provider refuses at the cap, a halted run's `end_reason` and an Ask reply refused at the cap (`stream_error` code `BUDGET_SPENT`) lead with "This month's budget is spent". **Built 2026-10-07** (server half, `spending.BudgetService`); no MCP twin, as the sidebar is the browser's. |
| `POST /api/runs` | Begin a run. Returns a handle at once; phase 1 proceeds on a worker behind it. Records `initiated_by: web_ui`. |
| `GET /api/runs` | The newest runs, newest first, capped at `MAX_RUNS_LISTED` in the service so this route and its MCP twin report the same history (#54). `total` and `truncated` say what the cap left out, and there is no paging: optional `status` and `kind` filters are how a caller reaches older runs. Activity's Queue and History split this one capped listing on `is_terminal`, and each says when the cap left runs out. `awaiting_works` counts every work, across all runs, that found an image and has no verdict, and every one asked to be kept that a search left (`not_kept_because`), with an image or without, and `awaiting` gives the same by listed run (a run with none is absent); `awaiting=true` narrows the listing to such runs before the cap, which is what Activity › New arrivals reads. `art_discovery(action='list_runs', awaiting=true)` carries the same. |
| `GET /api/runs/{id}` | The run, its works, its tallies and its search usage. |
| `POST /api/runs/{id}/approve`, `/decline`, `/cancel` | The stop, and the decision on a run stored awaiting approval. Each returns the whole resulting view, as the MCP surface does, so the client repaints from the response. **No run stops for approval since 2026-10-07** (the owner's ruling 3, #290: asking is the approval; `DISCOVERY_APPROVAL_THRESHOLD` is no longer read): `approve` and `decline` answer only a run stored `awaiting_approval` before then, and refuse any other naming where it is. |
| `GET /api/runs/{id}/spend` | What the run actually cost, including every re-search descended from it. Read by the run view's costs panel once the run is terminal — it is the only place the **family total** appears, since the run record carries only the run's own direct spend. *(Wave 2b, 2026-11-20, Chunk 35, additive:)* `unknown_cost_calls`, how many of the family's calls were sent and never said what they cost, and `summary`, the figure in words: "$0.42", or "at least $0.42, and 2 calls whose cost is unknown" (`SpendOut`; the words are `SpendTotal.words`, `arrt/src/arrt/library/services/spend.py`). Each run in a listing carries the same `summary` of its own figure, null while it has none (`RunOut`, Chunk 60). |

Added 2026-08-05 with the review half, and exercised by
`arrt/tests/integration/test_browser_review.py`:

| Route | What it is |
|---|---|
| `GET /api/runs/{id}/candidates` | A page of the works a run is responsible for, each as a card: the instance whose picture stands for it, its size on this wall, and whether that instance is the one a verdict would accept on. **Paged where the run view's own work list is not**, and the difference is the payload rather than an inconsistency — that list is text, this one is a card per work. |
| `GET /api/candidates/{work_id}` | One card, which is what the grid repaints a single tile from after a verdict. Every candidate work, here and on MCP's summaries, carries `artwork_id`: the catalogue work its acceptance made, or null (added 2026-10-02, Chunk 02). Every candidate work served over HTTP also carries `decided`, true when its verdict is final (`Verdict.is_terminal`: accepted or rejected), which the review card hides its verdict and scan controls on (added 2026-10-06, `build-plan-artist-search-review-fixes.md`). Additive. |
| `GET /api/candidates/{work_id}/images` | Every scan found for the work, in the order the card offers them, capped — with `held` and `shows_every_choosable_instance` beside the rows so a truncated card cannot read as a complete one. Each instance, here and as a card's `shown`, carries the scan's own `width` and `height` in pixels (added 2026-10-02; null where the provider reported none). MCP's `list_images` already carried them as `estimated_width` and `estimated_height`. Each also carries **`shows_picture`** (added 2026-12-24, `build-plan-art-first.md` Chunk 15), as MCP's does: true when it shows the picture Wikidata names for the work, false when it seems a detail or something else, null when the two were not compared, which is never a yes. Those that show it are listed first and those that seem something else last; none is hidden, and any can be chosen. |
| `POST /api/candidates/{work_id}/verdict` | Accept or reject. Carries the minted artist and any held painter it may duplicate, which is the one part of a promotion a curator can neither see nor undo from the work. `wanted` is refused here — `want` is its only entry. `image_id`, optional and only with `accepted`, names the scan to accept it on: chosen and accepted in one act (added 2026-12-24). **A work is accepted on the scan its card pictures, or not at all** *(2026-12-24, `build-plan-second-walk.md` Chunk 01)*: with no `image_id`, it is accepted on the scan on offer, and refused (400) where the card pictures another. That is so of a work somebody asked to keep whose best copy is below the minimum (`not_kept_because` `below_minimum`) while a search has a larger scan of something else on offer: the card's `another_on_offer` is then true, and choosing a scan (`/select`) or naming one is the way on. `art_review(action='set_verdict')` refuses the same, and `set_canonical` is its way on. |
| `POST /api/candidates/{work_id}/want` | Want the work, `{turning_down?}` (added 2026-10-02, `build-plan-after-review.md` Chunk 03). Returns the work. Naming a scan suppresses it; naming none suppresses nothing. Refused on a decided work. Twin: `art_review(action='want')`. |
| `GET /api/wanted` | Every wanted work across runs, newest run first: `work_id`, `title`, `artist`, `run_id`, `wikidata_qid`, `scans_turned_down` (added 2026-10-02, Chunk 03), and `shown`, the scan its review card pictures it by (an `InstanceOut`, as on the card), or null when nothing was found or every scan was turned down (added 2026-10-06, `build-plan-wanted-pictures.md`). Uncapped, because each row is a work somebody wanted by name; so no row's bytes are read: whether a picture exists is a `stat`, and the browser asks the preview route for each. Twin: `art_review(action='list_wanted')`, whose `shown` carries the card summary's fit fields and sends no image block; its notice names `art_review(action='get_work')` for the picture whenever a row has one. |
| `GET /api/sightings/hosts` | Each host with a page for an open work (wanted, or unresolved with no verdict) that no installed source plugin reads: `host`, `works`, most works first (added 2026-10-03, `build-plan-source-plugins.md` Chunk 03). **A host is a name; no page's address is returned**, because a sighting's URL came from a registry anyone can edit (`security-model.md` § Direction). Uncapped, and bounded by the distinct hosts the open works' items name, which they mostly share (MoMA, Google, WikiArt): a row per host, never per page. Twin: `art_review(action='sighting_hosts')`. The answer also carries `claimed`: a row per host and plugin (`host`, `plugin`, `works`), most works first, for open works with a page an installed plugin claims, which shows where a reader that exists falls short (data-model Q43b). Pages are stored whether or not a plugin claims them, but only from the run that first recorded them, so `claimed` fills from new runs only. |
| `GET /api/candidates/{work_id}/wikidata-matches` | Wikidata's items matching the work's title, the proposed artist's first: `state` (`known`, `not_configured`, `unavailable`), `note`, and `matches` of `qid`, `title`, `creator`, `sitelinks`, `has_image`, `by_proposed_artist`. Stores nothing (added 2026-10-02, Chunk 04). |
| `PUT /api/candidates/{work_id}/wikidata-item` | Record the item the curator picked, `{qid}`. Returns the work. Refused on a decided work and on anything but an item id (added 2026-10-02, Chunk 04). |
| `POST /api/candidate-images/{id}/select`, `/reject` | Choose a scan, or turn one down. **A chosen scan is the person's** (2026-12-24): no search replaces it, and a Keep takes it, until they choose another, turn it down or want a better one. Rejecting returns the *work*, because turning down the scan on offer moves it to `wanted`; turning down an alternate leaves its verdict where it was. |
| `GET /api/candidate-images/{id}/preview` | The picture, re-encoded to JPEG. **Not the cached file served directly:** a preview's name on disk is derived from a URL and falls back to `.jpg` for anything unrecognised, so the suffix is not evidence of what the bytes are. Held rather than revalidated — the bytes behind an image id are written once and only ever deleted. **`size=large`** (added 2026-10-02, Chunk 07) is the picture a card enlarges in place: the largest preview the server holds, at its own size (843 px wide from ARTIC, 960 from Commons), bounded at 2048 px for decode memory; the default `card` fits 480 px. Any other value is refused (422). |
| `POST /api/runs/resolve` | Look again for images of wanted works. A re-search is a run, so `GET /api/runs/{id}` follows it with nothing special to know. Records `initiated_by: web_ui`. |
| `POST /api/gets` | Get works chosen by their Wikidata items, `{qids}`: one run of kind `get`, phase 2 only, spending nothing. Returns `{run, skipped}`: items the library holds, items a Get under way is already looking for, items a run already found that wait in New arrivals (matched as the registry rows' `in_review` is, by item or by title and artist), and items Wikidata has no work for are skipped with their reason (`held`, `being_got`, `in_review`, `not_found`), never refused; when every item is skipped `run` is null. A skip that is `being_got`, `kept`, or `in_review` under this very item carries **`asked`** (added 2026-12-24), `{run_id, work_id, artwork_id}`: the work proposed already (of two, the one that waits on a scan they chose, then one a search may still find and keep, then one that waits with a scan to judge, then the one proposed last; on a `kept` skip, the one taken); the search to follow it by, which is a re-search under way over it or else the Get that proposed it; and the library's work it became, null until it is accepted. It is null on every other skip, a `held` one included. MCP's skip carries the ids beside the reason, only then. At most 50 items, because each is a Wikidata lookup inside the request. Refused with no registry or no image source. The whole selection is decided at one moment, once Wikidata has answered for it, and a refusal changes nothing: what waited is not kept. **Optional `theme_id`** (added 2026-10-02, `build-plan-topics-and-destinations.md` Chunk 01): the theme the accepted works join instead of the default. The binding asks Programming for the theme and then starts the Get, two calls with no branch, so an unknown id is the theme's not-found refusal and nothing starts; a new theme is the client's earlier `POST /api/themes`. The run carries it back as `destination_theme_id` (null for the default) on every run shape, here and in MCP. **Optional `keep`** (default false, added 2026-12-23, `build-plan-art-first.md` Chunk 02): the curator saying "I want this one" as they choose it. Each work whose best scan is a confirmed match (title and artist both) at or above the quality minimum is accepted when its search settles, through the acceptance a verdict takes: the same history line (`detail.kept` true), destination, taste and acquisition. Anything else waits in New arrivals with **`not_kept_because`**: `doubtful_match`, `below_minimum` (the best copy that shows the picture is too small, whatever museum could not be asked), `size_unknown`, `not_found`, `not_asked` (nothing to show for it, and the sources in `not_asked_of` could not be asked), `turned_down` (the curator has turned down a scan of it), `already_held`, or, since 2026-12-24 (`build-plan-art-first.md` Chunk 15), `another_picture` (no scan large enough shows the picture Wikidata names for the work: each seems a detail of it, or something else) and `not_compared` (none could be compared with it, Wikidata names none, or the one it names and the size it records for the work disagree, so that neither is believed), and `looked_again` (a sound scan is on offer, found or found again while the work waited in New arrivals with one to judge, and which one it is kept on is the curator's). So a Keep accepts only a scan that shows that picture, and of those the best by the order there was. `keep` and `not_kept_because` are on every HTTP candidate work shape (`CandidateWorkOut`); the MCP work rows carry them only for a work asked to be kept, because two empty keys a row took a full review page past the client's token warning. The second is null until a search has settled the work and once it is accepted. **Beside them since 2026-12-24** (`build-plan-second-walk.md` Chunk 01, additive): `not_asked_of`, the sources by provider id that could not be asked about it in its last search (empty where all answered, or where a copy waits to be judged), and `asked_again_at`, when the server searches for it again by itself, null where it does not: only a work waiting with no scan is searched for again. It does so after ten minutes, one hour and six hours, never sooner than the source's own `Retry-After`, and then no more until a person asks or the server starts; **the server begins none by itself between its starts but at the time this field has given, and a client promises another try only from it**. The asking is stored on the work, so a restart, or a museum that was down, costs it nothing: the next start searches again for every work still owed an answer, but one whose source is still to be left alone, for which it sets `asked_again_at` to the end of that wait where that is within twelve hours. Asked of an item already on its way or waiting, it starts nothing: a `being_got` work is kept when it is found, and one waiting **under this item** on a scan to be sure of is accepted at once and reported with the skip reason `kept` (whichever proposal of the item that scan was found for, and before any search is waited for), while any other that waits with a scan to judge is `in_review`, though it is being looked for again, since no search accepts it; a work kept so goes where the Get that found it said, not to this request's `theme_id`. Twin: `art_discovery(action='get', qids=[...], theme_id=..., keep=...)`. Records `initiated_by: web_ui`. |
| `GET /api/works/{id}` gains `acquisition` | Where the work stands in the acquisition queue — `phase` (`queued`, `fetching`, `failed`, `gave_up`, `paused`), `failures`, `detail`, `next_try_at`, `since`, `condition`, `remedy` — or null when the queue owes it nothing (added 2026-10-02, Chunk 02). `art_catalogue(action='get')` carries the same object. *(Wave 2b, 2026-11-20, Chunk 32, additive:)* `outcome` (`ok`, `partial_tiles`, `none_held`, `unasked`, `faulted`, `link_gone`, `failed`, or null for a row from before), `plugin` (which plugin said it) and `failed_at` (when the last failure was recorded, the give-up included; null for a row written before the column, which reads as not recorded) (`AcquisitionStateOut`). |
| `POST /api/works/{id}/acquisition/retry` | Forget the work's failures and put it first in the acquisition queue; fetches nothing in the request. A held work whose failed fetch was of a source somebody named (a better scan, or `retry_acquisition`'s `source_id`) is fetched from that source again, on the same terms *(2026-12-29)*. Returns the work's new state. Refused for an archived work, or one with no source, naming the work by its title (added 2026-10-02, Chunk 02; refusals by title 2026-10-08, `build-plan-lists-settings-and-scale.md` Chunk 08). |
| `GET /api/works/{id}/better-scans` | *(2026-12-29, `upgrades.md` § What is built.)* What is known of bigger scans of a held work: `{artwork_id, title, state, note, width, height, content_hash, scans, left_out, silent, looked_at, earlier}`, the size and hash being the held picture's: two pictures can be of one size, so the hash is what tells one from another. `state` is `not_looked`, `looking`, `looked`, `cannot` (`note` says why: archived, no picture, no Wikidata item) or `broke`. Each scan, best first: `{key, provider, url, title, artist, width, height, same_picture, needs_comparing, progress, detail}`, `width` and `height` the size it would be held at, which can be less than its source has; `progress` being `offered`, `coming`, `failed` or `not_better`. `silent` names the sources that did not answer; `earlier` is the picture held before the last replacement, `{width, height, replaced_at}`, or null when there is none or its file is gone. Asks nothing of anybody: a page polls it. |
| `GET /api/better-scans?artwork_id=…` | The read above for several works at once, `{works: [...]}`, in the order named and once each; at most 100. What the card under an answer of Ask's polls, in lots of 100 when a reply looked for more. |
| `POST /api/works/{id}/better-scans` | Start asking every image source. Free, and answers at once with the same shape. |
| `POST /api/works/{id}/better-scans/{key}` | Take a scan the last search found: body `{compared}`. Fetches nothing in the request; the work goes first in the acquisition queue. **400 when `needs_comparing` and not `compared`**; 404 for a key the last search did not find. |
| `GET /api/works/{id}/better-scans/{key}/picture?size=card\|large` | A found scan's preview, by the key the server minted, as a look's picture is. Any other key is a 404. |
| `POST /api/works/{id}/earlier-image` | Hold again the picture held before the last replacement, keeping the one it replaces. 400 when there is none, its file is gone, or the work is being fetched. |
| `GET /api/acquisitions` | Activity › Queue's images: `pause` (`condition`, `detail`, `since`, `remedy`) or null, then one page of the works still in line (queued, fetching, paused), `{title, acquisition}`, in the order the queue tries them, with `total`, `limit`, `offset`; `failing` counts the works that failed or were given up on, which are listed under their cause instead, and `causes` how many causes there are. `?limit=` (default 25, at most 100) and `?offset=`. Each `acquisition.detail` names the work by its title, never its id (added 2026-10-02, Chunk 02; paged and split from the failures 2026-10-08, `build-plan-lists-settings-and-scale.md` Chunk 08). |
| `GET /api/acquisitions/causes` | The causes the queue's failed and given-up works share, largest first, one page: `causes` of `{cause, works, failed, gave_up}`, with `total`, `limit`, `offset`. A cause is the last try's reason with the work's own id or title taken out ("The work has no source to acquire from."), so works that failed the same way share one (added 2026-10-08, Chunk 08). *(Wave 2b, 2026-11-20, Chunk 32, #318:)* the works are grouped by what the fetch said and which plugin said it, not by the reason's text: a group whose fetches said one classified outcome at one plugin carries `outcome`, `plugin` and `museum`, and its `cause` is that outcome's words (`FailureCauseOut`; `FailureCause` and `OUTCOME_CAUSES`, `arrt/src/arrt/library/acquisition/queue.py`); a failure from before the column groups by its words as it did. *(Additive:)* a group of failures the schedule retries (outcome `failed`, or none) is grouped by the kind of failure and the plugin and carries `kind` (`FailureKind`: `unreachable`, `http_refused`, `http_missing`, `http_server`, `too_large`, `empty`, `unreadable`, `url_refused`, `redirect_refused`, `not_written`, `tiles_failed`, `timed_out`, `no_fetch_path`, `no_source`, `no_primary`, `not_prepared`, `unexpected`), with `outcome` null, `plugin` and `museum` when a plugin read the source, and its `cause` is that kind's words (`KIND_CAUSES`); `kind` is null otherwise. |
| `GET /api/acquisitions/causes/works?cause=` | One page of the works that failed for `cause`, worded exactly as the listing above words it, in queue order: `{cause, works, total, limit, offset}`, each work `{title, acquisition}`. A cause no work holds any more answers with no works (added 2026-10-08, Chunk 08). |
| `POST /api/acquisitions/causes/retry` | A cause's Retry (*Retry 3* on Queue): body `{cause}`. Retries every work of the cause in one request, as its own Retry would, fetching nothing. Answers `{cause, retried, refused}`, `refused` a list of `{reason, works}` naming no work, for those Retry refuses (no source, being fetched). Refused when no work holds the cause any more (added 2026-10-08, Chunk 08). |

**The review listing does not inline its pictures, and the MCP twin does.** Both
call the same service method; the browser passes `pictures=False` and fetches each
picture by URL. Inlining base64 for a caller that discards it costs a re-encode
per instance — roughly half of what a page of the grid costs on a Pi — and the
two readers have unrelated budgets: a model pays for a picture in context tokens
and a curator pays in pixels on a screen. They share the decode and the media type
and nothing else.

**`GET /api/runs/{id}` answers immediately; the MCP `status` action holds for up
to 45 seconds.** This is a deliberate divergence between the two surfaces rather
than an oversight. A model calls `status` once and waits, so holding is what
keeps it from spinning; a browser is already an event loop and polls on a timer.
Because these handlers are synchronous, a held request occupies one of
Starlette's worker threads for the whole hold — with a few tabs open that starves
the same pool serving thumbnails. The client polls every two seconds and stops
when the run reports `is_terminal`.

**`is_terminal` is on the wire rather than derived by the client** from a list of
finished status names. That list is the part that goes stale: a tenth status
would leave a browser either polling a finished run forever or abandoning a live
one, and neither failure announces itself.

**The two surfaces compose their own prose and share their arithmetic.** The MCP
notice is written for a model — it names fields in backticks and says to call
`status` again — and neither sentence suits a page with buttons on it. What must
not be written twice is the *figures*, and they are not: every count on both
surfaces is a property of `RunView`, computed once. That is the defect this
splits to avoid, and it is not hypothetical — a run-level figure computed as
`len(works)` beside a view that counted provenance apart is what reached a
review on the chunk before this one.

**A resolution rate is stated over what the model proposed, never over the
total,** on this surface as on the MCP one. Works a wired collection offered
arrived carrying their own images, so counting them in the numerator reports a
retrieval rate the run never achieved.

**One error shape, two statuses** *(since wave 2b, 2026-11-20, Chunk 37; until then
"one error shape, one status", every refusal `400`)*. Every refusal is
`{"error": "..."}`: `404` when the caller named a thing, by its id or by the name
that is its identity, that does not exist, and `400` for every other refusal
(`service_error_response`, `arrt/src/arrt/http/routes/common.py`). The service layer draws
the one distinction itself, `NotFound(ServiceError)` (`arrt/src/arrt/services/errors.py`),
so this surface still invents no taxonomy of its own, and the message is written to
be shown either way. A thing that exists in a state that refuses the act (nothing
hanging on a wall, a work not in the theme, a run already ended, a feed over its
bound) is a plain `ServiceError` and `400`. Only `/api` tells the two apart
(`arrt/src/arrt/app.py`): MCP's failure shape is unchanged, and the Player's routes
keep the contract's `400` for both (`arrt/tests/integration/test_not_found_surface.py`).

### The routes the interface design requires — designed 2026-08-11, none built

**Every route in this section is a design. None of it exists.** The three tables
above are inventories of running code; this one is not, and the difference is the
only thing a reader must not miss. It is set apart under its own heading for that
reason rather than appended to them.

This discharges the debt `information-architecture.md` § Status recorded against
this artifact. The IA designs a curation surface over operations the HTTP API does
not have, and the paragraph that used to sit here called several of them
"deliberately absent" — which, once the IA was approved, was a document telling
the next builder that a decision had been made against work that had in fact been
decided *for*.

> **The precedent that sets this section's rules is in this file.**
> `art_display(show_now|next)` was specified before the manifest-only channel was
> ratified, and was unimplementable as written the day the norm landed — corrected
> 2026-07-20 under Critic R-17. So each row below names the entity or service
> concept it stands on, and **a route standing on something unbuilt says so**. The
> failure being avoided is not a wrong route; it is a route that reads as settled
> and cannot be built.

**Method follows the surface's own convention rather than REST orthodoxy:** the
built routes write with `POST` and remove with `DELETE`, and there is no `PATCH`
anywhere. Renaming a theme is therefore `POST`, not `PATCH` — one surface with two
spellings for "change this" costs more than the orthodoxy is worth here.

| Route | What it is | Stands on | MCP twin |
|---|---|---|---|
| `GET /api/works` — extended | Gains `q` for text search and one repeatable filter per facet `kind`. Additive to a built route. **Built 2026-08-12** — see below for the parameter shapes. | `WorkFacet`, built | `art_catalogue(action='list')` takes the same filters |
| `GET /api/works` — facet counts in the same response | The counts the IA's disabled-not-hidden rule needs. **Not a second route** — see below. **Built 2026-08-12**, with the latency measured. | `WorkFacet`, built | as above |
| `POST /api/works/{id}/archive`, `/restore` | Take a work out of circulation, and put it back. **Not a delete** — see below. **Built 2026-08-12**; both read back the full `WorkDetailOut` dossier, because the screen that archives is the screen that shows the work and a slimmer body would only send it straight back for the rest. | `Artwork.status`, built | `art_catalogue(action='archive'\|'restore')`, already designed |
| `POST /api/themes/{id}` | Rename, and set the description. **Built 2026-08-12**; answers with `ThemeOut`, so the screen repaints the name the service *normalised* rather than the one it typed. Its body is `{name, description?, cover_work_id?}`: the description is read only when the key is present, `null` clearing it *(added 2026-10-29 for a theme's Edit…, ruling 9 of 2026-10-27; additive)* — see below. | `Theme`, built | `art_theme(action='update')`, already designed |
| `POST /api/themes/{id}`: `cover_work_id` | Read only when the key is present; `null` or `""` clears it, and a work not in the theme, or archived, is refused. Every theme answer carries `cover_work_id`. `art_theme(action='update')` takes it too, where `""` clears. A theme's `description`, its introduction, has no length limit of its own and keeps its line breaks. |
| `POST /api/themes`, `POST /api/themes/{id}`: `arranged_by` | *(2026-12-29, additive.)* `year`, `school` or `subject`; anything else is refused by name. **On create** it makes a theme of the whole collection that keeps itself in that order (`data-model.md` § Theme), and `placings` says which group a work goes in, a string a group, `"Night: <artwork_id>, <artwork_id>"`, split at the last colon; a work placed twice, or an id not in circulation, refuses the whole act. **On edit** it is read only when the key is present, null being *by hand*. `ThemeOut` carries `arranged_by` and `holds_all`; `GET /api/themes/{id}` and `art_theme(action='get')` carry `arrangement` (`arranged_by`, `groups` of `name`, `work_ids`, `placed`, `first_year`, `last_year`, and `undated`), null by hand. Moving a work in such a theme, or adding one at a place, is refused with a 400. |
| `GET /api/artists`, `GET /api/artists/{id}`, `GET /api/artists/{id}/registry` | Collection › Artists and the Artist page (ruling 4). The index lists every artist with a work in circulation, by surname (the stored family name, else the last word once a generational suffix is set aside; `surname_key`), with `held` (how many) and `pictured_artwork_id`, their first accepted work in circulation that holds a master image (the image preference added 2026-10-08), whose thumbnail the Artists index pictures them by (added 2026-10-02, #173); null when no work of theirs in circulation holds one *(2026-10-14, #358; it fell back to a work with no image, whose thumbnail answers 400)*, and on `/{id}` for an artist with nothing in circulation; `?q=` narrows names, ignoring case and accents, for the top-bar search's Artists group. `/{id}` is the library half and always answers for a held artist. `/registry` is Wikidata's half, asked separately so it delays nothing (its `works` carry `pictured_artwork_id` since wave 2b, 2026-11-20, Chunk 40, as the search's do): always a 200 for a held artist, with `state` `known` \| `no_identity` \| `not_configured` \| `unavailable` and a `note` sentence for every state but `known`; `works` are the 50 most renowned (by sitelinks), then up to 24 more where few of those are pictures made to hang that Wikidata has an image of *(added 2026-12-24, `build-plan-art-first.md` Chunk 14: of Rothko's fifty one had an image, a chapel's)*, plus every work the library holds of theirs, with `works_total` beside them, each with `held_artwork_ids`, the works in circulation that are it **by QID** (several where held works share a QID, a duplicate shown rather than hidden) and `image` only ever a Commons file URL; `holdings` the 10 largest collections; `name`, `born` and `died` are the registry's (added 2026-10-01), and `artist_id` is always null here. Kept per artist for a week, across restarts (`kept-answers.sqlite`, since 2026-10-02); a failure is not kept. Every registry string is untrusted text. **Built 2026-10-01.** **`candidates`, added 2026-10-06**: in state `no_identity`, who Wikidata's name search (the matcher's `people_named`) says the artist might be, each `qid`, `name`, `born`, `died` and `years_agree` (the matcher's year test), those agreeing first, at most 5, leaving out any item another library artist carries; empty when the curator said there is none (the `note` says so, and nothing is asked), when no registry is configured, or when Wikidata could not be asked (the `note` says so). Proposed, never stored: `POST /api/artists/{id}/wikidata` stores the one chosen. The name search is kept per name for a week (`registry.people`); a failure is not. Additive. | `Artist`, registry identity | The held half: `art_catalogue(action='list', artist_id=…)`. `/registry` for an artist with a QID: `art_discovery(action='artist', qid=…)` on that QID answers in its fields with `artist_id` set (added 2026-10-08). An artist with no QID has no twin: `candidates` is the browser's linking control |
| `GET /api/registry/artists/{qid}`, `GET /api/registry/works/{qid}` | The pages of an artist and a work reached by QID, which the library may not hold (ruling 2). A malformed QID is a 400 naming it; otherwise always a 200. `/registry/artists/{qid}` is the artist `/registry` shape with the same states except `no_identity`, plus `held`: when the library holds an artist with that QID, `artist_id` names them, the page goes there instead, and Wikidata is not asked. With state `known` it also carries **`unlinked`** (added 2026-10-06): the library's artists whose name, accents and case folded, is the registry's for this item, who carry no QID and of whom the curator has not said there is none, each `artist_id`, `name`, `born`, `died`, so the page can offer to link them; `candidates` is always empty here. `/registry/works/{qid}` has `state` `known` \| `not_found` (Wikidata has no such item) \| `not_configured` \| `unavailable` and a `note` for every state but `known`; `title` (in English, else in the work's or its maker's own language, else in another, else "Untitled", and never an item number, here and in every registry row since 2026-12-24), `year`, `sitelinks`, `image` (a Commons file URL, or null; null too where the only file is a drawing or a diagram of the work, `library/reproductions.py`, 2026-12-24), `creators` (each with the library's `artist_id` where held), `media`, and `holders` (each with the collection's own `inventory` number where Wikidata pairs one with it); `height_cm` and `width_cm`, the work's own size, each null unless Wikidata's best-ranked measurements not of a frame or mount give exactly one value (**added 2026-10-05**); `image_width` and `image_height`, the picture's pixels as Commons holds the file, and `fit`, the `FitOut` the review grid gives a scan, judged against the quality minimum, all three null with no picture, a non-raster file, or Commons not answering (**added 2026-10-05**, kept per file for a week; a failure is not); `held_artwork_ids` is the library's works in circulation with that QID, filled whatever the registry did, and a non-empty one sends the page to the library's own work; `asked`, `{run_id, work_id, artwork_id}` or null (**added 2026-12-24**; `artwork_id` is always null here, and MCP leaves it out), is the Get looking for the item now (or the re-search of it), or the one whose find waits in New arrivals, filled whatever the registry did and null for a held work: a Keep goes on after its page is left, and `GET /api/runs/{run_id}` then says how far it is, so a page come back to tells the truth. A known work is kept per QID for a week, across restarts; a missing item and a failure are not. Every registry string is untrusted text. **Built 2026-10-01.** | Registry identity | `art_discovery(action='artist', qid=…)` and `art_discovery(action='work', qid=…)`, the same fields (added 2026-10-08, as `search`'s twin was). **`artist` differs on a held artist**: where the route answers `held` and asks nothing, the tool answers as that artist's own `/api/artists/{id}/registry` does, with `artist_id` naming them, because an agent's question is what else there is of theirs (`ArtistService.works_by_qid`) |
| `GET /api/registry/works/{qid}/mat` | The colour the page of a work the library does not hold stands its picture in: `{mat}`, a `#rrggbb` or null. It is the mat "from the picture" a held work would get, floor and ceiling included (`acquisition/mat.py`), read off one 330-pixel copy of the picture Wikidata names. **Asked after the picture is on the page**, so nothing waits for it: it answers within six seconds, null where the copy is not here by then, and the copy still finishes and is kept for the next asker. Null too where the work has no picture, Commons serves something that is no picture or is over 1 MB, or either cannot be asked; the first two are kept a week with the mats, an outage is not. A malformed QID is a 400. No MCP twin: it colours a page |
| `GET /api/registry/works/{qid}/look`, `GET /api/registry/works/{qid}/look/pictures/{key}?size=card\|large` | **A look**: what every image source holds of a work the library does not, asked before any Get (`build-plan-look-before-get.md`, the owner's request of 2026-10-06). `/look` starts the asking or joins it and answers at once: `{qid, state, note, held_artwork_ids, sources, pictures}`. `state` is `asking` (the page polls) \| `answered`, or why nothing is asked: `held` (with `held_artwork_ids`; the page goes to the library's own), `being_got` (a Get is asking already), `no_sources`, `not_configured`, `not_found`, `unavailable`, each with a `note`. `sources` has one row per image source, `{provider, state, found, refusals, answered_at, retry_at}` (`refusals` names why phase 2's judge turned finds away: `not_held`, `identity_refused`, `size_unknown`; the Work page words a source whose only finds were `size_unknown` as holding the work without giving its size), `state` `asking` \| `found` \| `holds_none` \| `refused` (it holds a work by this title, or on the item's page, by another artist; not shown) \| `unreachable` (asked again at `retry_at`) \| `cannot`; a finder of pages only is not asked. `pictures` are every source's finds, best first by phase 2's own order, each `{key, provider, url, title, artist, width, height, fit, below_minimum, confidence, rights_status, selection_rationale, shows_picture}` (`shows_picture` as on a scan, and ordered by it first, 2026-12-24). `note` says "No image source holds a picture of this work now." once every source answered with none, or "No image source that answered holds a picture of this work now." when one could not be asked. Every configured source has a row, answered or `asking`, so a look never reads as finished while one has not answered; a source whose asking thread stopped or never started reads `unreachable`. A source's answer judged while Wikidata could not be asked which pages describe the work, or its creators' names, is kept 10 min whatever it found, as an outage is, and so is one with a picture left uncompared for want of Commons, Wikidata or time (2026-12-24; one of a work with no picture to compare with is kept as any answer is), and every new fan-out builds its question and Wikidata link afresh. **Asked and judged as a Get asks and judges** (the same query builders, `ImageSourcePool.ask`, `PhaseTwoEngine.judge` and `rank`); **writes nothing to the catalogue**. Kept in memory per work and source: an answer for 6 h, "holds nothing" and "can't look this up" included; "could not be asked" for 10 min, never as holding nothing; at most 256 works. One look at a time asks each source; a queued ask for a work nobody has polled for 20 s is dropped before it starts; a run using a source goes first. `/pictures/{key}` is a picture from the picture store, fetched into it on first ask: `key` is the store's key, computed on the server from the source's answer, and valid only while this work's kept look names it; any other key is a **404** ("Look again"), and a named key whose picture could not be kept is a 400. A refused find has no key. `immutable`, as a candidate preview is. A malformed QID is a 400. Every source string is untrusted text. **Built 2026-10-06.** | Image sources, phase 2, the picture store | `art_discovery(action='look', qid=…)`, the same fields, plus each picture's `image_block_index`: the best six travel as image blocks. **The first registry page with a twin**, because a look answers a question an agent asks before a Get ("what would I get?"). The rest were the browser's until 2026-10-08, when Ask's agent needed them to find art (`search`, `find_topics`, `artist`, `similar_artists`, `work`, `topic`; `build-plan-ask-agent.md` Chunk 02). It holds up to `LOOK_HOLD_SECONDS` (30 s) until no source is still asking, then sends the pictures the store keeps and fetches the rest together, the whole call within `MODEL_LOOK_BUDGET_SECONDS` (40 s) of the client's 60; a picture not arrived by then is listed with a null `image_block_index` and said in `notice` to come with the next call, since its fetch goes on into the store. The notice is the look's own: it says why a picture did not come (not arrived in time, or nothing keepable). A picture's `width`, `height`, `fit` and `selection_rationale` are the browser's names; the action's tips map them onto `list_images`' |
| `GET /api/registry/search?q=&prefix=&wide=` | The registry's half of the top-bar search and of the results page (ruling 2). `q` is cut into words, and nothing but words reaches the registry, so search syntax typed by a curator is dropped; `prefix=true` reads the last word as the start of one. `state` is `known` \| `too_short` (under three letters: nothing asked) \| `not_configured` \| `unavailable`, with a `note` for the last two. `wide=true` returns the results page's longer lists (up to 10 artists and 40 works; 20 until 2026-12-24) and is kept apart. `artists` (up to 3, from Wikidata's name search: `qid`, `name`, `born`, `died`, and the library's `artist_id` where held) and `works` (up to 5 works of visual art, **in the order to show them**: since 2026-12-24 those the words name first, except under `prefix`, whose last word is not whole, then the rest, each by sitelinks: `qid`, `title`, `year` or null, `named`, whether the words are its title, its title and its maker's name, or, where no Wikipedia has written of a work called just that, the start of the best known title they begin (ten Wikipedias or more), `sitelinks`, `image` only ever a Commons file URL, `creator` with its library `artist_id`, `held_artwork_ids`, and `pictured_artwork_id`: the first of those held works that holds an Original, whose thumbnail (`/api/works/{id}/thumbnail`) pictures the row, null when the row is not held or none of its held works holds one, so a page says *No picture* rather than asking for a thumbnail that cannot be made; added 2026-11-19, additive). Kept per folded query, `prefix` and `wide` for a week, across restarts; a failure is not. Every registry string is untrusted text. **Built 2026-10-01.** | Registry identity | `art_discovery(action='search', q=…)`, as `wide=true` answers, in the same fields, `pictured_artwork_id` among them since 2026-11-19 (added 2026-10-08 for Ask's agent, `build-plan-ask-agent.md` Chunk 02; `test_registry_tools.py`). Until then: none, the typeahead being the browser's |
| `GET /api/registry/artists/{qid}/similar` | *Similar artists* on the Artist page, held or not (ruling 4). Up to 12 visual artists sharing a movement (`P135`), by sitelinks, each with `qid`, `name`, `born`, `died`, `images` (their works with a free image, so a curator sees who cannot be supplied) and the library's `artist_id` where held. `state` `known` \| `not_configured` \| `unavailable`, with a `note` for the last two. A malformed QID is a 400. Kept per artist for a week, across restarts; a failure is not. Every registry string is untrusted text. **Built 2026-10-01.** | Registry identity | `art_discovery(action='similar_artists', qid=…)`, the same fields (added 2026-10-08, as `search`'s twin was) |
| `GET /api/topics`, `GET /api/topics/{qid}` | Discover › Topics and the library's half of a Topic page (`build-plan-topics-and-destinations.md` Chunk 04), **read from the facet rows alone, so neither waits on Wikidata**. `/api/topics` is `{state, note, kinds: [{kind, topics: [{qid, label, works}], offered: [{qid, label}]}]}`: one group per kind, always all four in the order `period`, `movement`, `subject`, `medium`, each topic by label with `works` the library's works in circulation carrying it. `offered` (added 2026-10-08, `build-plan-lists-settings-and-scale.md` Chunk 09, additive) is the server's fixed list `OFFERED_TOPICS` of that kind in its order (the centuries from the 13th to the 21st under `period`, at most twelve movements under `movement`), without any topic a held work is in under any kind, so none is listed twice; empty when `state` is `not_configured`. `/api/topics/{qid}` is `{state, note, qid, label, kinds, works}`: `label` and `kinds` are what the library's works carry the topic as (null and empty for a topic none is in, which is not an error: a Topic page reached by search is ordinary), and `works` are those works in circulation as grid cards (`WorkOut`), by title. `state` is `known`, or `not_configured` with a `note` saying topics need `WIKIDATA_USER_AGENT`, when the rows are whatever an earlier configuration recorded. A malformed QID is a 400. Labels are registry text. Each facet on `GET /api/works/{id}` gains `value_qid`, an added field: the Topic page it opens for the four topic kinds, or null; for the `artist` facet (derived since 2026-12-14) the artist's own item, which opens the Artist page and never a Topic page. **Built 2026-10-02.** | `WorkFacet.value_qid` (`data-model.md` Q25-Q28) | `art_catalogue(action='topics')`, the same fields; `art_catalogue(action='topic', qid=…)`, the same fields with `works` as the tool's work summaries |
| `GET /api/topics/{qid}/registry`, `GET /api/topics/{qid}/works`, `GET /api/topics/{qid}/artists` | The registry's half of a Topic page, each asked separately after the page draws, as the Artist page's `/registry` and *Similar artists* are: a period's works took 7 to 26 seconds (`wikidata-findings.md` § Topics). `/registry` is the head, `{state, note, qid, label, kinds, description, start, end}` (`kinds` every kind Wikidata's classes give it, the one its works are found by first; `start`/`end` a period's years). `/works` is *Representative works*, `{state, note, works: [{qid, title, sitelinks, year, image, creators: [{qid, name, artist_id}], creator_unknown, state, held_artwork_ids, pictured_artwork_id}]}` (`pictured_artwork_id` added in wave 2b, 2026-11-20, Chunk 40: the first held work of the row that holds an Original, as on the search's works, through `CatalogueService.pictured`; null otherwise): the 50 most renowned by sitelinks, in a movement's list only those that may be said to be of it (the work itself is, or its artist is known for it and it was made in its years: `library/movements.py`, 2026-12-24), and for a movement or a subject up to 24 more where few of those are pictures made to hang that Wikidata has an image of; the pictures first, then what its item does not say, then sculpture and buildings, each by sitelinks, except in a medium's list, which is by sitelinks alone; and one entry for one title by one artist, the one held, else the one with an image, unless the title only names a kind of picture (*Untitled*, *Self-Portrait*) *(2026-12-24, `build-plan-art-first.md` Chunk 14)*; `state` `held` (the library holds it in circulation, **matched by QID**, with `held_artwork_ids`), `image_found` or `no_image`; `image` only ever a Commons file URL; `creator_unknown` a maker recorded as unknown. `/artists` is `{state, note, artists: [...]}`, up to 12, each as *Similar artists* lists one. Section `state` is `known` \| `not_found` \| `not_configured` \| `unavailable`, with a `note` for every state but `known`. Always a 200 for a well-formed QID; a malformed one is a 400. `/works` and `/artists` wait up to Wikidata's own 60 s, since a named period's took 26-60 s; the head keeps the pages' 20 s. Kept per topic for a week, across restarts (`kept-answers.sqlite`); a missing item and a failure are not; *Held* is read fresh. Every registry string is untrusted text. **Built 2026-10-02.** **`/works` streams when asked with `Accept: application/x-ndjson`** (added 2026-10-08, `build-plan-lists-settings-and-scale.md` Chunk 09, additive): one `/works` object per line as each of Wikidata's answers lands, each carrying `complete`; the ranked works first with `complete: false` (`creators` empty and `creator_unknown` false because not yet said), then the same works with their makers and `complete: true`. A kept answer, an outage and every non-`known` state are one complete line. Asked any other way it answers the last line alone as JSON, as before, with `complete: true`. The topic sweep's thread warms the kept head and works of every `offered` topic whose answers are missing or a week old, a topic at a time, stopping at the first refusal: at most three queries per topic a week. | `TopicService` (Chunk 03) | `art_discovery(action='topic', qid=…)`: `/registry`'s fields, with `/works` (as its complete answer) and `/artists` under `works` and `artists`, each keeping its own `state` (added 2026-10-08, as `search`'s twin was) |
| `GET /api/registry/topics?q=` | Topics Wikidata's own search finds for a typed name, filtered to the four kinds, for Discover › Topics' search and the masthead search's Topics group: `{state, note, topics: [{qid, label, kinds, description, start, end}]}`, `state` `known` \| `not_configured` \| `unavailable`. An empty `q` asks nothing. Kept for a week by the text typed, ignoring case, across restarts; a failure is not. **Built 2026-10-02.** | `TopicService.named` (Chunk 03) | `art_discovery(action='find_topics', q=…)`, the same fields (added 2026-10-08, as `search`'s twin was) |
| `GET /api/works?artist_id=` | One artist's works, by the work's own link to its artist rather than by the `artist` facet, which since 2026-12-14 is derived from that same link (`data-model.md` § WorkFacet) and filters by the artist's name, so two artists sharing a name share its value; this parameter names one artist by id. Narrows the page, the total and every facet count alike. **Built 2026-10-01.** | `Artwork.artist_id` | `art_catalogue(action='list', artist_id=…)`, an added optional parameter |
| `image_doubted` on registry works | True where a work's `image` may not be a picture of the work itself, because Commons files it as a photograph of something else: a mural or a stamp made after it, its artist, the people in front of it (`library/reproductions.py`; what was measured is in `wikidata-findings.md` § A photograph of something else). On `GET /api/registry/search` (`works`), `GET /api/registry/works/{qid}`, `GET /api/registry/artists/{qid}`, `GET /api/artists/{id}/registry` and `GET /api/topics/{qid}/works` (`works`). `image` is still given, for a page to show with a plain sentence beside it. **Such a work is in no list of works offered**: not `/today/finds`, not `/beyond`. Kept from search or its page, it waits in New arrivals (`not_compared`) unless its recorded size already rules every scan out, since no scan is vouched for by that picture. False where it was looked into and nothing speaks against it, for a work made before 1900 or with no picture, neither of which is asked about, and under the search's `prefix`, where nothing is. **Null where it was not looked into**: Commons did not answer, or, in a streamed `/works` line that is not `complete`, has not been asked yet. Null is no all clear: a client says nothing of the picture, and does not put it up by itself for a topic, an artist or a way in, which takes false; and it is in no list of works offered either. Kept with the answer it is on; one with a null is asked for again after two minutes and not a week, and stands until then, or for as long as Wikidata cannot be asked (`library/services/remembered.py`). Additive, **added 2026-12-24**, null the same day (`build-plan-second-walk.md` Chunk 03). | Registry identity | `art_discovery`'s `search`, `artist`, `work` and `topic`, the same field |
| `wanted` on registry works | Every answer that lists registry works with `held_artwork_ids` — `GET /api/registry/search` (`works`), `GET /api/registry/works/{qid}`, `GET /api/registry/artists/{qid}` and `/api/artists/{id}/registry` (`works`), and `GET /api/topics/{qid}/works` — also carries `wanted`: true when a wanted work (Wanted) is matched to that item. Reported beside `held_artwork_ids`, and beside the Topic works' `state` rather than as a fourth value of it, so a reader branching on `held` / `image_found` / `no_image` is unchanged; the page decides that held wins. Read fresh on every request, as *Held* is. Additive. **Built 2026-10-02** (`build-plan-library-screens.md` Chunk 03, #172). | `CandidateWork.wikidata_qid` with verdict `wanted` | Carried by the `art_discovery` registry twins (`search`, `artist`, `work`, `topic`), since 2026-10-08 |
| Held twins and `in_review` on registry rows | **A registry row is folded into its held twin** (ruling 7 of 2026-10-01, #275): in `GET /api/registry/search` and the Artist page's `works` (`GET /api/registry/artists/{qid}` and `/api/artists/{id}/registry`), `held_artwork_ids` names the library's works in circulation with the row's QID, or, for a held work carrying none, the ones whose title and artist match it (`work_dedup_key`, asked by the registry's name for the maker and by the library's name for a maker it holds by QID). A held work carrying a different QID is never folded by title. A search's `artists[].artist_id` likewise names a held artist with no QID whose folded name matches and whose life dates agree (`identity.years_agree`); never one the curator said has no item. So a held work or artist is one row. **`in_review`** (`{run_id, candidate_work_id}` or null) on each such work, and on each search artist, names a proposed work awaiting a verdict, the works New arrivals counts: matched by the item it was chosen by, or by title and artist for one proposed by name; on an artist, a proposed work naming them as its artist. Null whenever the row is held. The page shows *Waiting for review*, links `#review/{run_id}`, and offers no Get. Read fresh on every request. Additive. **Built 2026-10-07** (`build-plan-walls-work-and-trust.md` Chunk 07, server half). `POST /api/gets` skips an item in review with the reason `in_review`, so a caller that did not read the row cannot pay for it twice. | `twins.py`; `DiscoveryService.works_awaiting_review` | Carried by the `art_discovery` registry twins (`search`, `artist`), since 2026-10-08 |
| `GET /api/works?theme=` | One theme's works, filtered and counted like the rest of the catalogue: Works' *Filter* rail offers a theme beside the facets (the owner's ruling on #169, Radarr's filters). Narrows the page, the total and every facet count, and composes with `q`, every facet and `sort`. The binding composes two calls, as `GET /api/themes/{id}` does: Programming names the theme's work ids, and the Library lists within them as opaque ids, so it learns nothing about themes (`architecture.md` seam rule 1). An unknown theme is refused, naming it (`404` since wave 2b; it was `400`), rather than ignored, since ignoring it would answer with the whole catalogue labelled as the theme's; an empty theme is an empty page. **Built 2026-10-02.** **Every page also carries `themes`** (Chunk 02 of the Library screens plan): every theme by name as a filter option, `{theme_id, name, count, selected, disabled}`, its count the works it would select given every other filter but the theme, as a facet's count ignores its own kind, and `disabled` at zero unless selected. Two calls again, one per plane: the Library's `matching_ids` names what the other filters select, and Programming's `theme_counts` counts each theme's members among them. `art_catalogue(action='list')` carries the same list. | `ThemeMembership` (Programming), `Artwork` | `art_catalogue(action='list', theme=…)`, an added optional parameter |
| `POST /api/works/{id}/wikidata`, `POST /api/artists/{id}/wikidata` | The curator's word on which Wikidata item a work or artist is: body `{"qid": "Q160149"}`, or `{"qid": null}` for "there is none". A QID is trimmed and upper-cased; anything else (a URL included) is refused naming the shape. Since 2026-10-01 two more refusals, on both surfaces: an artist's QID another catalogue artist already carries (naming that artist), and, when a registry is configured, a QID Wikidata has no item for, or one it could not be asked about. With no registry configured, a well-formed QID is stored unchecked. The work route answers with the dossier, the artist route with `ArtistOut`. `WorkOut` and `ArtistOut` gain `wikidata_qid` and `wikidata_qid_set_by` (`matched` \| `curator` \| null), added fields. **Built 2026-10-01**; the Artist and Work pages call them from a control that looks a new item up first (`build-plan-one-world-search.md` Chunk 05). | `Artwork`/`Artist` registry identity (`data-model.md`) | `art_catalogue(action='set_work_qid'\|'set_artist_qid')`, new actions, where `qid='none'` says there is none; both fields added to every work and artist the tools return Since 2026-12-24 another item (or none) takes the old one's facts with it, on both surfaces: what the label was filled with from the old item and nobody has changed is empty in the answer, and filled from the new one soon after (`data-model.md` § Artwork, Filled facts) |
| `POST /api/themes/{id}/default` | Make this the theme newly accepted works join, taking the mark off whichever had it (`data-model.md` § Theme, `is_default`). Answers with `ThemeListOut`, because the act changes two themes. `ThemeOut` gains `is_default`, an added field. **Built 2026-10-01.** | `Theme.is_default`, `DefaultThemeOffer` | `art_theme(action='make_default')`, a new action; `is_default` added to every theme the tool returns |
| `DELETE /api/themes/{id}` | Delete. **The refusal it must reuse is already built** — see below. **Built 2026-08-12**; answers with `ThemeListOut`, the themes that remain, so the list repaints from the response like every other membership act. | `Theme`, built, and `DisplayService.delete_theme`'s guard with it | `art_theme(action='delete')`, built and wired to that guard |
| `/api/conversations`, every route | **Retired 2026-10-09** with the stored conversations (`build-plan-ask-agent.md` Chunk 04); each answers 404. Ask's thread is `/api/ask` below. | none | none |
| `GET /api/ask` | Whether Ask can answer here: `{"available": bool}`, false with no key. Read by the page before a thread is open, so opening Ask writes nothing. **Built 2026-10-08** (`build-plan-ask-agent.md` Chunk 03). | none | none (Ask is the agent; it is not offered as a tool) |
| `POST /api/ask/threads`, `GET /api/ask/threads/{id}` | Open an empty thread (201; spends nothing), and read one back: `thread_id`, `available`, `replying`, and `turns`, each `{asked, events}` with the events exactly as its reply sent them. 404 for a thread the server does not hold: threads live in memory, at most 20, each keeping its last 10 turns (`TURNS_REMEMBERED`; the oldest go first, whole turns, and the model is sent no more), and a restart forgets them (the owner, 2026-10-08). The page answers a 404 on a send by opening a new thread and sending the words there. **Built 2026-10-08.** | in memory, not stored | none |
| `POST /api/ask/threads/{id}/replies` | The curator's words (`{"words"}`, 1–4,000 characters). **Spends without asking** (the owner, 2026-10-08). Answers `application/x-ndjson`, one 3tears stream event a line: `stream_start`, `stream_token`, `tool_call_start` (`arguments_summary` is the step in the curator's words), `tool_call_end`, then exactly one of `stream_end` (`metadata`: `cost_usd`, `uncosted`, `summary`, `steps`, `cards`; `summary`, added in wave 2b, is the reply's cost in `SpendTotal.words`, "at least" when a call reported no cost, and is what the page shows) or `stream_error` (`code` `STEP_LIMIT`, `BUDGET_SPENT` for OpenRouter's 403 naming the key's limit, `AGENT_FAILED` or `AGENT_CANCELLED`, and a sentence to show). A card is a work, artist or topic the answer names that a tool returned: `kind`, `qid`, `label`, `detail`, `held`, `kinds`, `image`. `proposals` *(2026-12-29)* are the arrangements the reply proposed, the last of each order, as `art_theme(action='propose')` gives one: `name`, `arranged_by`, `placings`, `works`, `groups`, `undated`, `unplaced`; `POST /api/themes` with the first three makes it. `scans` *(2026-12-29)* are the works the reply looked for bigger scans of, `{artwork_id, title}` each: which works and not what was found, since the search outlives the reply and the page asks how it stands. Refused before the stream opens: 404 unknown thread, 503 no key, 409 a reply already running. **Built 2026-10-08.** Internal to the browser client, unversioned. **Each reply billed anything writes one `SpendRecord` (`ask_tokens`)**, however it ended, so `art_discovery(action='spend')` includes it (#337, 2026-11-09). | `SpendRecord` (`ask_tokens`) | none |
| `GET`/`POST /api/affinities`, `DELETE /api/affinities/{id}` | The Taste screen, and every reaction on a card Ask offers or an Artist page. **Built 2026-08-12**; `POST` upserts on (`kind`, `value`) and writes only `stated` (§ `art_taste`). | `Affinity`, built | `art_taste(action='list'\|'set'\|'delete')`, built — see below and § `art_taste` |
| `GET /api/works/{id}/mat/candidates/estimate` | What *Ask for three…* would cost: `MatCandidatesEstimateOut`, `{estimated_cost_usd, tier, basis, available, note}`. The figure is `MAT_CANDIDATES_ESTIMATE_USD`, a configured bound for one call at the mat model's full output reservation (default `0.002`, tier `$`), never a limit; `available` is false, with `note` saying why, on a server with no OpenRouter key and for a work with no picture on disk. Asks nothing and spends nothing; an unknown work is `404`. **Built 2026-12-22** (backlog wave 2, #379). Internal to the browser client, unversioned. | — | `art_catalogue(action='mat')`'s `candidates_estimate` |
| `POST /api/works/{id}/mat/candidates` | Asks the vision model, once, for three mat colours to pick from (`MAT_CANDIDATES_PROMPT`, a second prompt beside the first preparation's, which is unchanged). Answers `MatCandidatesOut`: `offer_id`, `artwork_id`, `candidates` (`{index, hex_rgb, reason, lifted_from}`, at most three, distinct after a colour below the mat floor is lifted to it, `lifted_from` naming the model's own), `model_id`, `cost_usd` and `expires_at`, thirty minutes on. The offer is kept in memory, at most 64 at once, and a restart loses it; nothing is recorded as the mat until a pick (`POST …/mat` above). **It spends**: the call is recorded in the spend ledger as `mat_color_vision` against the work, at its cost when it answered (even when nothing in the answer could be offered), at $0 with its cost unknown when it was sent and never said, and not at all when it never reached the model. Refused `400` before anything is asked on a server with no key, or for a work with no picture; `400` with what was spent when the model offered nothing usable; `404` for an unknown work. **Built 2026-12-22** (backlog wave 2, #379). Internal to the browser client, unversioned. | spend ledger (`mat_color_vision`) | `art_catalogue(action='mat_candidates')`, new; `set_mat_color` takes `offer_id`, `index` |
| `POST /api/works/{id}/commentary` | A work's commentary, the curator's own line on its label (`data-model.md` § Artwork): body `SetCommentary`, `{"commentary": "…"}`, or `{"commentary": null}` to clear it; the key is required (`422` without it). Trimmed at its ends; nothing left after trimming clears it; a line break inside it is kept, `\r\n` and a lone `\r` stored as `\n` and each counted as one character; over 280 characters (`MAX_COMMENTARY_CHARS`) is refused `400` naming the cap; an unknown work is `404`. Answers `WorkDetailOut`, read back after the write. A change is journalled (`catalogue.commentary_set`, its length, never its words) and announced as `work.label_changed`, so every wall's feed carrying the work is republished with the new label. **Built 2026-12-22** (backlog wave 2, #126). Internal to the browser client, unversioned. | `Artwork.commentary` | `art_catalogue(action='set_commentary')`, new |
| `GET`/`POST /api/works/{id}/mat` | The Work page's mat control. Both answer `WorkMatOut`: `current` (a `MatColorOut` or null), `presets` (`{key, label, hex_rgb}`, darkest first) and `derived_hex_rgb`, what re-deriving would record, worked out and not recorded, null with no readable original image (logged as `mat.derivation_unavailable`), and, since backlog wave 2 (#379), `candidates_estimate`, the estimate route's answer below. `POST` takes `SetWorkMat`, exactly one of `{"preset": key}` (recorded `manual`), `{"derive": true}` (recorded `derived`) or, since #379, `{"offer_id": …, "index": n}`, one of an offer's colours (recorded `vision_model`, with the offer's reason and model; any other field sent beside it is ignored, so a client cannot put the model's name on a colour it chose); free either way, and the previous colour is kept. A pick is refused `400` naming why for half of one, an offer this server does not hold (unknown, or lost to a restart), one that has expired, one made for another work, or an index it does not have. Refused 400 in the service's words for both or neither, an unknown preset, no original on disk or a colour under the floor; an unknown work is `404` since wave 2b (it was `400`). **Built 2026-10-16** (#91; shaped by that item, as below said it would be). Internal to the browser client, unversioned. | `MatColor`, `MatMethod.DERIVED` added | `art_catalogue(action='set_mat_color', preset=…)`, `preset` added, `derived` among its choices |
| `POST /api/walls/{wall_id}/next` | The Walls screen's Skip. Answers `{wall_id, work_id}`: the work the wall's republished feed now starts with, which is what was published, not what the screen shows. Refused by name (400) on a wall with no feed or an empty one. **Built in wave 4g, 2026-10-10**, replacing `POST /api/directives` (shape settled and built 2026-08-12, see below), which is gone with the directive. | the wall's feed | `art_display(action='next')`, built |
| `GET /api/settings`, `POST /api/settings/{key}` | The household's settings (`build-plan-unattended-settings.md` Chunk 01, 2026-11-09). `GET` answers `SettingListOut`: every setting in `SETTINGS`' order, each `SettingOut` (`key`, `label`, `value`, `default`, `source` `environment` \| `stored` \| `default` \| `set_aside` (a stored choice this release or deployment no longer allows, so the default applies: #417, 2026-11-09), `locked`, `environment_variable`, `description`, `choices`, `kind` `choice` \| `money` \| `text`, `section`, `updated_at`, `updated_by`, `set_aside_reason`, a sentence naming the setting and the stored value, null unless set aside). `POST` takes `{"value"}` in the setting's own spelling and answers the setting. Refused 400 in the service's words for a value it cannot take (naming what it can) or one the environment locks (naming the variable); an unknown key is `404`, naming the keys, since wave 2b (it was `400`). A change applies at once: labels read `label_units` when each is built. Internal to the browser client, unversioned. | `StoredSetting` | `art_settings(action='list'\|'set')`, a new tool, in the route's field names: every surface may change every setting (the owner, 2026-11-09) |
| `GET /api/unattended` | Whether agent work may start with nobody watching, and what it has spent this UTC month: `UnattendedOut` (`switched_on`, `allowance_usd`, `spent_usd`, `remaining_usd`, `may_start`, `refusal` `off` \| `no_key` \| `allowance_spent` or null, `sentence`). Read by Settings › General's *Unattended work* section (`build-plan-unattended-settings.md` Chunk 03). Internal to the browser client, unversioned. | `SpendRecord` through its run's `initiated_by` | `art_settings(action='unattended')` *(Wave 2b, 2026-11-20, Chunk 60:)* `summary`, this month's unattended spend in words, "at least" when a call never said what it cost (`UnattendedOut`, `SpendTotal.words`). |
| `GET /api/watches`, `GET /api/watches/{id}`, `POST /api/watches`, `POST /api/watches/{id}`, `DELETE /api/watches/{id}` | The household's Watches (`build-plan-watches.md` Chunk 03, 2026-11-09). Each answers `WatchOut` (`watch_id`, `intent_text`, `enabled`, `cadence` or null to follow `unattended_cadence`, `effective_cadence`, `monthly_cap_usd` or null, `effective_cap_usd`, never more than the allowance, `created_at`, `created_by`, `updated_at`, `updated_by`, and where it stands (Chunk 05): `last_attempt_at`, `last_run_id`, `last_run_status`, `last_refusal`, `next_due_at`, `overdue`, `in_flight`, `spent_usd` and `sentence`), the list `WatchListOut`, unpaged. `POST /api/watches` takes `CreateWatch` (`intent_text`, and `cadence`, `monthly_cap_usd`, `enabled`, each optional); `POST /api/watches/{id}` takes `UpdateWatch`, whose absent fields stay and whose empty `cadence` or `monthly_cap_usd` clears it. `DELETE` answers what was removed. Refused in the service's words: an unknown id `404` since wave 2b (it was `400`); `400` for empty or over-long words, an unknown cadence, a cap that is not dollars to the cent or is above the unattended allowance. Internal to the browser client, unversioned. | `Watch` | `art_watches`, a new tool, in the route's field names *(Wave 2b, 2026-11-20, Chunk 60:)* each `WatchOut` also carries `summary`, what the Watch has spent this month in words, counting its unknown-cost calls. |
| `GET /api/spend` | System › Spend's history, across runs. **Built in wave 2b (2026-11-20, Chunk 36)**: `SpendHistoryOut`, `months` (the current month and up to 11 earlier months that spent anything, newest first) and `older_months` (how many earlier months with spending are not listed). Each month is `{year, month, cost_usd, unknown_cost_calls, summary, categories, gets, unknown_calls}`: `categories` one row per spend category with its calls and figure, `gets` each Get's own calls and figure (not its family's), `unknown_calls` each call whose cost is unknown (`spend_id`, `category`, `occurred_at`, `model_id`, `run_id`); every `summary` is `SpendTotal.words` (`arrt/src/arrt/library/services/spend_history.py`). Read-only. | `SpendRecord`, built | `art_spend(action='history')`, the same fields (Chunk 53); `art_discovery(action='spend')` still answers one Get's or one month's figure |
| `GET /api/system/about` | The end of System › Status: `{version, commit, started_at, uptime_seconds, python_version, manifest_schema, plugin_interface, art_root}` (`AboutOut`). `commit` is the image's `ARRT_COMMIT` build argument, null when the build recorded none or it is not a hexadecimal commit; the two versions are `major.minor`. The browser shows `art_root` only under `?debug`. Added 2026-12-22 (`build-plan-backlog-wave-2.md` Chunk 10). | the process | `art_display(action='about')`, the same fields |
| `GET /api/system/logs?level=&limit=` | System › Logs: the newest log lines since the server started, newest first, from the in-memory ring of 2,000 (`observability-strategy.md` § What the server says of itself): `{lines, level, limit, held, capacity, unformatted}` (`LogsOut`), each line `{time, level, logger, event, message, fields}` as the journal's formatter wrote it, scrubbed. `level` (`DEBUG` to `CRITICAL`, any case) returns that level and above; `limit` defaults to 200. A level not known, or a limit outside 1 to 2,000, is refused by name, `400`. Added 2026-12-22. | the process's log ring | `art_display(action='logs')`, the same fields and refusals |
| `GET /api/system/tasks` | System › Tasks: every background job once it has started, in the order each started: `{tasks: [{task, title, schedule, interval_seconds, wakes_early, running_since, last_started_at, last_ended_at, last_seconds, last_outcome, last_detail, next_due_at}]}` (`TasksOut`). `last_outcome` is `ok` or `failed`, null before a pass has ended. Read-only: nothing here runs a job. Added 2026-12-22. | the task board, in memory | `art_display(action='tasks')`, the same fields |
| `GET /api/today` | A picture chosen for today and the ways on from it (`build-plan-art-first.md` Chunk 03, 2026-12-23): `TodayOut`, `{date, lead: {work, why, wall}, detail: {work, region: {x, y, width, height}}, thread: {kind, value, works}, unseen: [{work, last_hung_at}], anniversary: {years, works}, waiting}`. The same all day in the household's time zone (`TIME_ZONE`), and another tomorrow. `lead` is a work a wall is showing now, else the day's; `why` is a reason (below). `region` is fractions of the picture. `thread` is three to six works sharing one thing. `unseen` is empty until a wall has reported showing anything. `anniversary` is said about once a week. `waiting` is the works in New arrivals a person has still to judge. A part with nothing true to show is null or empty, and no work is in two parts. The catalogue and the walls' reports alone: no network, no model. | derived on the read | `art_wander(action='today')` |
| `GET /api/today/finds` | Eight works not held, each with why, another eight the next day while there are others, and on the days a small library begins with up to twelve: `{finds, state, reason}`. Pictures made to hang (paintings, prints, drawings, photographs, posters, textiles, mosaic and stained glass, read from what Wikidata says a work is and is made of: `library/forms.py`) come first; a sculpture or a building is among them for its own artist, or to bring a day of few pictures to eight *(2026-12-24, `build-plan-art-first.md` Chunk 14)*. One title by one artist is offered once, with every reason it has. **A library that holds nothing and has said nothing to go on is offered well known pictures**, others each day, each with the reason `chosen` *(2026-12-24, Chunk 14; the page had three works of its own to start from)*, **and goes on being offered eight of them until what it holds and loves leads to eight in a day**, with up to four that do follow first among the answer, no more than two by one artist across both; a day that was showing them goes on showing them, less what was taken *(second walk, 2026-12-24: until then the first work kept took all of them away)*. One of them that follows as well gives that reason first and `chosen` last. Its first three days are twenty-four the server carries the names of (`library/services/first_edition.py`), and the days after are pictures of a few movements; the carried ones stand in whenever nothing is gathered, so an empty library is answered `ready` with eight at the first request, before the job has run and with Wikidata silent *(2026-12-24, Chunk 15)*; one that holds works none of which is matched yet is answered as an empty one is *(second walk; it was `nothing_to_go_on`, which this route no longer answers)*. Each find is an `OfferedWorkOut`: `{qid, title, artist, artist_qid, year, image, state, in_review, reasons, picture}`, `picture` being `{width, height}` in pixels for the ones the server carries and null for any other, since Wikidata does not say *(second walk, 2026-12-24)*, its `state` `image_found` (nothing done about it), `in_review` (with the card to open), `getting`, `wanted` or `declined`; a find is always `image_found`. The answer's `state` is `ready`, `gathering`, or `unavailable` with a `reason`: `not_configured` or `registry_unavailable`. Read from what the daily job *Today's finds* gathered (System › Tasks): opening the page never asks Wikidata. | `KeptAnswer` (`today.finds`) | `art_wander(action='finds')` |
| `GET /api/search?q=&limit=` | What is held that a few half-remembered words fit (2026-12-24, `build-plan-art-first.md` Chunk 15): `{works: [{work, matched, named}], total, by_words}`, 50 unless `limit` (1 to 200) says otherwise. A work answers by its title, its artist's name and what is written of it, as `GET /api/works`' `q` reads them, and by what it is: `matched` is `[{kind, value}]`, each `nationality` (a country finds its people, and *British* the English), `movement`, `subject`, `palette`, `medium` (*print* finds an etching), `era` (the decade or century asked for, "1950s", "19th century", or the date as written) or `description` (the word, in the text about it); empty where the title or the artist's name answered. `named` is whether the words are the work's title, or its title and its artist's name, and is true of none where they are an artist's name. Every word must be answered by something; words that ask for nothing ("the", "from", "picture") are passed over. In order: named by title or artist, then by what the work is (of a colour, the pictures that are most of all that colour first), then by what is written of it. `by_words` is how many `GET /api/works` finds with the same `q`, which is what Collection shows for them; everything it finds is here too. The search results page reads it. The catalogue alone: no network and no model. A `limit` out of range is a 400. | derived on the read | `art_wander(action='search')` |
| `GET /api/works/{id}/related` | The held works to go to from one: `{related: [{work, reasons}]}`, at most twelve, the closest first. What few works share counts for more than what many do; no artist has more than three places and no one first reason more than four, so a library that shares little answers with fewer. The last one or two are `surprise`: they share nothing listed, and are the same for the same work every time. The catalogue alone. 404 for an unknown id. | derived on the read | `art_wander(action='related')` |
| `GET /api/works/{id}/beyond`, `GET /api/registry/works/{qid}/beyond` | Works not held that a work leads to, by its artist, its movement and its subjects, each with a picture that shows it and not a diagram of it or, as far as Commons says, a photograph of something else (`image_doubted`), and each reason one a person would give (a genre, a word like *tree* and *modern art* are none: `library/subjects.py`, `library/movements.py`, 2026-12-24): `{beyond, state, reason, complete}`, the works as `/today/finds`' and `state` `ready` or `unavailable` as there. One the library holds is never among them, nor another item of the work itself (a cast, an impression), and one turned down comes last. What is made to hang comes first as in `/today/finds`, and other works fill an answer only up to six; **from a sculpture or a building the preference turns round**, and an answer with nothing else in it is given whole *(2026-12-24, `build-plan-art-first.md` Chunk 14)*. One title by one artist is offered once. Asks Wikidata, from what is kept where it can, and answers within six seconds with what came back; `complete: false` says a part was late, and the same request a little later has it. **An answer that is empty while something could not be asked is `unavailable` with `registry_unavailable`**, never an empty `ready`: Wikidata was late or silent, or Commons could not say what the pictures are of. Where Commons left some works out and others are offered, the answer is `ready` and `complete: true`, so a later request may hold more. 404 for an unknown id, 400 for a malformed QID. | derived on the read | `art_wander(action='beyond')` |
| `GET /api/works/{id}/life` | When a work came and where it has hung: `{added_at, first_hung_at, last_hung_at, times_hung, walls: [{wall_id, name, times}], counted_since}`. `counted_since` is when the record of what the walls show begins, where that is after the work came: before it nobody knows, so say "since then" and not "never". A wall removed since has a null `name`. | `Showing` | `art_wander(action='life')` |

**A reason is a kind and a value, and the client writes the words** (added
2026-12-23, `arrt/src/arrt/library/reasons.py`). Each is a fact about the work it
stands beside, and a work with no true one is not offered. Between two works:
`artist`, `movement`, `subject`, `palette`, `medium` and `decade` name what is
shared; `year` is the offered work's own year, within five of the other's; and
`surprise` (null) shares nothing. Why a work leads today: `on_wall` (the wall's
name), `anniversary` (how many years, "100"), `oldest` (its date as written),
`largest` and `smallest` ("243.8 × 731.5 cm"), `only_decade`, `only_medium` and
`only_by` (the decade, the medium, the artist it is the only one of), `one_of`
(how many by its artist are held, "3"), `taste` (what the household said it
loves or likes, in its own word), `new` and `unseen` (a date), `never_hung` and
`chosen` (null: the date chose it, and nothing more is claimed).

**Facet counts ride on the works response rather than getting a route.** They are
an answer to the same question the grid answers — *what does this filter set
select?* — and two routes would give a curator two answers to it, which is the
defect shape this codebase has already shipped once and argues against in the
review view's own source. The cost is that counts are recomputed on page 2 of a
grid that did not change them. That is accepted rather than optimised away, on a
loopback service serving one household; **revisit trigger:** the recompute shows
up in the collection's response time on the real thousands-scale corpus.

**How the filters are carried, and what comes back.** `q` is free text, split on
whitespace, and every word must appear somewhere in the work's title, description,
commentary, medium or date, or in its artist's name; a second word narrows rather
than widens. **Case, accents and ligatures are ignored on both sides**, so `dali`
finds Dalí, `strasse` finds Straße, `hammershoi` finds Hammershøi, and a name a
source stored decomposed matches the one a keyboard types (`search_fold` in
`arrt/src/arrt/persistence/folding.py`; built 2026-10-01). At most eight words are accepted (more is refused, because dropping the
surplus would silently *broaden* the answer). Each facet kind is its own repeatable
parameter named for the kind — `?movement=Baroque&movement=Rococo&era=17th+c.` —
repeated rather than comma-joined, because a facet value may contain a comma and a
separator the data can hold is a parser that goes wrong on the data. **Values
within one kind mean *either*; two kinds mean *both*.** The response carries a
`facets` array of one group per kind, always all six and always in vocabulary
order, each with its `options` (`value`, `count`, `selected`, `disabled`),
`total_values` and `truncated`. Options are ordered commonest first and capped at
fifty per kind — an `artist` rail on a thousands-work catalogue is a scroll rather
than a choice — with any *selected* value kept whatever its count, since the
control that removes a filter is the option itself. `art_catalogue(action='list')`
takes the same six arrays and `q`, and returns the same groups.

> **Measured 2026-08-12 on the 4,000-work corpus, and the FTS5 question is
> settled: `LIKE`, and no full-text index.** Run
> `cd arrt && uv run python tools/search_latency.py` to reproduce; figures are
> medians of 50 runs on an Apple-silicon laptop, and the tool prints p95 and worst
> beside them.
>
> | | median |
> |---|---|
> | The whole response, unfiltered first page | **5.9 ms** |
> | The whole response, one facet chosen | **17.9 ms** |
> | The whole response, a search term | **24–33 ms** |
> | The `LIKE` clause on its own | **1.0–1.7 ms** |
> | The same term through an FTS5 index | **0.01–0.19 ms** |
>
> **FTS5 is genuinely two orders of magnitude faster and is still the wrong
> answer, for two reasons and only the second is about speed.** It matches whole
> tokens, so a search for `harb` finds nothing at all where `LIKE '%harb%'` finds
> "harbour" — the contains-match a search box is expected to do would have to be
> taught to the curator as a prefix operator, or given up. And the clause is not
> where the time goes: 1.5 ms of a 30 ms answer. Replacing it would buy about 5%
> of the response for a second copy of every searched column, kept in step by
> triggers, on a file whose whole appeal is that it can be copied to a backup and
> back. *(The measurement is the number; this paragraph's account of where the
> time goes is inference from the per-part timings in the same tool run.)*
>
> **The revisit trigger above fired, and was answered by fixing the query rather
> than by dropping the counts.** Recomputing them cost 57 ms unfiltered and 101 ms
> with a search term — on a laptop, so several times that on the Pi this is
> deployed to. Two changes took it to the table above: a facet count no longer
> restricts itself to a set of works when nothing narrows that set (the collection's
> *first* screen is exactly that case), and the kinds the curator has not filtered
> on are counted in one statement instead of five, which is not an exception to the
> exclusion rule but a consequence of it — dropping a kind's own selection leaves
> the same query for every kind that has none. **Counts still ride on the works
> response.** The trigger now reads: revisit if the recompute shows up again on the
> real corpus, measured with the tool above rather than estimated.
>
> **Re-measured 2026-10-01 when search began ignoring accents**, same tool, same
> laptop. Folding runs in Python, once per work per evaluation of the clause, and
> remembers what it folded. A search response went from **26–35 ms** to
> **44–66 ms** median; the clause alone from **0.9–1.6 ms** to **5.3–6.0 ms**
> (the tool's *LIKE, folded* rows). **These time the fast path only**: the
> synthetic corpus's text is all ASCII (0 of 4,000 works otherwise), and half the
> owner's 40 works are not. Text shaped like theirs was measured separately, in
> `_FOLDS_REMEMBERED`'s comment (`arrt/src/arrt/persistence/folding.py`). Unfiltered and facet-only responses are
> unchanged, since they run no text clause. The FTS5 answer stands on its first
> reason, which the fold does not touch: a contains-match is not a token match.
> Note for whoever next revisits it: FTS5's `unicode61` tokenizer removes
> diacritics itself, so an index would fold for free; the cost is still the
> prefix-only match.

**Three built routes gain a wall, and this is the only change in this section to
something that already ships.** The operator ruled on 2026-08-12 that themes are
created globally and assigned per wall (`data-model.md` § ThemeAssignment), which
makes three of the routes above singular where the product is not:

| Route | Today | Becomes |
|---|---|---|
| `POST /api/themes/{id}/activate` | Changes *the* wall | Names which wall it hangs on. The wall is a required part of the request, **even while there is one and the answer is obvious** — the IA's rule that every act naming a wall keeps a confirmation from silently becoming wrong. |
| `GET /api/manifest` | What a theme would put on *the* wall | Takes the wall as well as the theme: exclusions are per-wall once two walls can hang different themes, and this route's whole job is to state a consequence before it happens. |
| `POST /api/directives` (built above) | An advance | Names the wall. `Directive` stops being a singleton and becomes one row per wall, so a `next` in the living room does not step the study. *(Since wave 4g, `POST /api/walls/{wall_id}/next`; the wall is in the path.)* |

**`art_display(action='activate')` (on `art_theme` until wave 2b's one break) and `art_display`'s other wall acts take the same parameter**, by
the parity requirement in `product-brief.md` item 8 — a model that can hang a
theme must be able to say where, and an action that guesses the wall is worse on
the tool surface than on the web one, because there is no confirmation dialog to
catch it.

**Built 2026-08-12**, and the one-wall installation is the degenerate case
throughout: one wall, one assignment, identical behaviour. **The inter-plane half
landed the same day** — `architecture.md` § One manifest per wall: one
`theme-manifest-{wall_id}.json` and one `display-heartbeat-{wall_id}.json` per
wall, with the display plane taking `WALL_ID` from its environment as it takes
`TV_ADDRESS`. No route carries a manifest's *bytes*, so nothing in the table above
changed shape for it; `GET /api/health` did, and its new shape is below.

### `GET /api/health` aggregates across walls — built 2026-08-12

The heartbeat became one file per wall, so "has the display plane reported"
stopped being a question with one answer and became "which wall has not". The
response is:

```json
{
  "walls": [
    {
      "wall_id": "…",
      "wall_name": "The living room",
      "heartbeat": {
        "path": "/srv/art/display-heartbeat-….json",
        "reported_at": "2026-08-12T09:14:02+00:00",
        "age_seconds": 41.2,
        "absent": false,
        "problem": null,
        "description": "This wall's Player last reported 41 seconds ago.",
        "reported": { "…": "whatever that Player reported, passed through" }
      }
    }
  ],
  "description": "Every wall has reported; the least recent is 'The study', 4 minutes ago.",
  "backup": { "…": "unchanged" },
  "sources": [
    {
      "name": "artic",
      "museum": "Art Institute of Chicago",
      "state": "loaded",
      "reason": null,
      "faults": 0,
      "last_fault_at": null,
      "last_fault_age_seconds": null,
      "last_fault": null,
      "description": "artic is loaded, with no faults since startup.",
      "distribution": "arrt",
      "version": "0.3.0",
      "api_major": 1,
      "provides": ["finds_images", "reads", "browses"]
    }
  ],
  "pictures": {
    "pictures_bytes": 52428800,
    "pictures_files": 600,
    "age_seconds": 212.0,
    "unreadable": 0,
    "description": "The picture store keeps 600 files, 52.4 MB, counted 212 seconds ago. Each picture is two files, one per size kept."
  }
}
```

**`pictures`** *(added 2026-10-06, `build-plan-picture-store.md` Chunk 02)* is the
picture store's size: every tier file under `ART_ROOT/pictures/` and their bytes,
from a walk reused for ten minutes, with the walk's age. It has no ceiling (owner,
2026-10-06), so this is a figure to watch, never a verdict. `unreadable` counts
directories and files the walk could not read: not zero is this machine's disk
refusing the store, the count is short by what they hold, and `description` says
so in place of "no pictures yet". `art_display(action='status')` carries the same
object under the same names and values, built from the same single reading
(`test_surface_parity.py`).

**`sources`** *(added 2026-10-03, `source-plugins.md` § Loading)* lists every
installed plugin, most preferred first, and is empty when none is installed.
`state` is `loaded`, `declined` (installed and not configured here) or `failed`
(installed and could not be loaded), carried as itself. `reason` and `last_fault`
are scrubbed of query strings (`security-model.md` § Source plugins).
*Added 2026-10-06:* `distribution` and `version` are the installed package that
registers the plugin, read from its metadata before the plugin's code runs (null
for one registered by hand, or a name two packages register); `api_major` is the
interface major the plugin was written for (null when it failed before saying);
`provides` is what its parts provide, `finds_images`, `finds_pages`, `reads` and
`browses`, and is empty for a plugin that did not load.
*Added 2026-10-11 (interface 1.4, #355):* `museum` is the name a curator knows the
plugin by, its module's `MUSEUM` or its `SourcePlugin.museum`, else its `name`;
never null. `GET /api/sources` and `art_discovery(action='source_plugins')` carry it
too.
*Interface 1.5 (2026-11-19):* the interface is now `1.5` in `GET /api/sources`'s
`interface_version`. A plugin may declare `api_minor` and per-call `deadlines`
(`source-plugins.md` § Versioning and errors), and the sentence the server
composes for each plugin, which Status, Settings › Sources and MCP show, says when
a plugin has answered nothing since startup but that it could not be asked, and
how many times. No field was added to any route.

**`heartbeat` is gone from the top level and is not coming back**: one reading for
an installation with two rooms is a reading that cannot name the room, which is
the entire reason the file was split. `walls` is ordered as `GET /api/walls`
orders them, so no surface has to hold two orderings.

**`description` is a summary of the readings beside it, not a fourth signal.** It
names the walls that have not reported — `"'The study' has not reported. …"` — or,
when all of them have, states the *least recent* age, because a sentence quoting
the freshest would read as an all-clear bought from whichever wall reported last.
It applies **no threshold and uses no verdict word**: whether four minutes is late
depends on whether that television was switched off on purpose, which this plane
does not know. A client must not derive a colour from it.

**The per-wall `heartbeat` object is byte-for-byte the shape the top-level one
had**, including `reported` being passed through unread — exactly one key
(`reported_at`) is contract, and inventing more on the reading side would be a
second contract the writer never agreed to.

`art_display(action='status')` mirrors this on the tool surface: it takes no wall,
returns `walls[]` with `count`, and states the same `observation` sentence from the
same readings.

**How the wall is actually carried, since the table above says only that it is.**
`POST /api/themes/{id}/activate` takes `{"wall_id": …}` as a request **body**;
`GET /api/manifest` takes `wall_id` as a **required query parameter**, having no body
to put it in. Stated because the two differ and a reader of the table above would have
no way to tell which was which. `GET /api/manifest` also echoes `wall_id` and
`wall_name` back, so a caller stating a consequence can name the room in words rather
than in a UUID.

**Four routes and three tool actions arrived with them**, none of which this section
had designed:

| Route | Tool | What it is for |
|---|---|---|
| `POST /api/walls` | `art_display(action='add_wall')` | Nothing else creates a wall. The migration makes the first one, on a new file only; a second room needs an operation. **Create here, rename at `POST /api/walls/{wall_id}`, delete at `DELETE /api/walls/{wall_id}`** *(until 2026-10-30 there was no delete, because what deleting a wall did to its assignment, its history and its Player had not been ruled on; the owner ruled on 2026-10-30, `build-plan-delete-a-wall.md` § Goals)* |
| `POST /api/walls/{wall_id}` `{name}` *(2026-10-27, `build-plan-ui-pass-walls.md`)* | `art_display(action='rename_wall', wall_id, name)` | Rename the wall. The name is trimmed; an empty one, or one another wall has, is refused, `400`, naming it. Nothing is republished: a feed never carries the wall's name. Answers the wall as `GET /api/walls` lists it |
| `DELETE /api/walls/{wall_id}` *(2026-10-30, `build-plan-delete-a-wall.md`, #391)* | `art_display(action='delete_wall', wall_id)` | Forget the wall for good. What it hangs comes down (the theme stays; a selection nothing else hangs is retired), its label panels caption nothing, its screen is freed, its pick in a scene being assembled goes, and its feed and heartbeat files are removed; its showings, history and the live scene's record stay. Not undoable. An unknown wall is refused, `404` since wave 2b (it was `400`), naming the id. The route answers the walls that remain, as `GET /api/walls` lists them; the tool answers `{deleted: {wall_id, name}}`. A Player that showed it meets an unassigned wall: `GET /client` stops listing it and its routes answer `403`, so the contract is unchanged |
| `GET /api/walls` | `art_display(action='walls')` | What rooms exist, what hangs in each, and what each wall's screen is doing (`display_state`, from 2026-10-08; § Clients). **From 2026-10-15** (`build-plan-shown-record.md` Chunk 02, #316): `last_shown`, the work the wall showed last whatever its screen does now, as `{work_id, started_at, until, ended}` (`until` is its end, or while `ended` is false its latest report), or null while it has shown nothing (`data-model.md` § Showing); and `upcoming`, up to three `{work_id, starts_at}` from the published schedule starting after now, the slot on the wall now not among them, empty with no feed. Every write that answers with a wall carries both. Additive. *(Wave 2b, 2026-11-20, Chunk 66:)* each wall also carries `waiting_for`, the health answer's (`WallOut.waiting_for`, `WallWaitOut`), from the one function every surface reads (`walls_waiting`, `arrt/src/arrt/services/health.py`): null unless the wall waits for a Player still being set up, when its `display_state` reads `silent`. `art_display(action='walls')` and `status`' walls carry the same object, and `test_surface_parity.py` pairs both wall records. The question asked before a hang reads it, and says the server's `words` for a waiting wall where it says everyone in the house sees a wall a Player shows change. *(Audit wave 3, 2026-11-25, additive:)* each wall also carries `report_problem`, why its last report cannot be read, as the health answer's `heartbeat.problem` says it, or null; the Walls card reads it and `waiting_for` from this answer and asks `/api/health` for nothing of a wall (`WallOut`). *(Second walk, 2026-12-24, additive:)* each wall also carries `scheduled`, the one `{work_id, starts_at}` (`SlotOut`, as in `upcoming`) the published schedule has up now whether or not a Player shows it, null in the wall's dark hours and with no feed: what Walls draws for a wall no Player shows. `art_display(action='walls')` carries it too. |
| `DELETE /api/walls/{wall_id}/theme` | `art_display(action='unhang')` | Takes the picture down. See § Deleting a theme for why this had to exist before the delete refusal could be made absolute. |
| — | — | `GET /api/themes` reshaped to `{theme, hanging_on[]}` per entry, because `ThemeOut.is_active` had nothing to become: "is it active" is now "which walls is it on". The MCP listing stays flat with a `hanging_on` key added, since a model reads a list better than a nesting. |

**`art_display(action='status')` still takes no wall, and the reason changed
underneath it on 2026-08-12.** § `art_display` above once said a wall parameter
would be a lie while the heartbeat was one file, and that the action would gain
one when the inter-plane chunk landed. That chunk landed and the heartbeat *is*
per wall now — so the old reason expired, and the action takes no wall anyway for
a new one: what it answers is "has every wall reported". It returns `walls[]`
with a count and one observation sentence, which is the aggregate question and
not a per-wall one, and a caller wanting one room reads the entry it wants out of
that list. See § `GET /api/health` aggregates across walls above, which this
paragraph must not be read as contradicting.

> **The reason above is now stated where the action is described, not only
> here.** It was written only here for a day, 1,150 lines below the table that
> still carried the expired claim — so the artifact contradicted itself in
> reading order and the first statement won. Recorded because the lesson is about
> placement rather than about heartbeats: a correction belongs at the claim.

**"Work delete" was the wrong word, and the route is archive.** The IA § Status
row asked for one; `data-model.md` gives `Artwork.status` exactly two values,
`accepted` and `archived`, with a state machine in which restoration is permitted.
A hard delete would have been this artifact inventing a destructive operation the
data model does not have — and it has downstream consequences a delete could not
carry. The IA row is corrected to match.

**Two of them, and the second is the one that reaches the room.** Archiving a
pinned work makes a directive unsatisfiable, which `data-model.md` already settles
by having `show_now` refuse an archived work. And archiving a work that is in the
**active** theme takes a picture off the wall: `architecture.md` records that
archive removes a work from the manifest and leaves it in the theme, with
`archived` the first of the five exclusion causes, and calls that silence
"precisely this product's characteristic failure". **So the confirmation names the
wall consequence, not merely which of archive and restore it is doing** —
`GET /api/manifest?theme_id=` already evaluates a theme's exclusions without
writing, so the route can state the consequence rather than predict it. The IA
carries this rule for flow 6's activation and now carries it here too.

**Deleting a theme that is hanging refuses — and this rule is built, not designed.** The
operator settled the question on 2026-08-11, and the answer turned out to be what
`DisplayService.delete_theme` had enforced all along, reached by
`art_theme(action='delete')`. It was generalised from "the active theme" to "hanging on
any wall" on 2026-08-12, when a theme stopped being active and started hanging somewhere. **This paragraph therefore describes shipped
behaviour**, and the HTTP route now shares it: `DELETE /api/themes/{id}` calls that
method and writes no guard of its own, which is what keeps one refusal sentence
reaching a curator and an agent alike.

**Deleting the default theme refuses too** *(built 2026-10-01)*, in the same method
and so on both surfaces: the refusal names the theme as the default and says to
make another theme the default first. Renaming it keeps the mark, because the mark
is written only by `make_default`, never by saving a theme.

**The edit body's description is read by presence, and that is a decision.**
`update_theme` distinguishes "leave this alone" from "clear this" with a sentinel, so
a request model whose other fields defaulted to `None`, read as values, would clear a
theme's description every time somebody fixed a typo in its name — silently, and on the
surface least likely to be looking at it. *(Until 2026-10-13 the rotation pace was
the theme's too, and the worse loss; it is the wall's now, #353.)* So the route passes
the description only when the body carries the key (`model_fields_set`), and a body
with a name alone leaves it as it was. Until 2026-10-29 the body carried a name and
nothing else, which avoided the loss by being unable to set a description at all. The
screen that edits pace got its own model on the wall, `SetPlayback`, whose
fields are all required, so it cannot say "the default" or "no limit" by leaving
one out.

**`position` is an index on both `add` and `POST .../position`, never a sort key —
settled 2026-08-12, and it was a defect until then.** The work lands *at* that place
and the works renumber densely around it. What it replaced wrote the number into the
column and stopped, which sounds equivalent and is not: `list_memberships` breaks a
tie on `added_at`, so a work sent from 0 to 1 landed level with the work already
there and sorted ahead of it again, being the older row. Moving a work **up** worked;
moving it **down** did nothing at all, and the Theme screen's ↓ button had never once
reordered anything. An index past the end lands at the end rather than refusing —
there is no wrong answer to "put this last" worth an error.

**Omitting it means the end on an add and unplaced on a reorder, and the asymmetry
is the point.** A curator returning a work to unplaced is saying they have no opinion
about where it goes, which is a thing worth being able to say; a curator adding a
work has no opinion to express yet, and the end is where a work nobody has placed
belongs. This is what makes the list a surface renders and the list the service
renumbers **one list**: nothing a curator or a tool can reach sends a position, so
when an add left the work unplaced, every theme the product could actually build had
a placed prefix the renumber walked and an unplaced tail the surface still indexed
against. Two lists indexed against each other is a reorder that does nothing, or one
that moves the work the way it was not asked to go.

> **The operator ruled this on 2026-08-12**, closing #132, after Critic review found
> the reorder shipped in this chunk still broken for every theme built through the
> screen that shipped with it. The alternatives were renumbering the full list on a
> move while leaving `add` alone — which reaches the same end state by drift, since
> the first move places everything — and having the Theme screen send an index,
> which fixes one screen and leaves the same defect reachable from a conversation.
>
> It changes what `test_q1_which_works_belong_to_a_theme…` sets up. The claim that
> test makes — `theme_works` returns the curated order — is unchanged and still
> asserted; the two adds that expressed an order by writing sort keys express the
> same order by index instead. A test is a contract here, and a ruling is how a
> contract changes.

> **The question was put to the operator as though nothing were built, and that
> framing was wrong** — found by Critic review, R-8, on the commit that recorded the
> decision. The ruling and the shipped behaviour agree on the case that was asked
> about, so nothing was decided against the code; but the case below was hidden by
> the same mistake and never reached them. Recorded rather than quietly corrected,
> because the correction is the interesting part: a decision framed against an
> artifact when the code was the authority.
>
> **The hidden case was then put to them separately and ratified** — see the
> last-theme paragraph below. It is a ruling now, not a builder's reading of a
> docstring, which matters because the two are worth different amounts to whoever
> next proposes changing it.

**The refusal is now absolute, and the exception that used to soften it is retired —
replaced rather than dropped.** `delete_theme` refuses a theme **hanging on any
wall**, and names the walls. Built 2026-08-12.

> **What this replaced, and why the replacement was owed.** Until then the refusal was
> narrower: it refused the active theme *only while another theme existed*, so the
> last theme was deletable even while hanging. That was **ratified by the operator on
> 2026-08-11** for a specific and good reason — refusing unconditionally would have
> made the last theme undeletable forever, because there was no way to take a theme
> down, so a curator could never empty the catalogue.
>
> Generalising the refusal to "hanging on any wall" reinstates exactly that deadlock,
> and with walls it gets worse rather than better: "the last theme" hanging in three
> rooms would be freely deletable and would blank three rooms at once. **So the
> operation the 2026-08-11 ruling was compensating for now exists** — see
> `art_theme(action='unhang')` below (`art_display(action='unhang')` since wave 2b's
> one MCP break) — and the exception is retired because the thing
> it worked around is gone. The ruling is honoured, not overturned: a curator can
> still empty the catalogue, by taking the theme down first.
>
> The gap was found mid-build, from this plan's own acceptance test saying the refusal
> "permits the last *unhung* theme" — a word that presupposed an operation nothing had
> built.

Deleting a theme deliberately does not rewrite the manifest: a wall keeps showing what
it was showing, the same posture as curation being stopped entirely. Publishing an
empty manifest would blank a wall as a side effect of tidying the catalogue.

**The message is normative and is already written.** "Theme *X* is hanging on *'Living
room', 'Study'*. Hang another theme there first, or take this one down, so that what
those walls show next is a choice rather than whatever was on them before."

It names the walls, because with more than one wall "the wall" identifies nothing, and
it offers **both** ways out. Hanging another theme there is a remedy in its own right
rather than a longer road to the same place: `wall_id` alone is the assignment's
primary key, so hanging something else *is* the unhanging. The remedy a refusal names
has to be an operation that exists and that the curator can reach — that is the whole
obligation § Errors teach places on it.

> **The message changed when the refusal did, 2026-08-12, and the old one is recorded
> because it was right for a shape that no longer exists.** It read: "Theme *X* is the
> one the wall is showing. Activate another theme first, so that what replaces it on
> the wall is a choice rather than whichever is oldest." Every clause of that has
> stopped being true. There is more than one wall now, so "the wall" does not
> identify anything. Activating another theme no longer resolves the refusal, because
> the theme has to leave *every* wall. And "whichever is oldest" described
> `reconcile()`'s promote-the-oldest behaviour, which was **removed in the same
> change** — along with `add_theme`'s activate-if-none-else-is, the same rule reached
> by a second route, which the plan had not noticed and which was equally
> indefensible once a wall had to be named.
>
> An earlier draft had also invented "or deactivate this one", refused at the time
> because no such action existed. **It does now** — `unhang` — which is worth noticing:
> the draft was not wrong about what a curator would want, only about what was built,
> and the honest fix was to build it rather than to keep steering people away from it.

> **"Promote another theme, then delete" was the third option, and the reason it was
> declined is now gone too.** `reconcile()` promoted the oldest remaining theme when
> none was active, so a curator deleting what was on the wall would get *some* other
> theme on it without having chosen one. That was the strongest argument for refusing.
> With promotion removed, deleting a hung theme would simply leave the wall hanging
> nothing — a named, designed empty state rather than an unbidden substitution. The
> refusal survives on the remaining reason, which is enough on its own: a wall that
> goes dark should do so because a curator took the picture down, not as a side effect
> of tidying the catalogue.

> **Both rules generalise once themes are assigned per wall, and neither survives
> translation unexamined.** "Refuses the active theme while another exists" becomes
> **refuses a theme hung on any wall** — a theme on two walls is two rooms that go
> dark, so the count that matters is assignments and not themes. And the
> reconcile-promotion this refusal was built to prevent is being **dropped**
> rather than made per-wall (`data-model.md` § ThemeAssignment), which removes the
> guard's original motivation while leaving the guard correct for a better reason:
> a curator deleting what is hanging should choose the replacement, and with the
> promotion gone the alternative is not a surprise theme but a blank wall. The
> archive confirmation's wall consequence generalises the same way — it names
> *which* walls lose the picture. Neither is built; both belong to the chunk that
> builds the assignment.

**Taste gets an MCP tool; conversation does not — settled by the operator
2026-08-11, and the three cases came apart under the ruling.** `product-brief.md`
item 8 states as a must-have that **every content-management operation is available
as an MCP tool, at parity with the web UI**, and `technical_decisions` records that
parity as the reason the thin-binding norm binds at all. The question these routes
raised was whether an `Affinity` is a content-management operation — it is a record
of taste, not of holdings.

**The ruling is that it is: `art_taste` is designed in § `art_taste` above.** It
was taken **against the recommendation recorded here**, which argued for deferring
until discovery began weighting `Affinity`, on the grounds that tool names are
**Frozen** — never renamed or removed — so adding is cheap and retiring is not,
which argues for deciding late. That reasoning is left standing rather than deleted,
because it is what the decision cost: a name was frozen over an entity that did not
yet exist, and had `Affinity` been reshaped before it was built, `art_taste` was the
part that could not be reshaped with it. **The window closed on 2026-08-12**, one
day later, when the entity and all three actions shipped together and nothing had
been reshaped — so the risk was real and it did not land, which is worth recording
as precisely that rather than as either vindication or a near miss. Set against
that, the deferral had its own cost — item
8's parity claim would have read as met while the surface knowingly withheld an
operation the web UI has, and a "revisit trigger" is a promise nothing enforces.

**Conversation never got a tool, and is retired.** The reasons were that the
in-UI agent would be reading its own thread back through a tool, and that the
operation a model wants is the taste, not the transcript. Stored conversations
and their routes, `DELETE /api/conversations/{id}` among them (ruled by the
operator 2026-08-12, issue #118), were retired on 2026-10-09; Ask is not offered
as a tool either.

**Spend history needs no new tool, and its row no longer borrows taste's reasoning.**
Item 8 reaches content management, and a read of what was spent is not that under
any reading. It is also already answered: `art_discovery(action='spend')` reports a
run's cost or a whole calendar month's, across runs, by arity — the same
two-questions-by-arity shape § `estimate` describes. Whether the Health screen's
history wants more than a month at a time is the builder's question against a
service method that exists, not a sixth-tool question. *(That row read "same
deferral as taste" until 2026-08-11, which was two claims stapled together: one
died with this ruling and the other was never true, since the month report shipped
with `art_discovery`.)*

**Reactions write through `/api/affinities`, not through an Ask route.** Each
card Ask offers for an artist or topic carries "more like this" / "not this"
("tell me more" too until 2026-10-09; it is on the Artist page and Taste's rows
since), and each writes an `Affinity` with `derivation='stated'`. That is
the same operation the Taste screen performs when a curator corrects one, so it
is one service method with one route and several callers — `architecture.md`
§ Direction reduced to its simplest case.

**What each of these owes the chunk that builds it.** Field-level request and
response shapes are deliberately not here. `architecture.md` § Direction binds
that work — each route unpacks arguments, composes service calls without
branching on their results, and formats the result (as amended 2026-10-05) — and a response shape written before the service method exists is a
shape written against a guess. What this section fixes is the *set*: which
operations exist, what they stand on, and the rules above that a shape must not
violate. Everything else in this artifact still binds them, in particular the
`limit`-and-report-the-total rule under § Conditional Patterns and the single
`400` error shape.

**The last three rows came from the screens, not from the debt list, and that is a
correction worth recording.** The set above was first taken from
`information-architecture.md` § Status's five-item enumeration — and an enumeration
is not an inventory. Reading the screens' own Actions columns instead turned up
three designed controls with no route: the Work screen's **re-mat**, the Walls
screen's **next**, and the Health screen's **spend history**. Two of the three were
missed in the same way, by trusting a list that was written to record a debt rather
than to bound a surface.

> **`POST /api/works/{id}/mat` is listed here but is NOT this set's to decide.**
> Issue **#91** (`curation-ui: mat colour has no control on any human surface`,
> stage `design`) owns it, and its statement of the defect is *"an agent can change
> a mat colour and a curator cannot"*. An earlier draft of the paragraph below
> justified the route's absence with "re-deriving a mat is an operation
> `art_catalogue` already has" — **which is the exact reasoning #91 was filed
> against**, restated as though it were a settled decision. The row is here so the
> Work screen's builder finds it rather than inventing a route outside this set;
> its shape is #91's.

> **Retired in wave 4g, 2026-10-10.** `POST /api/directives` and `DirectiveOut`
> are gone with the directive. Skip is `POST /api/walls/{wall_id}/next`, which
> republishes the wall's feed and answers the work it now starts with (the row
> above). What follows is the 2026-08-12 reasoning, kept as history.
>
> **`next` was the one screen action with an MCP action and no HTTP route, and
> the shape it was waiting on arrived. Settled and built 2026-08-12.**
>
> It was left open on purpose: `art_display(action='next')` incremented the
> directive sequence while the built HTTP surface only ever *reported*
> `directive_sequence` in the manifest payload, so the Walls screen had a control
> the browser could not perform — and the multi-display blockers in § More than
> one wall landed on exactly this route. A directive is per-wall the moment there
> is more than one, so writing the installation-wide shape then would have been
> writing the shape that had to change. Walls became first-class; the shape
> followed.
>
> **`POST /api/directives`, body `{wall_id}`, returning `DirectiveOut {wall_id,
> sequence, pinned_work_id}`.** One service call, no new domain logic — the
> advance rule already lived in `DisplayService`.
>
> **It returns the directive rather than the wall**, which is the one part worth
> stating here rather than leaving in a docstring. A directive is what the caller
> changed and `sequence` is the thing that moved; returning the wall would answer
> a question nobody asked and would make the caller diff two wall payloads to
> discover whether the advance took. The read-back convention is honoured — the
> response is the written row, re-read — and the *row* is the directive.

**Still deliberately absent, so these omissions are not read as oversights:**
nothing here writes an artwork's own metadata, a source or an original. Title,
artist and date come from the source and are the physical label's evidence
(`information-architecture.md` § Boundaries). *(This paragraph carried the theme rename
and delete until 2026-08-11, correctly, and stopped being true when the IA was
approved. Its earlier correction of 2026-08-05 stands and is why the acquisition
routes are not listed as absent-because-unbuilt: acquisition **is** built —
`art_catalogue` gained the fetch, retry and mat actions on 2026-08-03 — and the
routes are absent because no browser screen has needed them.)*

**Annotations are mandatory on every tool**, because their defaults are worst-case:
omit them and MCP assumes `destructiveHint: true` and `openWorldHint: true`, which
costs the operator a confirmation prompt on every call. Each tool declares `title`
plus honest `readOnlyHint` / `destructiveHint`.

## The Server↔Player surface — BUILT 2026-09-30, since reshaped (clients 2026-10-02; major 2 alone 2026-10-10)

> **Built (wave 2b Chunk 03): the server's three routes, and wall tokens.**
> `arrt/src/arrt/http/player.py` mounts them at the root beside `/api`,
> spelled exactly as `contract/routes.json` spells them, and a test holds the
> router to that file. The manifest route serves the published file's bytes with
> their SHA-256 as the `ETag`, and answers `404` for a wall with nothing
> published. The media route hashes the bytes it is about to send and refuses
> (`404`) if they no longer match. The heartbeat POST accepts exactly what the
> health panel can read and answers `400` otherwise, in the error shape `/api`
> already uses. Tokens were issued per wall from `POST /api/walls/{wall_id}/token`
> and `art_display(action='issue_token')` until 2026-10-02, when clients replaced
> them (below). The Player's side is `arrt-player:src/arrt_player/pull.py` (Chunk 04):
> `MANIFEST_SOURCE=http` pulls into `CACHE_DIR` and renders only from there. What follows is the design as recorded before the build, and where it
> disagrees with the code or with `player-contract.md`, those win.

### Clients — BUILT 2026-10-02 (`build-plan-clients.md` Chunk 01)

`clients.md` is the requirement: a **client** is an installed Player with one
token, driving any number of walls, each on one of its outputs by name. The
Player routes take the client's token (`player-contract.md` § Transport is the
specification); the curator's routes below bind `programming/clients.py` and
`programming/access.py`. **The MCP twins arrived with Settings › Clients
(Chunk 02, 2026-10-02)** as `art_display` actions, thin bindings over the same
two services: until then these routes were HTTP-only, a recorded gap in parity.
`art_display` became `destructiveHint: true` with them, because
`remove_client` and `issue_client_token` cannot be undone (the reason
`art_taste` gives for its own flag).

| Route | Tool | What it is for |
|---|---|---|
| `GET /client` *(Player)* | — | The presenting client, the walls it shows now with each one's output and display, and its label outputs that caption a wall, `ETag`/`304`. `401` without a valid client token |
| `POST /client/heartbeat` *(Player)* | — | The client's outputs (name, kind, connected, screen, identity) and label outputs, kept as `client-heartbeat-{client_id}.json` under `ART_ROOT` beside the wall heartbeats, and the displays and label outputs it reports recorded or refreshed (`data-model.md` § Display). `204`; `400` naming the problem *(Wave 2b, 2026-11-20, Chunks 40 and 60:)* a report naming more than 32 outputs, or 32 label outputs, is refused whole, `400`, naming the count (`MAX_OUTPUTS`, `arrt/src/arrt/programming/client_heartbeat.py`, quoting the contract's `MAX_OUTPUTS_PER_REPORT` since 1.3.0). |
| `GET /labels/{label_id}` *(Player)* | — | The label document for a label output this client holds (`contract/schemas/label.v1.schema.json`), `ETag`/`304`. `401` without a valid client token; `403` for another client's label output or an unknown id; `404` for its own label output that captions no wall |
| `GET /api/clients` | `art_players(action='clients')` | Every client, with `token_issued_at` (never the token), its walls and outputs, and its last heartbeat's outputs, age and `description` (the reading as one sentence, the same on both surfaces; added Chunk 02). From 2026-10-08, additively: `displays` (each display whose client it is, with `fault`), `label_outputs`, `faults` (each display it and another client both report now, naming both, with a `description`), and `identity` and `label_outputs` in the heartbeat *(Wave 2b, 2026-11-20, Chunk 30, additive:)* each client also answers `state`, `{state, since, outputs}`: the Player's state (`no_token`, `awaiting_report`, `reporting`, `not_heard_from`, `report_unreadable`, the contract's `player_states`), the instant of its last report for `reporting` and `not_heard_from` (and since audit wave 3, for `report_unreadable` because this server refused its reports, the first refusal since one was accepted, kept in memory only, so a restart forgets it), and each output's `{kind, name, state, connected}`; and `settings_url`, the address of its own settings page when its heartbeat sent one that passes the contract's pattern, else null (`ClientOut`, `PlayerStateOut`, `OutputStateOut`). *(Backlog wave 2, 2026-12-22:)* the heartbeat's `reported_at` and age, and the state's `since`, count from when the server received the report, not from the Player's clock (`player-contract.md` § The heartbeat). Each of the heartbeat's `label_outputs` carries `problem`, and each label output's state too, only while it is `reporting`: why the Player says the panel cannot be used, its own words as text, or null (a screen's is always null; `player-contract.md` § Transport). |
| `POST /api/clients` `{name}` | `art_players(action='add_client', name)` | Record a client. No token, no walls |
| `POST /api/clients/{client_id}` `{name}` | `art_players(action='rename_client', client_id, name)` | Rename. Token and walls unchanged |
| `DELETE /api/clients/{client_id}` | `art_players(action='remove_client', client_id)` | Forget a client: its token stops working, its displays and label outputs go, the walls on its displays become unassigned and keep their themes, its heartbeat file goes. Answers the remaining list; the tool answers the walls released (`released_walls`), named in its notice |
| `POST /api/clients/{client_id}/token` | `art_players(action='issue_client_token', client_id)` | Issue or rotate; answers `{client_id, token, token_issued_at}` once. The tool adds a notice naming `CLIENT_TOKEN` and `SERVER_URL` |
| `POST /api/walls/{wall_id}/client` `{client_id, output}` | `art_players(action='assign_wall', wall_id, client_id, output)` | Show the wall on the display on that client's output, recording one keyed by place where the client has reported none. Answers `{wall, notice}`: `notice` says when the output is not among the client's last reported outputs, or it has not reported; the assignment is made either way. Refused when that display already shows another wall |
| `POST /api/walls/{wall_id}/display` `{display_id}` *(2026-10-08)* | `art_players(action='assign_display', wall_id, display_id)` | Show the wall on a display by its id, wherever it now is. Answers `{wall, notice}`; `notice` says when no client reports the display or two do. Refused when it already shows another wall |
| `POST /api/walls/{wall_id}/labels` `{client_id, output}` *(2026-10-08)* | `art_players(action='add_label', wall_id, client_id, output)` | Caption the wall with a client's label output, by name. Answers `{wall, label_id, notice}`; `notice` says when the client has not reported a label output by that name. Refused when it captions another wall |
| `DELETE /api/walls/{wall_id}/labels/{label_id}` *(2026-10-08)* | `art_players(action='remove_label', wall_id, label_id)` | Stop it captioning the wall; it stays recorded. Idempotent; refused for one captioning another wall |
| `DELETE /api/walls/{wall_id}/client` | `art_players(action='unassign_wall', wall_id)` | Take the wall off its display. Idempotent |
| `PUT /api/walls/{wall_id}/mat` `{mode}` *(2026-10-09, wave 4e)* | `art_display(action='set_mat_mode', wall_id, mode)` | How the wall's Player draws the mat: `none`, `proportional` or `full`, or `null` (the tool's `players_own`) to leave it to the Player. Republishes the wall's major 2 feed with `settings.mat.mode` and moves no slot. Answers the wall. An unknown mode is refused, `400`, naming the allowed ones |
| `PUT /api/walls/{wall_id}/playback` `{rotation_interval_seconds, shuffle, tallest, widest}` *(2026-10-13, #353 and #370)* | `art_display(action='set_playback', wall_id, rotation_interval_seconds?, default_interval?, shuffle?, tallest?, widest?)` | How the wall plays its theme: how long each work stays up, whether shuffled, and which shapes it shows. Null on the interval or shuffle is the deployment default. `tallest` and `widest` bound the work's width ÷ height, spelled `W:H`, a decimal, or `any`; null on either is no limit (§ The wall's shapes, `data-model.md`). Both surfaces leave an omitted setting as it is, never reading it as the default, so a page that sets the shapes cannot put back a pace set elsewhere since it was drawn; the tool says the default and "no limit" in words (`shuffle='default'`, `default_interval=true`, `widest='any'`), because it drops a null argument. Republishes the wall's feed at once, keeping the slot on the wall now; on a wall with nothing hung the shapes wait for the next hanging. Answers the wall, which carries the settings as stored, each bound spoken (`tallest`, `widest`) and the range as a phrase (`shapes`, null for every shape). Refused, `400`: an interval of zero or less, a bound that is not a shape, and a tallest wider than the widest. `art_theme(action='update')` no longer takes the interval or shuffle. *(Until #370 the route was `/rotation` and the action `set_rotation`, with the interval and shuffle only, and the body required both fields; none of it was ever released.)* |
| `PUT /api/walls/{wall_id}/dark-hours` `{dark_from, dark_until}` *(2026-12-22, #425)* | `art_display(action='set_dark_hours', wall_id, dark_from?, dark_until?, clear?)` | The hours the wall is dark each night, each `HH:MM` in the household's time zone (`TIME_ZONE`); both null on the route, or `clear=true` on the tool, which drops a null argument, light it all day. A start after its end crosses midnight. Republishes the wall's feed at once, leaving each night's span with no slot (`data-model.md` § Wall settings). Answers the wall, which carries `dark_hours` (`{dark_from, dark_until, time_zone, not_applied}`, null while lit all day; `not_applied` is the server's sentence when the hours are kept but not applied, because the zone was removed) and, on every walls answer, `dark_by_schedule_until`, the instant the wall is lit again while its published feed has it dark by schedule now, else null. Refused, `400`: one time without the other, a time not `HH:MM`, equal times, and any hours while no time zone is set, naming `TIME_ZONE`; the tool refuses times given with `clear` too. |
| `GET /api/scenes/live` *(2026-10-26, wave 4f)* | `art_display(action='scenes')` | The scene live on the walls and the one being assembled, `{live, draft}`, either null. A scene is `{scene_id, status, lifetime, starts_at, until, ended_at, walls}`; each wall `{wall_id, wall_name, work_id, title, reached, cannot_show, screen}`, `reached` being the wall's last heartbeat naming this scene, `cannot_show` why the wall cannot show its work now (archived or kept off every wall since it was picked; it returns when the work is restored or allowed again) or null, and `screen` its display state now. Both surfaces carry the same names but one: the tool's wall says `artwork_id` where the route says `work_id`, since wave 2b (`WALL_RENAMES` in `test_surface_parity.py`). A preview past its `until` reads as `ended` |
| `POST /api/scenes` *(wave 4f)* | `art_display(action='draft_scene')` | Start assembling a scene, or answer with the one being assembled (one draft at a time, the newest if the store holds more) |
| `PUT /api/scenes/{scene_id}/pins/{wall_id}` `{work_id}` *(wave 4f)* | `art_display(action='pin_scene', scene_id, wall_id, artwork_id)` | Put the work on the wall in the draft, replacing that wall's pick, and stage it in the wall's feed. Refused (400) in `show_now`'s words for a work that cannot reach a wall or one kept off every wall, and by name for a wall with no feed; the draft is unchanged |
| `DELETE /api/scenes/{scene_id}/pins/{wall_id}` *(wave 4f)* | `art_display(action='unpin_scene', scene_id, wall_id)` | Take the wall out of the draft and stop staging its work |
| `POST /api/scenes/{scene_id}/apply` `{lifetime, minutes?}` *(wave 4f)* | `art_display(action='apply_scene', scene_id, lifetime, minutes?)` | Show the draft on every wall it pins now: `preview` for `minutes` (20 when omitted, at most 1,440, a day), or `hold` (no minutes) until released. Ends any other live scene. Each pin is checked again, and a refusal names its wall and applies nothing. Answers the scene |
| `POST /api/scenes/{scene_id}/release` *(wave 4f)* | `art_display(action='release_scene', scene_id)` | End a live scene now; each wall's feed drops it and the schedule stands as it was, so the wall resumes where the schedule is. Refused for a scene not live |
| `DELETE /api/scenes/{scene_id}` *(wave 4f)* | `art_display(action='discard_scene', scene_id)` | Forget a draft and stop staging its works. The route answers `{live, draft}`; the tool answers `{discarded}` |

`WallOut` and the MCP wall shape lose `token_issued_at` and gain `client_id` and
`output` (both null while no client shows the wall). From 2026-10-08 both are read
from the wall's display (its client, and its output while it has one), and the
shapes gain, additively, `display_id`, `display` (`{display_id, identity, kind,
client_id, output, first_seen, wall_id, fault}`, `fault` naming every client that
reports the display while two do) and `labels` (`[{label_id, client_id,
client_name, output}]`).

From 2026-10-09 (wave 4e) both wall shapes also carry `mat_mode` (null when
left to the Player) and the wall's size judgement (`programming/adequacy.py`):
`too_small` (the works on the wall's feed too small for the largest screen
its Player reported in the last week), `sizes_judged_against` (that screen,
`{width_px, height_px}`, or null) and `sizes_unjudged` (`no_display`,
`no_screen_reported`, `no_feed`, or null when a judgement was made). An empty
`too_small` means "every work is big enough" only beside a non-null
`sizes_judged_against`. `GET /api/themes/{theme_id}` and `art_theme(action='get')`
carry `too_small_for` (work id to the names of walls hanging the theme that it
is too small for) and `sizes_unjudged` (wall name to why it judged nothing).

**Each wall's display state — built 2026-10-08** (`build-plan-display-state.md`
Chunk 04; `labels-and-surfaces.md` § Display state). `WallOut` and the MCP wall
shape (`art_display(action='walls')`, and every answer carrying a wall) gain
`display_state`, additive:
`{state, work_id, since, reported_at, age_seconds, last}`. `state` is the
controller's (`showing_art`, `in_use`, `dark`, `no_screen`, `unreachable`) read
from the wall's heartbeat, or the server's own: **`unassigned`** when no client
output shows the wall, whatever its heartbeat file says, and **`silent`** when
there is no readable heartbeat or it is older than `STALE_AFTER_SECONDS` (three
heartbeat intervals, `programming/manifest/heartbeat.py`; held with the
browser's to the contract's `timing.json` by
`arrt/tests/contract/test_staleness_threshold.py`, as the Player's is in its own suite). `work_id`
only with `showing_art`, null there for a picture the wall did not put there.
`since` is the controller's, null from a Player before minor 3 and for
`unassigned`; for `silent` it is the last report's instant. `last` is set only
for `silent`: `{state, work_id, since}` from the last readable report, null when
there never was one. A heartbeat before minor 3 reads as `showing_art` with its
`current_work_id`, and as `unreachable` when it names no work. Derived in one
function (`programming/display_state.py`) for both surfaces.

**Whether a wall's Player reads this server's feed — built 2026-10-10**
(wave 4g, `build-plan-wave-4g-cutover.md` Chunk 02). `WallOut` and the MCP wall
shape gain `reads_feed` and `feed_notice`, additive. `reads_feed` is whether the
wall's last readable heartbeat lists major 2 in `capabilities.manifest_majors`;
a heartbeat with no capabilities counts as `[1]` (`player-contract.md` § The
cutover), so it reads `false`. It is null when there is no readable heartbeat,
because the display state already says the wall is silent. `feed_notice` is one
sentence (`programming/display.py` `feed_notice`, shared by both surfaces) when
`reads_feed` is `false`, and null otherwise.
On `POST /walls/{wall_id}/heartbeat`, a `display_state` that is malformed (not exactly `state`, `work_id` and `since`, a work beside a known state other than `showing_art`, a `since` without an offset) is refused with a 400 and nothing written. **A state name the server does not know is accepted** and read as `unreachable` with no work, because minors only add and Players upgrade first (`player-contract.md`); refusing it would make an upgraded Player's wall silent. A heartbeat file that fails the same test reads as unreadable on every screen alike (`heartbeat.read` applies it).

**Retired 2026-10-02:** `POST /api/walls/{wall_id}/token` and
`art_display(action='issue_token')`, with the Walls screen's Player token panel.
A wall token admits nothing. This is breaking for a Player configured with
`WALL_TOKEN`, by the plan's ruling that no transition is kept.

**Before 2026-09-30 nothing in this section existed in code.** It records the target that
`re-architecture.md` § Seam 2 sets. **The contract artifact now exists:
`player-contract.md`, with its schemas and fixtures under `contract/`.** Where
this section and that file disagree, that file wins.

**Why it replaces the file channel.** Once the server moves to the NAS, the
shared `ART_ROOT` would have to become a network mount on every Pi. Network
mounts hang the processes that read them when the NAS reboots, which is the exact
failure the availability norm exists to prevent. A pull into a Player-local cache
keeps the norm true across the hop: the cache is the only path the Player ever
renders from, so it is exercised on every rotation rather than being a fallback
that is tested only on the night it matters. The norm amendment itself is
recorded in `architecture.md` § Direction.

| Route | Direction | Shape | Obligation |
|---|---|---|---|
| `GET /walls/{wall_id}/manifest` | Player → server, polled at about 1 s | *(Retired in wave 4g, 2026-10-10: answers 404, as does `/manifest/v1`; the feed is the next row.)* Today's manifest document with `ETag`, answered `304` when unchanged. Carries the playlist entries, rotation settings, the directive block (`sequence`, `pinned_work_id`), the label text and, per entry, a **content-addressed media URL and hash**. From major 2 it also carries the current mat colour, and the playlist, rotation and directive become the **schedule**, any active **scene**, a **staging** list and the **wall settings** (`re-architecture.md` § What is showing, and how it is shown). | **Bounded.** The same major/minor rule as the file channel, described below. |
| `GET /walls/{wall_id}/manifest/v{major}` | Player → server, polled like the above | The manifest at one major, so a Player asks for the highest it reads and steps down on `404` (`feeds-and-players.md` ruling 4). Only major 1 is built until wave 4e; `player-contract.md` § The cutover holds the rules. *(Since wave 4g, 2026-10-10, only `v2` is served; any other major is 404.)* | **Bounded**, like the manifest. |
| `GET /media/{hash}` | Player → server | From wave 4, the **presentation master**: device-independent, unmatted, long edge capped (starting proposal about 8K, to be measured). In waves 2 and 3, before any master exists, today's composed `tv_display` rendition *(served to major 1 until wave 4g, 2026-10-10; only masters now)*. Immutable. `Cache-Control: immutable` and a long max-age, because the name *is* the content. | **Frozen per hash.** A hash never serves different bytes. |
| `POST /walls/{wall_id}/heartbeat` | Player → server | Today's heartbeat document (`reported_at` and the rest; see `observability-strategy.md`). From wave 4 it also carries the Player's **capabilities** (geometry, backend, label hardware) **as observations**. | **Bounded**, like the manifest. Programming reads the capabilities and judges per-wall adequacy from them; the Library never sees them. |

**Every route carries the wall's token** (decided 2026-09-30,
`re-architecture.md` § Seam 2) as a bearer credential. A missing or wrong token
is `401`, and a token for another wall is `403`. *(Amended 2026-10-02: the
client's token, admitted for the walls assigned to that client; `403` for a wall
that is not its client's. § Clients above.)* The Player treats either as a
configuration error, stated once in the journal, and keeps its cache, like a
`404` on its wall.

**Versioning carries over rather than being re-decided.** `SCHEMA_MAJOR` and
`SCHEMA_MINOR` keep their meanings: additive changes are free, and a breaking
change bumps the major, which the Player refuses while keeping the manifest it
has.
- **The HTTP channel is a minor bump (wave 2).** It is built *alongside* the
  file channel, and the document itself does not change shape. Only its
  transport and its media references are new.
- **Major 2 (wave 4) carries every breaking change at once.** `render_path` to a
  composed 4K canvas is replaced by a presentation-master reference plus the mat
  colour, and the playlist and directive become the schedule and scenes. A
  major-1 Player cannot draw a wall from either. The refusal rule is
  what makes the cutover safe: an un-upgraded Player keeps showing yesterday's
  wall instead of misreading today's. *(Wave 4g, 2026-10-10: the cutover is
  done. Major 2 is the only major served, and a wall whose Player does not list
  2 in its heartbeat carries `feed_notice`, above.)*

**The error model follows the manifest's existing posture, not the MCP
envelope.** The consumer is a daemon, not a model, so errors do not need to
teach. They need to be classifiable.
- **Transport failures, 5xx responses and timeouts** are "server unreachable":
  keep the cache and back off, the same ladder an unreachable television gets.
- **404 on a wall** is a configuration error, stated once in the journal.
- **404 on a media hash** is a work that cannot be shown: skip it and keep
  rotating, as with a missing render file today.
- **An unrecognised major** is refused, and the last good manifest is kept.

The wall going black stays worse than the wall being incomplete. That is the rule
this whole surface is judged by.

**Open, each settled before the wave named in `re-architecture.md` § Open questions:**
- **Authentication** is settled: a bearer token per wall, on every route
  (`player-contract.md` § Transport).
- **ETag polling or server-sent events** for directive latency. Polling matches
  today's roughly 1 s behaviour and is the default. *(Since wave 4g the question
  is the latency of a republished feed after *show now* or Skip; the directive is
  gone.)*
- ~~**The presentation master's encoding and cap.**~~ Settled 2026-10-08: 7,680 px
  on the long edge, JPEG at quality 95 (`re-architecture.md` § Open questions).
  Served by `GET /media/{hash}` like any rendition; no manifest names one yet (4e).
  *(Major 2 names one per work since wave 4e, and since wave 4g it is the only
  picture a Player is sent.)*

### History, selections and *Not this one again* — BUILT 2026-10-07 (`build-plan-walls-work-and-trust.md` Chunks 03, 04)

The server halves of the owner's rulings 1 and 6 of 2026-10-07 (`ia-proposal.md`
§ Rulings). Exercised against a booted server by
`arrt/tests/integration/test_history_surface.py` and
`arrt/tests/integration/test_selections_and_exclusions.py`, both surfaces.

| Route | What it is |
|---|---|
| `GET /api/history` | What happened, newest first: `events` of `{event_id, kind, occurred_at, artwork_id, run_id, wall_id, theme_id, detail}`, with `total`, `limit`, `offset`. `kind` repeats and any named matches (`EventKind`'s values; an unknown one is refused by name); `wall_id` is one wall's history, what was hung there and what was kept off from there. `limit` 1–100, default 25. Every id may no longer resolve, so `detail` carries the words: `title`, `theme_name`, `wall_name`, `selection`, `works`, `run_kind`, `intent`, `status`, `reason`, `candidate_work_id`. Recorded from 2026-10-07 on; nothing earlier. Twin: `art_catalogue(action='history', kinds=[...], wall_id=...)`. *(Wave 2b, 2026-11-20, Chunk 40:)* `artwork_id` narrows to one work's history (the Get it was accepted from, its archive and restore, what kept it off walls); with `wall_id`, what both name. The twin takes `artwork_id` since Chunk 53. |
| `POST /api/walls/{wall_id}/selection` | Hang `{artwork_ids}` (one or more, in order) on the wall until something else is hung there. Stored as a theme with `hidden: true`. Returns the manifest build, as `activate` does. Refused, with nothing hung, for an empty list or an id the Library does not hold. Twin: `art_display(action='hang_selection')`. |
| `POST /api/walls/{wall_id}/not-again` | *Not this one again*, `{artwork_id, scope}`: `theme` takes the work out of the theme hanging on that wall; `every_wall` keeps it off every wall (a `WorkExclusion`), and it stays held and in its themes. The walls carrying it lose it from their published manifests at once, and a pin naming it is withdrawn without advancing; nothing else on any wall changes. Returns `{scope, artwork_id, wall, left_theme, excluded_at}`, the wall read back. Twins: `art_display(action='not_again')` for `every_wall`, which takes no `scope` since wave 2b, and `art_theme(action='remove')` with the wall's hanging `theme_id` for `theme`. |
| `GET /api/exclusions` | Every work kept off every wall, `{artwork_id, excluded_at}`, oldest first. Twin: `art_display(action='kept_off')`. |
| `DELETE /api/exclusions/{artwork_id}` | The undo: the work may go on walls again. Every wall hanging a theme that holds it takes it back now, if it can be shown *(until 2026-10-10 it republished nothing, and the next hang carried it)*. Returns the exclusions that remain. Refused for a work not kept off. Twin: `art_display(action='allow_again')`. |
| `ThemeOut.hidden`, and `theme_fields`' `hidden` | Every theme shape carries it. `GET /api/themes`, `art_theme(action='list')` and the works grid's theme options leave hidden themes out (the grid keeps one only while it is the filter in force); a wall's `theme` may be one. A selection is deleted once no wall hangs it, and `POST /api/gets`, `art_discovery(action='get')` and `POST /api/themes/{id}/default` refuse one with a 400 naming it a selection. |
| `GET /api/works/{artwork_id}/placements` | Where a held work is, for the Work page's state strip: `{artwork_id, themes, excluded_at}`. `themes` is every theme holding the work as `ThemePlacementOut` (`theme`, `hanging_on`), **selections (`hidden`) included**, since a selection is how one work hangs by itself; the page says a selection as its wall. A selection that no wall hangs is deleted, so none is listed hanging nowhere. `excluded_at` is when it was kept off every wall, or null. One read scope. Refused for a work the catalogue does not hold. No twin: an agent reaches the same facts through `art_theme`'s `list`, `get` and `kept_off`, and this is the page's layout of them. Exercised by `arrt/tests/integration/test_work_placements.py`. **Built 2026-10-07** (Chunk 06). |
| `ExclusionOut.reason` gains `kept_off_every_wall` | A manifest build names an excluded work with this reason, ahead of any reason the Library would give. |
| `ExclusionOut.reason` gains `outside_wall_shape` *(2026-10-13, #370)* | A playable work outside the wall's shapes. It comes after `kept_off_every_wall` and is given only to a work the Library would show, so it never hides a work that needs repair. The build's summary counts each of the curator's reasons (this and `kept_off_every_wall`) apart from the works that are not currently displayable, and ends "so the wall is dark" when nothing is left. The tool's list of them is `not_on_the_wall` (it was `not_displayable`, which called the curator's choices broken). `show_now` still puts up a work outside the wall's shapes: it is the curator naming that work for that moment. `sizes_judged_against` gains `shape`, the screen's own `W:H`, which Walls shows as a hint beside the wall's shapes. |

Each act writes one `HistoryEvent` (`data-model.md`), and a refused act writes
none. *Not this one again*'s two answers are one service method,
`DisplayService.not_this_one_again`, so the HTTP route and the tool do not each
decide which act a scope means.

**The Library facade is a second, internal interface, drawn now to be
network-ready later.** `re-architecture.md` § Seam 1 has Programming calling the
Library only through a small facade, centred on
`playable(work_ids) -> {id: PlayableWork | Unplayable(reason)}`. It is
coarse-grained, id-based, returns plain data and is idempotent. Since
2026-10-07 it also takes `record(ProgrammingAct)`, Programming's acts on the walls
for the history, written after Programming's own change commits. That one call is
a write and is not idempotent: a retried call records a second line. It is **not an
exposed API** today and carries no versioning obligation, because both sides ship
in one process. It is recorded here because it is written *as if* it were
remote. If the Library and Programming ever split, this facade becomes a network
surface and inherits the bounded obligation above. Nothing about its shape should
need to change when that happens.

## Conventions

**One binding norm already governs this artifact** — `architecture.md` § Direction,
ratified by the owner 2026-07-20, with its enforcement row in
`project-preferences.md`:

> **Operation logic lives ONLY in the service layer. MCP tools and HTTP handlers
> are thin bindings and contain no business logic.**

This is what makes the chosen architecture safe. UI controls call HTTP, agents
call MCP — two entry points, one implementation. A handler that validates,
orders, or decides is a violation; a handler that unpacks arguments, calls one
service method, and formats the result is the norm.

Without it, "MCP at parity with the web UI" degrades into two implementations of
every operation that diverge invisibly — an agent and a click producing different
results, with no test that would catch it.

**The registry gives that norm a structural home.** hallucinote separates
declarative action records (schema, description, example, tips — no logic) from
handlers (the work). That split *is* this norm, expressed as a directory boundary
rather than a rule someone has to remember: an action record that contains a
decision is visibly in the wrong file. Adopting the same shape here means the norm
is enforced by where code lives, not only by review.

**Consolidation is vertical, never horizontal.** A tool may do several internal
steps to serve one operator intention. What it may not become is a generic
multiplexer — an `art_request(method=..., path=...)` passthrough is the
anti-pattern Anthropic's Directory review rejects outright, and it would put routing
logic in the binding, which the norm above forbids.

## Security

**Trust model:** the network layer carries it. The MCP server is LAN-only, reached
through the house's LAN-only reverse proxy (`security-model.md` § Trust Boundary).
No authentication, no TLS
termination, no rate limiting in the application — proportionate for a
single-principal household tool, and recorded as a decision in
`project-state.yaml` → `technical_decisions.integrations`.

**Host and Origin are checked on every surface but the Player's: DECISION
2026-11-08, the owner's ruling on #53 (fork 1, Arrt checks them; fork 2, a
binding policy, cannot work because the homelab publishes the port directly for
the Player; `build-plan-mcp-household-agents.md`).** Without the
check, a web page open in a browser on the LAN could rebind its own domain name
to the server's address and drive `/mcp` and `/api` as same-origin requests.
CORS never stops those. They could start `art_discovery` runs, which spend money,
change what hangs on a wall, or write taste. `arrt.http.hosts.HostGuard` wraps
the whole application, including the MCP mount, the pages and the static files:
- **Host.** It answers `421` to a request whose `Host` is not `localhost`, an IP
  address, or a name in `CURATION_ALLOWED_HOSTS`.
- **Origin.** It answers `403` to one whose `Origin`, when sent, is neither a
  listed name nor the request's own address (the same name and port as its
  `Host`). An IP address passes as a `Host` but not as an `Origin`, so a page
  served from another LAN device or another local port is refused.
  `Origin: null` always fails.

Each refusal names the setting.
- **IP addresses always pass**, because a rebinding page's requests carry its own
  domain name, never an address.
- **A request without `Origin` passes**, because that is how every non-browser
  client calls, **unless the browser says it came from another site**: since
  2026-11-19 a request to `/api` or `/mcp` whose `Sec-Fetch-Site` is `cross-site`
  is refused with `403`, because a no-cors `GET` from a hostile page carries no
  `Origin` and could otherwise start a look. Every current browser sends the
  header; an MCP client, `curl` and a Player send none and are unaffected. A
  request from `same-site` with no `Origin` is the residue, accepted
  (`security-model.md` § Trust Boundary).
- **Every HTML response carries `Content-Security-Policy: frame-ancestors 'none'`
  and `X-Frame-Options: DENY`** (since 2026-11-19), so the interface cannot be
  framed by another page; a reverse proxy that serves it inside one says
  otherwise at the proxy.
- **The Player's routes are exempt.** The routes `http/player.py` mounts, which
  are `contract/routes.json`'s, already require the wall's token, which a
  rebinding page cannot read. A Player configured with a name the server was not
  given would otherwise lose its feed.

Fork 2, closing the vector by binding policy instead, was not taken. The
reference deployment publishes the server's port directly so its Player can pull
when the reverse proxy is down (since 2026-11-19 to one address only, never every
interface: `deploy/README.md`), and a rebinding page can reach that port. A
deployment reached by name must list the name, or its browser and MCP clients
are refused.

**`initiated_by` is provenance, not authorisation.** Every surface has identical
authority. Agent-initiated runs queue candidates for the same reason UI-initiated
runs do — the review gate is universal, not a restriction on agents. Branching
authority on the caller would reintroduce the parity split MCP exists to prevent.

> **Landed (2026-09-30 to 2026-11-09).** The server runs on the operator's NAS with
> a LAN listener for Players, whose clients are devices and not the curator, and
> the Player surface authenticates with a client token (`security-model.md`
> § Trust Boundary and § Credentials and Secrets). Watches do not auto-accept,
> because the owner ruled every find stops in To review; the unattended trigger is
> re-derived as `security-model.md` § The unattended trigger fired, and a Watch's
> run is `initiated_by` `unattended`, with the Watch on the run's `watch_id`.

**The real exposure is prompt injection, and it is bounded — but less tightly than
this artifact previously claimed.**

Discovery reads arbitrary gallery sites, prize pages, and artist portfolios —
attacker-influencable text — and feeds it to an agent whose tools mutate the
catalogue and spend money.

> **A bound was voided on 2026-07-19 and is corrected here rather than quietly
> dropped.** This section used to open with *"Agents cannot auto-accept. Every
> addition stops at curator review."* That was true while the review gate was
> withheld from the MCP surface. It is no longer: `art_review(action='set_verdict')`
> exists, decided the same day, because the gate's real content is that a human
> *saw the artwork* — not that a surface was denied a tool. An injected
> instruction now has a verdict tool within reach.
>
> Leaving the old sentence in place would have been the worse outcome: a future
> reader would have taken a stale guarantee as current and built on it.

What actually bounds the exposure now, in descending order of strength:

1. **The spend cap fails closed.** A poisoned page cannot run up an unbounded bill.
   This bound is unchanged and is the strongest one.
2. **Tool authority stays narrow** — no filesystem access, no shell, no arbitrary
   fetch. The blast radius stays inside the catalogue.
3. **Acceptance is visible and fully reversible.** It changes the wall, which is the
   most conspicuous surface the product has; archive restores.
4. **The curator is present in the session** that issued the request, and the
   accepted set is enumerated in the transcript.

Bounds 3 and 4 are materially weaker than "cannot", and are stated as such. Bound 4
in particular is a property of how the operator works, not something the system
enforces.

**One design consequence follows, DECIDED 2026-07-20: `set_verdict` requires
explicit work ids and refuses a bare "accept everything pending."**

It does not stop a determined injection — an agent can enumerate first — but that
was never the bar. The bar is that **the accepted set appears in the transcript
where the curator sees it.** Given the review gate's durable justification is
content appropriateness rather than spend, the ids being visible at the moment of
acceptance *is* the gate doing its job; an `accept_all` that leaves no record of
what "all" was would hollow it out while looking identical in the happy path.

Accepted cost: friction on the legitimate "accept them all" path, which is the
common case after a good run. The curation UI can still offer a select-all
affordance — it simply sends the ids, which is what a UI naturally has anyway.

Worth stating plainly: the realistic worst case is a poisoned page steering
candidate selection, burning budget, or getting an unwanted image onto the wall
until someone looks. Annoying and visible, not a breach. There is no
multi-tenancy and no payment surface.

> **The "no PII" half of that sentence was retired on 2026-08-12** and is struck
> rather than quietly deleted, because the threat assessment above rests on it.
> From then until 2026-10-09 `ConversationTurn.text` was the product's only
> retained free-text record of a person; the curator's words now live only in
> the server's memory for a thread's life (`security-model.md` § The curator's
> own words). **Neither changes this section's conclusion**: the vector reasoned
> about here is content coming *inward* from a museum or search page into the
> candidate pipeline, and nothing an injected page can reach reads the curator's
> words back out. What it does
> change is that "not a breach" can no longer be argued from the product holding
> nothing personal — it is argued from what this particular vector reaches. That
> is a narrower claim, and it is the true one.
>
> **The outward direction is real and is not this paragraph's**: a Get from words
> passes the curator's sentence to `DiscoveryRunner.start(intent_text=…)`, and
> Ask passes their words to OpenRouter and its queries to SearXNG; that is what a
> search provider is asked. That is by design — a run cannot be
> explained without it — and it is why `observability-strategy.md` names the
> words the one thing here whose logging is a decision rather than a freedom.
>
> This was the third file carrying the retired wording, found after the other two
> were corrected. `observability-strategy.md` owns the logging consequence,
> `security-model.md` is the authority on the record itself, and this paragraph
> owns only what an injected page can get to.

## Conditional Patterns

**Pagination and filtering.** Listing actions take a `limit` with a sane default and
a filter appropriate to the entity. A truncated result says so explicitly and gives
the total — `"showing 20 of 84; narrow the filter"` — never a silent cut. Both of
the operator's servers enforce this and cordyceps' own comment names the reason:
items that cannot be handled are *reported as failures, not silently skipped*.

**Bounded exception — a listing whose cut can only fall on items the caller has
no reason to reach takes no `limit`.** `art_review(action='list_images')` is the
one such listing. The `limit` half of the rule exists to let a caller reach items
a cut would otherwise hide; where the cut provably hides nothing a caller could
act on, there is nothing to reach and a lower limit would only ask for fewer of
the best. The cap is therefore fixed. The truncation half still binds in full: the
card reports what it holds against what it shows, and offers no paging it cannot
honour. **Any listing whose cut is arbitrary takes the `limit`.**

**The exception is conditional, and the condition is a requirement on the card,
not an observation about it: a truncated card must never drop a selectable
instance in favour of one the curator has already turned down.** Rejected scans
stay on the card as the evidence of a judgement, so they compete for its slots —
and they arrive at the *top* of a confidence ordering, because the scan a curator
turns down is the best one on offer and rejecting it does not change its
confidence. An ordering that does not sink them therefore has a state where the
card is entirely already-rejected scans while the only selectable ones fall off
the bottom, and the notice's promise — that what is unlisted is not worth choosing
— is false in the one state where it decides anything. `list_images` is the sole
enumerator of a work's instances, so there is no second path to the ids it drops.
Filling the card from the surviving instances first and spending what remains on
rejected ones satisfies this; so does any ordering that sinks rejections. What
does not satisfy it is a cut that reads confidence alone.

**Bulk operations** return the per-item shape described under Inputs & Outputs.

**Summary then detail.** Listing actions return the fields needed to decide;
`get_*` returns the full record. This is the cheapest lever on token cost and it is
why `art_review(action='list_works')` returns one thumbnail per work rather than
the instances found for it. That one picture is not always the instance a verdict
would accept on — a work whose scans are all below the floor has no selection and
still arrives with a picture, because a work no picture exists for and a work
whose picture was withheld must not look alike. `is_on_offer` is what separates
them.

## Open Questions

Carried in `project-state.yaml` → `open_questions`; restated here so this artifact
is self-contained:

- ~~Whether the MCP surface should expose *resources* in addition to tools.~~
  **CLOSED 2026-07-20: no resources in v1**, recorded in `project-state.yaml`
  with its reopen trigger and restated under the build plan's "Explicitly
  deferred". Left listed as open here until 2026-07-20, which is a live invitation
  to re-open a settled scope decision — this artifact is what an implementer binds
  when building the tool surface. The original reasoning, which still holds and is
  why the answer is no: the
  specification's split is about *control* — who decides when something enters
  context — not about mutability, and it never says read-only operations must be
  resources. Anthropic's own guidance says a tool is right when the result depends
  on parameters the model chooses, which covers every read here. A stable browsable
  artifact (the active theme, display state) may still earn a resource later.
- **Opened 2026-09-30, and owned by `re-architecture.md` § Open questions:**
  - authentication on the Server↔Player surface;
  - ETag polling versus server-sent events;
  - the presentation master's cap and encoding (settled 2026-10-08, wave 4b);
  - how a review card shows fit once no single panel exists (settled
    2026-10-08, wave 4b: against the quality profile, two states).

  New MCP actions will be needed for Watches, programming tags and smart
  playlists. Each is an additive action on an existing tool, or a new tool
  name, and each is decided when its wave is planned, not here.

## Validation

The tool surface is **measured, not argued about**. Anthropic's published method is
to write verifiable operator prompts, run them against the surface, and compare
accuracy, tool-call count, token consumption, and error rate — and it explicitly
names workflow-versus-atomic granularity and namespacing as things to *test* rather
than deduce.

*(Amended 2026-07-27. This paragraph read "the repo currently has **no test suite at
all**"; that departure was closed the same day, two suites now run, and the sentence
had become false.)* On top of those suites sits an **MCP evaluation harness** — a
different thing from the contract tests. The contract tests assert the surface's
shape; the harness asserts that a model can actually *use* it, which is the only way
to know whether this consolidation is right *for this product* rather than in
general, and the thing that catches the description-drift problem the Versioning
section flags. Filed as issue #17.

*(Amended 2026-08-01 — built, in two halves, and the split is worth stating because
the distinction above is exactly what produced it.)* Asserting a model can use the
surface needs a model, and a model is not deterministic: it may reach the same goal
by a different route on the next run. So the harness is:

- **A scenario runner** (`arrt/tests/contract/`), deterministic and in the
  default suite, driving real product flows as a real MCP client. Each step passes
  an id the *previous* step's envelope returned, which is what fails when two tools
  disagree about the name of the thing they hand each other — a defect neither
  tool's own tests can see. It also checks two envelope invariants on every call:
  that `isError` agrees with the payload's `success`, and that the JSON text and
  `structuredContent` bodies match.
- **A model-driven evaluation** (`arrt/tests/eval/`), behind the `llm_eval`
  marker and deselected by default, running verifiable operator prompts and
  measuring accuracy, call count and error rate against the scripted route as its
  yardstick. It asserts the **end state, not the route** — a model that takes six
  calls instead of four has not failed. It runs through `3tears-models` over
  OpenRouter.

The second one is what settles the question this section poses, and the reason it
cannot gate a suite is the reason it is worth having: only a model can tell you
whether an error message actually teaches.

Both production servers already do the narrower version of this. cordyceps pins its
tool names in a test; hallucinote boots a real server and asserts `list_tools()`
output against its registry, including that prose and code cannot drift — it tests
that the tool count quoted in its README matches the registry.
