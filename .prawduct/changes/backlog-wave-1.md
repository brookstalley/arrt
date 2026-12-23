---
schema: 1
type: fix
scope: backlog-wave-1
date: 2026-12-22
title: Backlog wave 1, twenty-seven items that depended on nothing else
closes: [brookstalley/arrt#48, brookstalley/arrt#65, brookstalley/arrt#68, brookstalley/arrt#70, brookstalley/arrt#79, brookstalley/arrt#80, brookstalley/arrt#119, brookstalley/arrt#180, brookstalley/arrt#199, brookstalley/arrt#202, brookstalley/arrt#215, brookstalley/arrt#244, brookstalley/arrt#249, brookstalley/arrt#255, brookstalley/arrt#257, brookstalley/arrt#259, brookstalley/arrt#263, brookstalley/arrt#268, brookstalley/arrt#299, brookstalley/arrt#300, brookstalley/arrt#301, brookstalley/arrt#308, brookstalley/arrt#318, brookstalley/arrt#438, brookstalley/arrt#459]
---
Built by eleven delegates, one per chunk of `build-plan-backlog-wave-1.md`, and integrated by the coordinator.

- **Acquisition (#68, #268, #318, #65, #180, #202, #70).** One pixel ceiling, `TILE_MAX_PIXELS`, holds originals
  from a tiled and a direct fetch: a direct JPEG over it is reduced to it, any other image over it is refused by
  name, and the server decodes nothing over four times its square or Pillow's own limit, whichever is larger. A failure the retry schedule governs is stored
  with its kind and grouped by kind at its plugin in Activity › Queue; a fault of this server's own (its disk,
  its wiring, a defect) is never worded as the museum's connection failing. The tile cache is swept at startup and after
  each queue pass of tiles no retry will use. A catalogue restored without its image tree queues every accepted
  work whose file is missing and fetches it again. A JPEG is drafted to twice the box it is fitted to. Every
  journal line acquisition writes names its event, and a guard holds that.
- **Artist names (#244, #259, #257, #79).** An attribution qualifier in a parenthesis keys a copy apart from the
  artist. Honours at the ends of a name leave the key. A holder's credit naming several people is read into its
  makers for the comparison. The same name in another order matches in phase 2, below an exact name. Existing rows
  are re-keyed at startup; none is merged or deleted.
- **Discovery services (#48, #199, #80).** Spend accounting is a service of its own. `propose_work` and
  `offer_work` derive the dedup key from the title and artist they store. The collection supplement is a
  collaborator of its own.
- **Wikidata (#249, #215).** An answer judged during an outage is kept ten minutes whatever it found. An inception
  year outside its makers' lives, or in the future, is read as unknown and logged.
- **Sources (#255).** Every built-in plugin reads its preview through one bounded `read_preview`, which checks the
  plugin's host first and follows no redirect. The plugin interface is 1.9.
- **HTTP and MCP (#459, #299).** No route module imports another's private helper, and a guard holds it. An MCP
  parameter's description is composed from every action that declares it.
- **Tests and tooling (#263, #438, #119, #301, #110).** The whole-tree guards read untracked files a commit would
  carry. The free-space read goes through the clock's owner, which the suite pins. `mat_masters.py` is under test
  and leaves no scratch behind. The drift jobs retry a probe once for a transport fault and name it unreachable,
  and a refused Art Institute probe prints the refusing body; #110 stays open for the cause.
- **Measurement harness (#170, #300).** Discovery models, `source_found` honesty and mat models are scored by a
  harness that refuses to spend unless told how much. The discovery run is measured and in
  `openrouter-api-findings.md`: no candidate found more than the default, and every model says a source names a
  work more often than its citations do. The mat run was interrupted, so #170 stays open for it.
- **Records (#308).** History events are kept, none pruned, and `data-model.md` says so.

## Consumer note

- **Settings:** `TILE_MAX_PIXELS` now also bounds a direct fetch; its default, 8192, is unchanged.
- **Catalogue:** `acquisition_queue` gains a nullable `failure_kind` column, widened onto an existing file at
  startup. No migration, no schema generation change; an older release ignores it.
- **API and MCP:** a failure cause carries `kind`, which is null for a failure with an outcome group and for rows
  from before the column. No route is added or removed. MCP parameter descriptions changed wording; no name, type or
  bound changed.
- **Source plugins:** interface 1.9 is additive. A plugin written for 1.8 loads unchanged; `read_preview`,
  `read_image_size`, `check_fetchable` and `UrlRefused` are new exports.
- **Startup:** the first start after this release re-keys candidate rows, sweeps the tile cache, and queues a
  fetch for each accepted work whose original or master file is missing.
- **Contract:** none. Nothing under `contract/` changed, and no tag is needed.
- **Arrt Player:** none shipped here. The compositor's half of #202 is filed in its repository.
