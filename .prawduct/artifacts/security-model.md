---
artifact: security-model
version: 1
depends_on:
  - artifact: product-brief
  - artifact: data-model
  - artifact: api-contract
last_validated: null
---

# Security Model

One principal, one household, no PII, no payment surface, no multi-tenancy. Most
of a conventional security model does not apply here, and generating it anyway
would be template worship. What this document covers is the four things that are
genuinely live:

1. **Credentials**, because the repository is public and one is already committed.
2. **Prompt injection**, because discovery feeds attacker-influencable web text to
   an agent holding mutating, money-spending tools.
3. **Content appropriateness**, because the household never opted in to what
   appears on the wall.
4. **The trust boundary**, because it is carried entirely by the network layer,
   which is a real decision with real consequences if it ever changes.

> **Landed (waves 2 to 4, `re-architecture.md`).** The product is a **server**
> (Library and Programming) on the operator's NAS and a **Player** at each wall.
> The notes at each section it touched say what is built: the trust boundary's new
> inbound surface and the client token (§ Trust Boundary, § Credentials and
> Secrets), the OpenRouter key's move with the server, the unattended trigger
> (§ The unattended trigger fired) and the server's image (§ Supply Chain). The
> four live concerns listed above did not change.

## Direction

<!-- Ratified by the owner 2026-10-01, as written. Enforcement row in project-preferences.md. -->

**Text from outside Arrt (a registry, a museum, a model) reaches the page as
text and is never parsed as markup. An image or link from outside is used only
when its host is one this repository names, or is built here from a checked
identifier.**

> **Why:** anyone can edit Wikidata, a museum's catalogue text is the museum's,
> and a model repeats what it read. Every one of them arrives in the curator's
> browser by a channel no model reads (`architecture.md` channel 9), so the
> prompt-injection bounds below do not cover it. A title carrying `<img
> onerror>` is the whole of the text attack, and an `img` source or link the
> registry chose is the whole of the URL one: it tells a stranger's server
> that the curator is looking, and it can send the curator anywhere. One page
> was bounded by its own tests (§ Registry text). A norm is what binds the next
> page, and one-world search is that page.

**What holds it:**
- **Markup is never parsed in the client.** No script under
  `arrt/src/arrt/http/static/` uses a sink that parses markup or compiles a
  string (`innerHTML`, `document.write`, `srcdoc`, `eval`, a timer handed a
  string, and the rest the test lists), and no page there carries script of its
  own. Nodes are built with `el` (`core/render.js`), which sets text through
  `textContent`. A catalogue description's emphasis is the one place an element
  comes from a string, and it is not parsed either: `emphasised` in
  `core/render.js` reads the four tags (`<i>`, `</i>`, `<b>`, `</b>`) and five
  escapes that the ingest reduction (`services/fields.py`, `description_markup`)
  writes, as tokens, builds each element with `createElement`, and shows
  anything else — another tag, an attribute, another entity — as its own
  characters (#162, `tests/browser/test_the_work_page.py`).
- **A registry's strings say what they are.** Every string a registry hands the
  Library, in a type or in a question's answer, is typed as registry text, an
  item id, a museum identifier the caller asked about, a Commons file, or a work
  page. A plain string fails a test, so a new field or question has to choose. A
  Commons file is the only kind that may become a URL in the browser, and the
  server builds that URL itself, as a `commons.wikimedia.org` FilePath address from
  the file's name (`library/registry/wikidata.py`), so no host the registry
  supplied reaches the page. *(Corrected 2026-10-05 by the Norm Health sweep: this
  sentence said the client checks the host, and no client check exists; the
  server-side construction is what holds it.)* **A work page**
  (added 2026-10-03, `source-plugins.md` § The Wikidata finder) is a URL the
  server keeps as a sighting and never sends to the browser, as a link or as
  text: the sightings route and its MCP twin return its host as a name, which
  `tests/integration/test_sightings_api.py` holds.
- **Links out are built from an item id**, never from a URL the registry
  supplied. No test sees this half, which is the Critic's.
- **A candidate's picture reaches the page from Arrt's own route, re-encoded,
  never from the source** *(added 2026-10-06, with the picture store,
  `data-model.md` § Direction)*. Every picture a source serves is decoded and
  re-encoded as JPEG before it is kept (`library/services/pictures.py`), through
  Pillow's decompression-bomb guard, and what the source served is never stored as
  it came, so a file that is not an image, or one engineered to exhaust memory, is
  refused rather than kept. The browser is served the kept bytes from
  `/api/candidate-images/{id}/preview`, as `image/jpeg`. **The key is never the
  client's:** a kept picture is found from the row's own `preview_path`, which the
  server wrote, and the key is computed on the server from the row's `provider` and
  `url`. A request names an image id, never a path or a URL, so no client string
  becomes a path on disk or an address the server fetches.
- **A look's picture reaches the page the same way, by a key the server minted**
  *(added 2026-10-06, `build-plan-look-before-get.md`)*. A work the library does
  not hold is shown from what the image sources hold now, before any Get, and no
  row exists to read a path from. So the route is
  `/api/registry/works/{qid}/look/pictures/{key}`, where `key` is the picture
  store's key, computed on the server from a source's answer, and is served only
  while that work's kept look names it: another work's key, a refused find's (which
  has none), or an expired look's is a 404. The picture comes from the store,
  re-encoded as above. No route takes a URL from the client, and a source's `url`
  reaches the page as text only. A better scan of a held work is the same
  (`/api/works/{id}/better-scans/{key}/picture`, 2026-12-29), and so is taking one:
  the request names a key, and the address fetched is the one the server's own last
  search recorded, through the fetch policy every acquisition is under.

**Retroactive:** yes. Every page the client has today already conforms, which
the sink test confirms on the day it lands. The museum clients' text (titles,
descriptions, provider names) reached the page under `core/render.js`'s rule
before this norm, and this norm is that rule made binding.

## Trust Boundary

**The network layer carries the entire trust boundary.** Both surfaces — the MCP
endpoint and the UI's HTTP API — are LAN-only, reached through the house's
LAN-only reverse proxy. The application performs no authentication, no
authorisation, no TLS termination, and no rate limiting.

> **Amended by the owner, 2026-10-02 (`build-plan-nas.md`):** on the NAS the
> server is reached at a `.lan` name through the house's LAN-only reverse proxy,
> with **no overlay network** — the homelab has none — and still no login, as
> the owner's other apps there are. So "anyone on the overlay network" below
> reads "anyone on the house's LAN". The worst case of a LAN client spending
> model credit is bounded by the provider's $20/month cap
> (`nonfunctional-requirements.md`). A login, and Tailscale for reaching it from
> away, are not decided against and are not planned: no item tracks them (#187 was
> closed on 2026-12-22). Reaching the server from away through an overlay network
> needs only a name in `CURATION_ALLOWED_HOSTS` here; the overlay is set up outside
> Arrt. A server reachable from the public internet is the re-derivation § Trust
> Boundary requires, not a login added to this model.

This is a recorded decision, not an omission
(`technical_decisions.integrations`, 2026-07-19). For a single-principal household
tool it is the proportionate answer, and it is what keeps this document short.

**What it means concretely:** anyone who is on the house's LAN is the curator,
with full authority over every operation. There is no lesser role, no read-only
mode, and no audit distinction between principals because there is only one.

**The consequence that must not be forgotten:** the day this surface becomes
reachable from the public internet, *every* control in this document is void and
the model must be rebuilt from scratch — authentication, authorisation, rate
limiting, TLS, and abuse prevention all become real requirements simultaneously.
That is not a gradual degradation; it is a cliff. Any change that exposes the
curation plane publicly is a structural characteristic flip and triggers the full
re-derivation protocol, not a patch.

> **Landed (waves 2 and 3, `re-architecture.md` § Seam 2 and § Deployment
> target).** The server runs on the operator's NAS, and the boundary did not
> change with the host: the surfaces stay LAN-only. The Player's routes (a wall's
> manifest and media, read-only; heartbeats, a **write** held by something that is
> not the curator, an integrity exposure that cannot reach the catalogue) are
> guarded by the client token the owner chose on 2026-09-30 and made per client on
> 2026-10-02 (`clients.md`): checked on every Player route and on media, with its
> row in § Credentials and Secrets. The public-exposure cliff above binds as it
> stands. The Player's reverse path (the television's websocket, SPI) is unchanged
> and is the only thing that talks to a television.

**Being on the LAN means being on it, not having a browser there.** Since
2026-11-08 (the owner's ruling on #53) every surface but the
Player's refuses a request whose `Host` is not `localhost`, an IP address, or a
name in `CURATION_ALLOWED_HOSTS`, and one whose `Origin` is neither a listed name
nor the request's own address. That stops a web page in a LAN browser from driving the
server by DNS rebinding (`api-contract.md` § Security has the decision). It
is not authentication: anything on the LAN that calls the server by an allowed
name or an address is still the curator.

**Two holes in that guard were found by the audit of 2026-11-19 and are closed.**
- **A cross-site `GET` carries no `Origin`**. A page elsewhere could start a
  look (`GET /api/registry/works/{qid}/look`), which asks every image source and
  keeps what it fetches under `ART_ROOT/pictures/`, a directory with no ceiling by
  norm. It could not read the answer; it could cost museum traffic from the house
  and slow disk growth, with no spend. `/api` and `/mcp` now refuse a request
  whose `Sec-Fetch-Site` is `cross-site` (`403`). Every current browser sends
  that header; an MCP client, `curl` and a Player send none and are not refused
  for it, which is the reason the absent header passes. A request from a browser
  too old to send it is still unguarded for a `GET`, and that residue is
  accepted. `same-site`, another port on the same host, is not refused by this
  rule: where it sends an `Origin` the one above judges it, and a no-cors `GET`
  from there, which sends none, is the same residue.
- **The interface could be framed**. A hostile page could show it inside its
  own and aim a disguised click at a paid or wall-changing button, each of which
  is a same-origin request once framed. Every HTML response now carries
  `Content-Security-Policy: frame-ancestors 'none'` and `X-Frame-Options: DENY`.
  A reverse proxy that serves the interface inside another page would need to
  say otherwise at the proxy.

**What "the LAN" is, as deployed.** The house's reverse proxy is the way in,
not the boundary: the server answers any IP address as its own name, so the
boundary is **every network that can route to the port it is published on**. A
compose file that publishes the port on every interface of the NAS makes the
guest and IoT networks, and any VPN that reaches the NAS, the curator. The
compose example now publishes it to one address (the proxy's, or loopback)
(`deploy/README.md`), and the operator's real file is the place that holds. What
this repository can check is the example; it cannot check the house's file.

**`initiated_by` is provenance, not authorisation.** Every surface has identical
authority. An agent-initiated run and a UI-initiated run are subject to the same
gates, because branching authority on the caller would reintroduce exactly the
parity split MCP exists to prevent.

## Credentials and Secrets

### Inventory

| Secret | Held by | Exposure if leaked |
|---|---|---|
| OpenRouter API key | curation plane | **Real money.** Bounded by the per-key credit limit, which is the same control that bounds a runaway agent |
| Samsung TV pairing token | display plane | LAN-scoped. Lets a LAN-present attacker drive the TV |
| Museum API keys, if any | curation plane | Negligible; the ARTIC API is free and public |
| Client token, one per client *(replaced the per-wall token 2026-10-02, `clients.md`)* | the installed Player (the client) on its host, in its environment file; the server keeps only its SHA-256 (`clients.token_verifier`) | LAN-scoped. Lets someone on the LAN read the manifests and renders of the walls assigned to that client, read which walls those are and on which outputs (`GET /client`), and forge those walls' heartbeats and the client's own. It cannot change what hangs anywhere and it opens no wall assigned to another client. **It can move another client's display, with that display's walls, to itself**: a heartbeat that names a display's identity moves it to the reporting client when the client it belongs to has not reported for three minutes (`programming/clients.py` `_reconcile_display`), which is the feature that lets a Frame move between Players (`clients.md`), kept automatic by the audit plan's decision of 2026-11-19. The move is logged at WARNING naming both Players. Until the owner's Player reports again its requests for those walls are refused (`403`), and it goes on rotating its cache. The reach is art and not a credential, so it is accepted. A client heartbeat's body is capped at 256 KiB, and since audit wave 2b a report naming more than 32 outputs, or 32 label outputs, is refused whole (`MAX_OUTPUTS`, quoting the contract's `MAX_OUTPUTS_PER_REPORT`). Rotated by issuing again (`POST /api/clients/{client_id}/token`), which stops the old one at once; removing the client stops it too |
| Heresay consumer key *(2026-11-29, #451)* | the server's container, in the file `HERESAY_KEY_FILE` names, outside every repository; read once at start and only when sending is on, handed to `heresay-client`, never held by `Settings` and never logged (`arrt/tests/integration/test_startup.py`) | **Writes to the operator's Heresay as Arrt**: a holder could tell it documents and searches Arrt never read, attributed to Arrt's product, and register readers under it. It reaches no museum, no money and nothing in the Library. Rotated in Heresay, then by replacing the file and restarting |
| `TESTAMENT_KEY`, a CI secret (GitHub Actions) | the repository's `tests.yml` workflow, given to the steps that fetch the testament wheel from the house's console and send the worktree to the owner's test pool | **Runs code on the test pool**, and may have the pool rent a cloud machine to run it on (`fly = true` in `.testament.toml`), which costs its operator money within a monthly limit the operator sets. The pool's own machines are inferred to sit on the house's LAN, where the whole boundary is "anyone here is the curator" (unverified). Not given to a pull request from a fork. Every action in the workflows is pinned by commit SHA, the tag in a trailing comment (`tests/test_actions_pinned.py` fails on one that is not), so a moved tag cannot put code ahead of it in the same job; the pin proves the reference is fixed, not that it was good when fixed, and a download a `run:` step makes by hand (the dezoomify-rs fetch in `api-drift.yml`, deliberately the latest) is not a `uses:` and is not read by it |

**CI holds the pool's client key and no other secret** *(since audit wave 2b's Chunk 66,
2026-11-20, by the owner's ruling that CI makes no paid call)*. Until then a row above
listed `OPENROUTER_API_KEY` as a CI secret of `api-drift.yml`'s paid probe; that job is
gone, the probe is run by hand on a person's machine, and
`tests/test_ci_makes_no_paid_call.py` fails by name for any secret a workflow reads
that `SECRETS_CI_MAY_HOLD` does not name with its reason. What it cannot see, as it
says: a key that never passes through a `secrets` expression (a repository variable, a
key a script fetches, a key a runner holds in its own environment).

**Every runner of the pool may run this repository's tests** (the owner's ruling of
2026-11-20, "All runners are fine"; the pool had six that day). Since 2026-12-24 that
takes in machines the pool rents at Fly or Azure, for the governance, curation, player
and contract suites (`fly = true`, `.testament.toml`; the owner's ruling of that day):
what is said below of a runner then holds for a cloud provider's machine. Which machines
the others are is the pool operator's record, not this public repository's. What a runner sees
and does, from `AGENTS.md` § Running tests and `.testament.toml`:

- **It sees the worktree sent to it**: tracked files, and uncommitted and untracked
  ones too, so work not yet pushed is read there before it is public. Files git
  ignores, `.env` among them, never leave the submitting machine.
- **It holds none of this repository's secrets.** The suites that reach a museum or
  spend money (`live_*`, `llm_eval`) are not on the pool and run by hand on a person's
  machine, so no model or museum key is given to a run. CI's run reads one secret,
  the pool's client key (`TESTAMENT_KEY`), which sends the worktree and calls no model
  (`SECRETS_CI_MAY_HOLD`, `tests/test_ci_makes_no_paid_call.py`).
- **It runs this repository's code**: every suite in the project's container image
  (`executor = "container"`); the real-Player test fetches Arrt Player from GitHub;
  and a run signed with its submitter's owner secret builds the server image's test
  stage on the runner's host, outside a container (`docs/testing.md` § The image's
  test stage on the pool; the host executor, ruled the same day).
- **What a runner that misbehaved could do**: read the sent worktree, and report a
  verdict that is not true. Neither reaches the household's Library or any paid
  service, because no run carries a credential for them. A false green is not caught
  by anything in this repository: CI's required check runs on the same pool, and only
  its fallback, on GitHub's runner, runs elsewhere. The ruling did not weigh that case
  by name; it is written here so that it can be.

The display plane holds no credential except the TV pairing token and, once it
pulls over HTTP, its own client token, and the curation plane holds no
device credentials. That falls out of the topology rather
than being separately enforced.

> **Landed (waves 2 to 4, 2026-09-30 to 2026-10-10).** The separation above is now
> one of *machines*: the OpenRouter key and any museum keys are secrets of the
> server's container on the NAS, not in its image and not in this public
> repository; the television's pairing token stays with the Player, and the server
> holds none and knows no television. The Player holds one **client token**, per
> client since 2026-10-02 (`clients.md`; its row is in the Inventory above, and
> wall tokens are retired, the server dropping any stored wall verifier on opening
> a catalogue that holds one, `migrations.retire_wall_tokens`). It is 32 random
> bytes, shown once, compared in constant time and never logged: a refusal is
> logged by client name, or as "an unknown client", once per subject per ten
> minutes. It is still the only credential held by something other than the
> curator's processes.

### The repository is public

`brookstalley/arrt` (renamed 2026-09-30 from `samsung-frame-art-loader` to `curatarr`, and 2026-10-01 to `arrt`) is a **public** GitHub repository. This is
the single most important fact in this document, because it converts "don't commit
secrets" from hygiene into a hard requirement with an audience.

**A secret must never appear in source, in a committed config file, in a test
fixture, or in a log line that could be pasted into an issue.** Deployment values
already have a Critic-enforced norm keeping them out of source
(`project-preferences.md`); secrets are the same rule with a worse failure mode.

### `token_file` was a leak, and it is closed — 2026-07-27

**Status: remediated.** The Samsung TV pairing token had been committed since
`e825276`. It was untracked and gitignored in `ba007cd` (issue #4, closed), and
the operator confirmed **the leaked token had already expired**, so the re-pair
that rotation would normally require was not needed. Both halves matter: untracking
alone would not have closed it.

**The residue is honest and permanent.** The expired token is still in git history,
which is public and cloned. That is not fixable by any future commit and does not
need to be: an expired LAN-scoped token authenticates nothing.

**The rule this leaves behind, which still binds.** The remediation for a leaked
credential is *rotation*, not deletion — the sequence below is the one to follow
if a **live** token is ever committed again. It is kept because the reasoning is
what makes the next incident cheap, not because this incident is open.

**Honest severity: low, and deliberately not inflated.** The token is LAN-scoped
— an attacker needs to already be on the household network to use it, and an
attacker already on the household LAN can reach the TV's pairing flow anyway. The
realistic worst case was someone changing what is on a television. While it was
open it was recorded as unfixed rather than quietly downgraded, because "we decided
it was fine" and "we forgot" look identical in six months — and it is now recorded
as closed with the evidence, for the same reason.

**Order of operations — CORRECTED 2026-07-20 (Critic R-1). Untrack first, then
rotate.** This artifact previously prescribed the reverse, and that order creates a
*second* leak: rotating while the file is still tracked puts the freshly-issued
token into a tracked file, where the next `git add -A` commits it. This repository
is developed with frequent `git add -A`, so that window is not theoretical.

The old order was argued from *perception* — that untracking first "creates the
impression it has been dealt with". That concern is real but is answered by honest
prose, which this section already carries. It is not worth a second exposure.

1. **`git rm --cached token_file`, add it to `.gitignore`, commit.** Costs nothing
   in security terms — the old token is already public in history — and guarantees
   the replacement is never tracked. *(Done 2026-07-27.)*
2. **Re-pair against the TV** (physical access required). The new token is written
   to an untracked path and never enters git. *(Not needed for this incident: the
   leaked token was confirmed already expired. Required for any live one.)*

> **The operational hazard this note described is gone (2026-07-27), and the
> remediation sequence it prescribed must not be followed.** It read: `token_file`
> is read at runtime by relative path (`tvart.py`), so because deployment is
> `git pull`, the commit that untracks it **deletes it on the Pi** — meaning untrack
> and re-pair had to be done in one sitting, with hardware access.
>
> That coupling was removed by the config hoist: the token now resolves under
> `ART_ROOT` (`config.tv_token_file`, passed explicitly at both call sites in
> `tvart.py`), which is outside the checkout. Untracking it therefore does not
> delete it on the Pi, and the two steps are independent. **An operator following
> the old sequence would be scheduling hardware access for a problem that no longer
> exists** — which is why this is corrected here rather than quietly deleted.
>
> The relative-path load was itself an instance of the hardcoded-deployment-value
> departure recorded in `project-preferences.md`. That departure is closed.

**What this does not fix:** the token remains in git history, which is public and
cloned. Only rotation invalidates it. Untracking is hygiene for the *next* token,
never remediation for this one.

### Private network details in public history are accepted residue — 2026-11-19

**Status: accepted by the owner, nothing in use changed.** The audit of 2026-11-19
found that this public repository's history still carries real details of the
household's network, which the tree no longer does:

- **A television's private (RFC 1918) LAN address**, in the 2024 modules
  (`config.py`, `art.py` and `remote_test.py`), in the commits `56677f4d` and
  `5244a83e`. Both are reachable from `origin/main`. The address left the tree in
  `ba007cdc`.
- **The Pi's mDNS hostname with its login name**, in a findings artifact, in the
  commit `a7dd24bd`, scrubbed from the tree in `530b3c14`.

The details themselves are not repeated here: this is the public tree, and the
commit ids are how to find them. **The owner ruled on 2026-11-19: "leave commits
alone, later we can get that"**, and on the provider keys, "don't sweat the keys"
(`owner-rulings.md`). So:

- **History is not rewritten.** Rewriting a public history that is cloned changes
  every commit id downstream of it, for details whose exposure is LAN-scoped (an
  address that routes nowhere outside the house, a hostname that resolves only on
  it). Honest severity: low as an exploit,
  and a breach of `project-preferences.md`'s deployment-values rule as policy, which
  is why it is recorded and not quietly dropped.
- **Nothing in use is changed**: no address was renumbered, no host renamed, no
  login retired, and no key rotated, because of this record. The provider keys
  are temporary and are not rotated on the owner's word. If the owner reopens it,
  the work is a history rewrite plus a renumbering at home, and the private
  specifics belong in the operator's own repository either way.
- **CI holds no OpenRouter key, so there is no CI key's ceiling to record**: the
  pool's client key is the one secret a workflow reads (`TESTAMENT_KEY`, § Inventory),
  held to that by `tests/test_ci_makes_no_paid_call.py`'s `SECRETS_CI_MAY_HOLD`. The
  key the server holds is bounded at the provider, as § Inventory says.

**The guard that exists does not see history.** `tests/preferences/test_deployment_values.py`
reads the tree as it is: one check refuses a private-range address or a home path in
a source module, and another refuses this checkout's own deployment values in any
tracked file. A hostname written into a document is not a shape the first looks
for, and neither reads a commit that is already made.

## Prompt Injection

This is the product's most interesting exposure and the one most easily
overstated in either direction.

**The mechanism.** Discovery reads arbitrary gallery sites, prize pages, artist
portfolios, and search results — text an attacker can influence — and feeds it to
an agent whose tools mutate the catalogue and spend money. There is no way to
build the product's core feature without this exposure existing.

**A guarantee was voided on 2026-07-19 and is not restored here.** This model used
to rest on *"agents cannot auto-accept; every addition stops at curator review."*
That stopped being true when `art_review(action='set_verdict')` was placed on the
MCP surface — a deliberate decision, because the review gate's real content is
that *a human saw the artwork*, not that a surface was denied a tool. An injected
instruction now has a verdict tool within reach.

What bounds the exposure now, **in descending order of strength, with the weak
ones labelled as weak**:

| # | Bound | Strength |
|---|---|---|
| 1 | **The spend cap fails closed**, enforced by OpenRouter server-side rather than by our code | **Strong.** A poisoned page cannot run up an unbounded bill, and it cannot be bypassed by a bug in our metering |
| 2 | **Tool authority is narrow** — no filesystem access, no shell, and **no fetch by Arrt a curator did not first accept**. Blast radius stays inside the catalogue | **Strong, and narrower than it was.** Structural, but see the re-derivations below: acquisition fetches, and what bounds it is the URL policy rather than the absence of the capability; and a source plugin may read a page the run's search cited before anything is accepted (§ Plugins read pages a search cited) |
| 3 | **A per-run search cap** bounds a single runaway run, not just the month | **Moderate.** Bounds cost and loop length, not content |
| 4 | **Acceptance is visible and fully reversible** — it changes the wall, the most conspicuous surface the product has, and archive restores | **Weak as prevention.** It is detection and recovery, not prevention |
| 5 | **`set_verdict` requires explicit ids**, so the accepted set is enumerated in the transcript | **Weak.** An agent can enumerate first. It buys visibility, not refusal |
| 6 | **The curator is present** in the session that issued the request | **Weakest.** This is a property of how the operator works, not something the system enforces |

**Bounds 4–6 are materially weaker than "cannot" and are stated as such.** The
honest summary: the realistic worst case is a poisoned page steering candidate
selection, burning budget, or getting an unwanted image onto the wall until
someone looks. **Annoying and visible, not a breach.** There is no tenancy to
cross, no payment surface to abuse, and no credential the agent can reach that
opens more than a wall's art (§ The credential trigger fired, below) — and
**nothing an injected page can reach reads the curator's words back out to
anyone else** (§ The curator's own words, below). It said "no PII to exfiltrate"
until 2026-08-12; the conclusion is unchanged and the premise is narrower.

**What would change this assessment.** If any of the following land, this section
must be re-derived rather than extended:

- A tool that reads or writes the filesystem outside ART_ROOT, or that fetches an
  arbitrary URL on request.
- Unattended or scheduled discovery with no curator in the session — this removes
  bounds 4 and 6 simultaneously, which are the two that depend on a human being
  around.
- Any credential becoming reachable from a tool.

> **Fired and re-derived 2026-11-09:** § The unattended trigger fired, below.
> `re-architecture.md` § Procurement's **Watches** (standing searches re-run on a
> cadence with no curator in the session) are built, remove bounds 4 and 6, and
> carry a per-Watch spending cap, which is bound 1's control and bounds cost, not
> content. Auto-accept is not offered (the owner, 2026-11-09): what a Watch finds
> waits in To review.

### The credential trigger fired — re-derived 2026-11-19

The third trigger above, "any credential becoming reachable from a tool", fired
without this section being re-derived. `art_display(action='issue_client_token')`
(on `art_players` since audit wave 2b's one MCP break, 2026-11-20, unrenamed)
is on MCP (`mcp/bindings.py`): it mints a Player's token and returns it, once, into
the agent's context and so into its provider's transcript. The audit of
2026-11-19 found it. **Decided 2026-11-19 in the audit's plan (`build-plan-audit-wave-1.md`, vetoable by the owner):
the action stays on MCP**, because taking it off would remove the only agent path
to re-pair a Player, for a credential whose reach is a wall's art.

- **Who has it.** A full MCP client. Not Ask: `ASK_SCOPE` names no `art_display` action
  (`ask/prompt.py`), so a page an Ask reads cannot ask for it. An agent that
  reads a poisoned page and also holds the full MCP surface can.
- **What it opens.** A client token reads the manifests and renders of the walls
  assigned to that client, the client document, and forges those walls' and the
  client's heartbeats (§ Credentials and Secrets › Inventory). It opens no
  catalogue, no spend, no setting, no other credential, and no television: the
  TV's token never leaves the Player.
- **What minting costs the house.** Minting a client's token revokes the one the
  real Player holds, so that Player is refused (`401`) until it is given the new
  one. It keeps rotating its cache. An injected agent can therefore take a wall
  off its feed, and cannot repoint or blank it.
- **What the token is worth to whoever reads the transcript.** What the household's
  provider already holds of the household's art, and a read of the walls' feed
  from the LAN, which any LAN client has by the model above. It is weak as
  prevention and is labelled as such.
- **What would change this.** A token that opens anything beyond the walls assigned
  to its client, or a tool that reads a token back after it was issued (the server
  keeps only a verifier, and a test holds that, `test_the_token_is_stored_only_as_a_verifier`).

### The fetch trigger fired — re-derived 2026-08-03

The first of those triggers has landed. Acquisition fetches the URL a `Source`
names, and it does so with a third-party binary whose input argument accepts a
local path as readily as a URL: probed at 2.18.1, `dezoomify-rs /etc/hosts` reads
the file and runs every parser over its contents, loopback addresses are attempted,
and `--bulk` will take its list of URLs *out of a file it reads*
(`dezoomify-cli-findings.md`). Those URLs originate in web discovery, which the
mechanism paragraph above establishes as attacker-influenceable.

**Bound 2 is re-derived rather than extended, per the rule above.** It no longer
rests on the capability being absent, because it is not. It rests on three
properties, and each is weaker than "the tool cannot do this":

1. **A fetch is reachable only through a URL a curator already accepted.** Nothing
   on the surface takes a URL as an argument; `retry_acquisition` re-fetches what a
   `Source` already holds, and a `Source` exists only because a verdict promoted a
   reviewed candidate. This is real but **not** a human URL audit — a curator
   approves a picture, not a hostname. *(Since 2026-12-23 the verdict may be given
   before the scan is found: a Get with `keep` accepts the best confirmed scan at
   the quality minimum. A person still chose the work, but nobody looked at the
   scan, so what bounds its address is bound 2 and the source plugin, as for every
   tiled fetch below.)*

   > **Narrowed 2026-08-04, and it no longer holds as first written.** A tiled
   > fetch is now made against a URL **no record holds**: the provider is asked
   > where the object's image service is, and its answer is what gets fetched. So
   > the accepted `Source.url` bounds which *object* is fetched, not which
   > *address*, and a compromised or malicious provider response is a live path to
   > choosing one.
   >
   > What carries the weight instead is two checks, both in code and both tested:
   > the advertised IIIF base must start with the museum's own `https` host before
   > it is used (`library/sources/artic.py`, and the mutation sweep kills a version that
   > trusts whatever is advertised), and **bound 2 below runs on the resolved URL
   > rather than on the recorded one** — so scheme and routability are checked on
   > the address actually fetched. *(It read "re-runs … rather than only on the
   > recorded one" until 2026-08-04, which described a period when the recorded URL
   > was checked too. It no longer is on this path: gating a tiled fetch on a
   > provenance link nothing fetches recorded failures against innocent sources.
   > The property asserted here is unchanged — the fetched address is checked —
   > and it is now checked once rather than twice.)* A resolver that returned
   > `file:///etc/passwd` is refused before the binary is invoked, which is asserted
   > directly. Bound 1 is therefore weakened, and bound 2 is what now does the work
   > it used to share.
2. **Scheme and host are checked before invocation, not after.** `https`/`http`
   only, and the resolved address must be publicly routable — loopback,
   link-local, RFC1918 and `.local` are refused. This is what keeps a poisoned
   candidate from turning the loader into a probe of the operator's own LAN, which
   is the one asset on this network that a purely external attacker cannot
   otherwise reach.
3. **The binary never receives an unvalidated argument, and never a shell.** argv
   list, no shell, `stdin` at `/dev/null`, an explicit `--image-index` so no input
   path can reach an interactive prompt.

   > **Extended 2026-11-30.** For a source whose reader describes its tiles as JPEG,
   > the argument is a local `info.json` this process writes in the source's tile
   > cache, at a path nothing remote chooses. It holds whole numbers the reader
   > parsed and, as its own address, the URL `check_fetchable` passed. What the
   > museum's `info.json` says its address is reaches nothing, so on this path the
   > tiles cannot be moved to another host by that document, where a document the
   > binary reads for itself can move them. A reader's headers are checked too
   > (`FetchLocator`): `From` or a name ending in `-User-Agent`, with one line of
   > printable ASCII. What such a header says is the plugin's, and any process on
   > the machine can read it in the binary's arguments.
   >
   > **What this does not stop: a redirect.** The binary follows redirects itself,
   > unchecked, and carries the headers with it (observed at 2.18.1: a 302 to another
   > host was asked with them intact). So if the Art Institute's image host redirected
   > a tile elsewhere, that host would be sent `ARTIC_USER_AGENT`, contact address and
   > all. The binary has no option that stops it. The same is true of the plugin's API
   > requests, which follow redirects with the header; the `info.json` request follows none.

**Redirects are the door a host check normally leaves open, and it is closed.**
The check runs against whichever URL this path is about to fetch — the recorded
one on the direct-HTTP path this paragraph describes, and the *resolved* one on
the tiled path, per the amendment above. Either way it is one check, of one
address, before one fetch. A client left to follow redirects itself would let a
source answer a checked public URL with a `Location:` naming `127.0.0.1`,
reaching the operator's network through the one hop nobody validated. The transport therefore follows one hop at a time and puts every
`Location` through the same check, resolving relative ones first so the string
checked is the string requested.

**What this deliberately does not do is allowlist hosts.** `data-model.md` scopes
`source_class = contemporary_web` with an open provider vocabulary — galleries,
prize sites, artist portfolios — so a registry of permitted hosts would make every
new gallery a code change and would quietly re-scope the product. The check is
therefore on what a host *is* (publicly routable) rather than on which host it is.

**The honest residual.** An attacker who gets a poisoned candidate past a curator
can cause one authenticated-as-nobody GET to a public host of their choosing, from
the operator's network, and can have the response written to `ART_ROOT` as an
image. That is a worse position than before this chunk and it is not reduced to
nothing by any of the three properties above. It stays acceptable for the same
reason the rest of this section does — one principal, a LAN-only surface,
no PII, no tenancy, no payment surface — and it is recorded here rather than
implied so that a future reader weighing a fourth trigger starts from the real
baseline.

### Plugins read pages a search cited — re-derived 2026-10-05

The fetch trigger has a second, narrower form. Phase 2 now hands every finder the
pages the run's web search read (`ImageQuery.pages`, `source-plugins.md` § Pages
a search read), so a plugin may read a page **before any curator has accepted
anything**, at an address the open web chose. Before this, a plugin read only
addresses it built itself: its own host, from a work's title or Wikidata item.
The owner approved this on 2026-10-05, for gallery works, which have no other
route (`build-plan-ask-pages.md`).

**Bound 2's first property no longer covers plugin reads.** "A fetch is
reachable only through a URL a curator already accepted" still holds for every
fetch Arrt itself makes, acquisition included. It never covered a plugin's own
requests, which are unguarded (§ Source plugins), and now those requests can
reach an address taken from search results. What bounds them instead:

1. **Only the search's citations.** The pages are what the search engine read,
   never an address in the model's answer (`phase_one.py`, `_cited_pages`), so an
   injected instruction to *name* an address reaches nothing. An attacker has to
   get their page into the search's results, and then the page they control is
   the one read, which they could have served to anyone.
2. **Arrt checks each address before a plugin sees it**, with property 2 above
   (`check_fetchable`, in the runner): http(s), publicly routable, no `.local`
   name. A citation naming the operator's LAN never reaches a plugin. A plugin's
   redirects and later requests are its own, and unguarded. So is its own lookup
   of the name: an attacker who controls a cited host's DNS can answer Arrt's
   check with a public address and the plugin's connection with a LAN one (DNS
   rebinding). The read is a GET whose answer is parsed for a gallery's markup and
   never returned to the attacker, so it can reach a LAN service but not read it
   back; accepted on the same grounds as § The fetch trigger fired's residual.
3. **A plugin reads only pages of a shape it recognises**, on that page's own
   host (`docs/source-plugins.md` § A finder). This is the plugin's property, not
   Arrt's: it holds for the plugins in this deployment and is what their reviews
   check.
4. **What a plugin reports still stops at review.** Its title, artist and image
   address are outside text (§ Source plugins), judged by the identity check, and
   nothing is fetched by Arrt until a curator accepts the work. The Artlogic
   plugin reports images only on Artlogic's asset host, so an injected page cannot
   name an arbitrary image to fetch.

**The honest residual.** An attacker who gets a page into an Ask's search
results can have a plugin GET that public page (or, through rebinding, a LAN
address, blind), and, if it is shaped like a page
the plugin reads, steer which image is offered for review. That is the realistic
worst case § Prompt Injection already names, now reachable one step earlier, and
it still stops at the curator. Each Ask is started by a person, so bound 6 is
unchanged for an Ask. A Watch removes it, and § The unattended trigger fired,
next, re-derives this residual without it.

### The unattended trigger fired — re-derived 2026-11-09

`build-plan-watches.md` builds **Watches**: a household's request in words, which
Arrt re-runs as an ordinary discovery run on a cadence, with nobody in the session
(`initiated_by` `unattended`, and the run's `watch_id`). This is the second
trigger above, and it is re-derived here, not extended.

**What the owner ruled, 2026-11-09, on the advisor's recommendation:**
- **Review only.** Everything a Watch finds stops in New arrivals. **Auto-accept is
  not offered**, and nothing a Watch runs can write a verdict.
- **Only verdicts shape taste.** Nothing a Watch finds reaches taste or any
  prompt until a curator gives it a verdict (`agents-and-memory.md` open
  question 2).

**The bounds, with nobody in the session.** The table above, re-read for a
Watch's run:

| # | Bound | For a Watch run |
|---|---|---|
| 1 | The spend cap fails closed, at the provider | **Unchanged, and the strongest.** Two Arrt-enforced budgets sit under it: the household's unattended allowance and the Watch's own monthly cap. Both are checked before a run starts and fail open on a ledger bug (`build-plan-unattended-settings.md` § Tradeoffs), so they bound unattended work's share and never replace the ceiling |
| 2 | Tool authority is narrow | **Unchanged, and stronger than for an Ask.** A Watch's run is phase 1 (one completion with the provider's web search and **no function tools**, `library/discovery/openrouter.py`) then phase 2 (finders over the cited pages, § Plugins read pages a search cited). The model's answer is a work list, read as data. It holds no catalogue tool, so no verdict tool is in reach of anything a Watch's search reads |
| 3 | The per-run search cap | **Unchanged.** A Watch's run is capped like any other |
| 4 | Acceptance is visible and reversible | **Becomes the bound that carries the weight, and holds by construction.** Nothing reaches a wall without a curator's verdict, because no unattended path writes one. It is still weak as prevention of a *bad review card*, which is what an attacker can now produce unattended |
| 5 | `set_verdict` requires explicit ids | **Inapplicable to the run**, which holds no verdict tool. It still bounds an agent on MCP, as before |
| 6 | The curator is present | **Removed.** This is what makes the work unattended |

**What is new, and what bounds it:**

1. **A planted page is read again on every pass.** An Ask reads a page when
   someone asks. A Watch whose words lead its search to an attacker's page reads
   it every hour, day or week. The worst case is unchanged: it steers what is
   proposed, and the proposals stop at review. Its frequency rises, and it is
   bounded in cost by bound 1's three budgets and in reach by bound 4.
2. **An agent can write a Watch and switch unattended work on.** The household's
   own agent reaches `/mcp` from the LAN (§ Trust Boundary), and both the Watch
   and the unattended settings are writable over MCP (the parity rule, and the
   owner's ruling of 2026-11-09 on settings). An agent steered by text it read
   (an Ask's search, a page, a review card's title) can therefore start standing
   unattended spend that nobody asked for. What bounds it:
   - **the allowance may not exceed `MONTHLY_BUDGET_USD`** where one is set, and
     the provider's key limit stops the bill regardless;
   - **every write is attributed**: a Watch stores `updated_by`, the settings
     store does too, and each change is logged with its surface, so a surprise
     in the month's spend is traceable to the surface that made it;
   - **the result is review cards**, which bound 4 stops.
   This is **accepted** (the owner, 2026-11-09: Watches are writable over MCP), for the reason § Trust Boundary gives for every LAN
   client: the household that runs the agent is the boundary. It is weak as
   prevention and is labelled as such.
3. **A Watch's words are the household's, and its finds are outside text.** The
   words are shown as text (§ Direction). A find's title and artist are outside
   text, as an Ask's are (§ Source plugins). Neither is told to a later prompt
   until a verdict, so a find cannot steer the next run of its own Watch.

**The honest summary, re-stated without bound 6.** The realistic worst case is
an attacker's page steering what an unattended run proposes, on a schedule,
spending inside the unattended allowance, and leaving unwanted cards in New arrivals
until someone looks. **Annoying, bounded in cost, and visible. Not a breach, and
nothing reaches a wall.**

**What would change this, besides the triggers above:** any unattended path that
can write a verdict, which includes auto-accept and also an agent run unattended
with catalogue tools; any prompt that is told unreviewed finds; or an allowance
that is no longer bounded by the monthly budget.

**A path this section's table did not name, found by the audit of 2026-11-19.** An Ask can write taste: `art_taste` `set` is in `ASK_SCOPE`, and
`TasteService.brief` is quoted into every phase-1 prompt, a Watch's included. A web
page an Ask reads can therefore plant a standing instruction, up to 160 characters
per judgment and 200 judgments, that the next unattended run reads. It is known
and accepted (§ The curator's own words) and bounded, since phase 1 holds no
tools, results go only to review, and the write is visible in the thread and
countable. It contradicts the claim that a Watch's prompt is told only what the
household said, which is why it is named here: **what would change this includes
anything Ask can write that a later unattended prompt quotes.**

## Content Appropriateness

**This is a safety concern, not a security one, and it is the one with a real
victim.** It is documented here because nothing else owns it.

Discovery searches the open web, so a mis-aimed intent or a poisoned page can
surface work that is explicit, disturbing, or simply wrong for a living room. The
consequence lands on the household persona — **people with no interface, who never
opted in, and who see whatever is on the wall.**

It fires without an adversary. An honest search returning honest results the
curator would not have chosen is the common case; prompt injection is the rare one.

**The control is the review gate, and its content is that the reviewing surface
shows the image.** Not that a surface is withheld — that framing was tried and
voided. Every surface on which a work can be accepted must display the image
first, including an agent's.

Two things follow that must not be traded away later:

- **A curator accepting on a title and a rationale alone is this control's failure
  mode, not its mitigation.** An MCP tool result that returns candidate metadata
  without the thumbnail defeats the gate while appearing to honour it. This is
  precisely why candidate thumbnails are returned inline as image content blocks.
- **The gate must not be relaxed on convenience grounds.** The spend argument for
  relaxing it is void anyway — spend is already capped by a stronger control — so
  any future proposal to skip review is trading the only protection the household
  has for a saved click.
- **What the MCP surface can and cannot enforce, stated exactly (added
  2026-07-20).** Returning the thumbnail inline guarantees that the *model* saw
  the image and that it is present in the transcript at the moment of acceptance.
  It cannot guarantee a *human* looked — rendering depends on the client, and
  looking depends on the curator. So the gate has two strengths: the web UI
  enforces "a human saw it"; MCP enforces "it was there to see". This is the same
  shape as bounds 4–6 under Prompt Injection — visibility, not refusal — and is
  recorded so the product brief's success criterion is not read as a stronger
  guarantee than the surface can carry. A backstop is filed as backlog work, not
  committed design: a "recently accepted over MCP" shelf in the curation UI, so
  everything accepted agent-side gets a guaranteed second human look on the next
  visit.

## Data Privacy

Almost nothing to say, which is itself worth recording so a future reader does not
assume it was overlooked.

- **No accounts, user records, analytics or telemetry** leaving the device. The
  one personal text held is the private note below.
- **No third-party data sharing.** Data flows outward only to OpenRouter (prompts
  and, for mat colour, artwork thumbnails), to museum APIs (ordinary requests) and,
  once the owner turns sending on, to Heresay, the operator's own service (since
  2026-11-29, #451): the museum documents the sources read and the searches they
  made, each with its query, scope and results as the museum received and answered
  them. A search's query can carry words that started in the curator's request, so
  those reach Heresay too; nothing else of the curator's does.
- **Artwork thumbnails go to a model provider.** Worth noting rather than hiding:
  mat-colour selection sends a downsized artwork image to OpenRouter. The images
  are public museum works, so the disclosure is nil, but the data flow is real and
  should not be discovered later as a surprise.
- **Logs must not contain secrets.** The one live rule in this section, and it has
  teeth because the repo is public and log excerpts get pasted into issues. Owned
  by `observability-strategy.md`.

### The private note

The one free text the product stores about a person: their note on a work
(`data-model.md` § Artwork, `note`). It goes to their own browser, and into
backups with the rest of the catalogue. **It is never sent to a wall, a Player
or its manifest, a label, a model (Ask, discovery, the mat, or an assistant over
MCP, so MCP has no twin of it) or Heresay, and its words are never logged.** It
is held apart from the `Artwork` record that all of those are built from, and
`tests/integration/test_work_note.py` reads each payload for it.

### The curator's own words

**Apart from that note, nothing the product stores is a free-text record of a
person since 2026-10-09.** From 2026-08-10 `ConversationTurn.text` was: Ask's threads were
kept so affinities could be re-derived from them, and deleting a conversation
(ruled by the operator 2026-08-12, closing issue #118) removed one this way: the
turns went, and the judgments and spend rows citing them kept their
records and lost only the citation. Ask's threads are no longer stored (the
owner, 2026-10-08; `build-plan-ask-agent.md`). The catalogue migration that
retired them applied that same rule to every thread at once, so no judgment and
no cent went with them. An affinity's `rationale` is the model's account of a
judgment, not the curator's words, and stays.

**Where the curator's words go now**, each a flow worth knowing rather than a
disclosure worth worrying about:

- **The server's memory**, for the life of the thread: at most 20 threads, the
  least recently used dropped first, and none survives a restart. Ask's log line
  names the thread, its steps and its cost, never the words
  (`observability-strategy.md`).
- **OpenRouter**, which is asked with the whole thread on every reply.
- **The search engines behind SearXNG**, as whatever query the agent composes
  from them, when `SEARXNG_URL` is set.

**What web search lets in.** A page in the results is read by the model, so it
can try to steer the answer: the realistic worst case § Prompt Injection names,
reached through Ask. It stops at the same place. Ask's tools read, with one
write (`ASK_SCOPE`): `art_taste`'s `set`, which records a `stated` judgment. The
agent cannot get, hang or change any art, and cannot delete anything. **It can propose a theme**
(`art_theme`'s `propose`, since 2026-12-29), which writes nothing: the curator sees its name, its
groups and how many works Ask placed in each, and makes it with a press or not. What a steered page
could reach that way is a group's name, a model's words of at most `GROUP_NAME_CHARS` characters,
drawn as text, in a theme the curator chose to make. **A steered
page could make it write or overwrite a judgment** the curator never stated
(since 2026-11-08, `agents-and-memory.md` ruling 1). That is accepted, knowing
that a judgment is not only stored: it is told, verbatim, to every later Ask
reply and every paid phase 1 run until it is corrected. The write spends
nothing itself, shows in the thread as it is made ("Recording your taste: …"),
is counted in the reply's log line beside its thread id (`taste_writes`), and is
corrected on Taste. What it can cost later is bounded: each name and rationale is
told at most `TASTE_TEXT_TOLD` characters, and at most `TASTE_TOLD` judgments are
told (`library/services/taste.py`). The prompt tells the agent to record only what the
curator says in the conversation, which is a request to the model, not a bound.
Fencing tool results (`agents-and-memory.md` item 6) is the later, weak one. A card
is offered only for an item a tool returned from the library or Wikidata, never
for one the model names on its own, and a Get is the curator's press on it.

## Abuse Prevention

**Not applicable, deliberately.** There is one principal, on the house's LAN. There is no registration, no untrusted user input, no shared resource to
exhaust on anyone else's behalf, and no rate limiting because there is nobody to
limit. The only "abuse" vector is an unbounded agent loop spending money, which is
handled as a cost control (`nonfunctional-requirements.md` § Direction), not as an
abuse control.

> **Landed (Player surface and Watches).** Two footnotes, neither reversing "not
> applicable": **Players poll**, about once a second per wall, which is a handful
> of requests per second from known devices, load and not abuse; and **a Watch
> is a way to spend without a person**, whose per-period cap is a cost control
> under the same norm, not a rate limit.

## Supply Chain

**Curation's CPython does not come from Debian.** The 2026-07-20 interpreter
decision installs a uv-managed standalone build (`uv python install 3.14`), because
Trixie ships 3.13 and `3tears` requires 3.14. The security consequence is a
patching one, not a trust one: **`apt upgrade` does not patch curation's
interpreter.** CPython fixes reach it only via `uv python upgrade`, on Astral's
republish cadence rather than Debian's security cadence. The procedure is in
`operational-spec.md` § Routine Operations; the point recorded here is that a
CPython CVE is now a two-plane action where an operator would reasonably assume one.

The display plane is unaffected — it runs the system 3.13 and is patched by `apt`
like anything else.

> **Landed (wave 3).** The server runs as a container on the operator's NAS. Its
> CPython and its wheels come from the **image**, built from this repository and
> pushed to a LAN registry, so patching it means **rebuilding and redeploying the
> image**, not `uv python upgrade`. The image installs exactly the version in
> `.python-version`, uv-managed only, and `tests/test_one_python.py` holds it: a
> CPython fix is a change to that pin first, because rebuilding alone reinstalls
> the same patch. The image's base and build are a link in the supply chain of the
> same trust class as the PyPI wheels accepted above, and like them have no
> provenance policy; the uv image and the Debian base are pinned by digest, Python
> by exact version, uv by version in CI and the image *(2026-11-08)*. The Player
> stays on the Pi's system interpreter and `apt`, unchanged; the two-step caveat
> above (`apt upgrade` does not patch curation's interpreter) is the Pi's, and
> the server no longer runs there.

This is a narrowing of an already-accepted surface rather than a new one. Both
planes install PyPI wheels into venvs, which is a far larger volume of third-party
code than the interpreter, and that was accepted when the dependency set was
chosen. No dependency pinning or provenance policy has been decided — for a
single-principal LAN appliance that is a defensible position, but it is a position,
not an oversight.

> **Amended 2026-10-03: source plugins** (`source-plugins.md`, § Source plugins
> below). An installed source plugin and its dependencies are the same trust
> class as the PyPI wheels above, installed by the operator into the server's
> venv. A private plugin adds a derived image (`deploy/README.md` § A private
> source plugin) as a link after Arrt's own. That recipe constrains the install
> to Arrt's locked versions, which keeps Arrt's dependencies as they were tested.
> It does nothing for the plugin's own, and no pinning or provenance policy is
> decided for them either. *The owner's ruling* is that plugins load in-process
> (`re-architecture.md` § Sources are plugins). Classing them with the wheels is
> mine.

## Source plugins *(2026-10-03)*

**Installing a source plugin trusts it with everything Arrt has.** A plugin is a
Python package loaded into Arrt's process (`source-plugins.md` § Loading). Arrt
neither vets nor sandboxes it. *The owner chose* this over a separate service,
which would have isolated it, and accepted the trust that comes with it.

**What installing one trusts, concretely:**

- **Its code, and its dependencies' code, runs as Arrt**: same process, same
  user, same container. It runs at startup, when the module is imported (before
  its factory can decline), and on every call after.
- **It reaches what Arrt reaches.** That is:
  - the catalogue and the art tree, to read and to write;
  - the whole environment, the OpenRouter key included (`SourceContext.environ`
    is a read-only copy, and `os.environ` is there regardless);
  - the clients' token verifiers, which are hashes in the catalogue, not the
    tokens;
  - the network from inside the container, the house's LAN included.
  "A plugin writes no record, and files only in its own directory" is what the
  interface lets it say, not a barrier.
- **Its own requests are unguarded.** `check_fetchable` and the redirect checks
  (§ The fetch trigger fired) run on what Arrt fetches. A plugin's search,
  preview and page reads are made by the plugin's own client, and nothing stops
  one addressing the LAN. The one exception is the addresses Arrt hands it: the
  pages a run's search cited are checked before a plugin sees them (§ Plugins
  read pages a search cited).
- **Its dependencies can replace Arrt's.** They install into the same venv.
  Measured 2026-10-03: without a constraint, a plugin requiring `httpx<0.28`
  downgraded Arrt's locked httpx, and the image built cleanly. The derived-image
  recipe constrains the install to Arrt's lock, so such a plugin fails the build
  by name.
- **Its name.** Two installed distributions with one name load neither
  (`library/sources/loading.py`). So a plugin cannot take over a built-in's rows
  by taking its name, but installing one with a clashing name turns the
  built-in off. The health panel says so.

**What still holds, because Arrt keeps it rather than trusting a plugin to.**
Against a well-behaved plugin these are the boundary, and against a malicious
one, which has the access above, they are not:

- **A plugin's text is outside text.** Titles, artists and descriptions reach the
  page as text (§ Direction), and the model under § Prompt Injection's bounds,
  the same as a museum's.
- **Arrt fetches every locator a reader returns**, after bound 2 on the URL in
  the locator (§ The fetch trigger fired). Every built-in's finder reads its
  previews through the interface's `read_preview` (1.9), which asks the plugin's
  own host predicate before any request, follows no redirect and refuses a body
  past `preview_max_bytes`; the hosts below are each plugin's predicate. The Art
  Institute's reader also checks that its advertised IIIF base is the museum's
  own host, and its finder reads previews only under that host; both checks are
  the plugin's. Commons' finder reads previews only on `upload.wikimedia.org` and
  `thumb.wikimedia.org`, also the plugin's check. The Met's reader returns an image only on `images.metmuseum.org`,
  and its finder reads image heads and previews only there, also the plugin's
  checks. SMK's reader returns an image only from `api.smk.dk`'s download and
  thumbnail paths, and its finder reads previews only from `iip-thumb.smk.dk`
  or that thumbnail path, again the plugin's checks. navigart's reader returns an
  image only on `images.navigart.fr`, built from a file name it checks, and asks
  the API only for a vault in its table of publications; its finder reads
  previews only from that image host, also the plugin's checks. The NGA's reader
  returns an image only on `api.nga.gov/iiif/`, built from an image id it checks
  against the IIIF id's form; its finder reads previews only there and downloads
  the open data only from `raw.githubusercontent.com`'s
  `NationalGalleryOfArt/opendata` path, again the plugin's checks. Yale's reader
  asks only `manifests.collections.yale.edu` for a manifest built from a page
  number it checks, and returns an image only on `images.collections.yale.edu`'s
  `/iiif/2/` path, refusing a manifest naming a service anywhere else; its finder
  reads previews only there, also the plugin's checks. The Getty's plugin asks
  `data.getty.edu` for records and its SPARQL endpoint, writing a maker's name
  and a title's words into a query only inside string literals, and reading back
  only records and people of its own URL shapes; it reads manifests only under
  `media.getty.edu/iiif/manifest/3/` and returns an image, and reads previews,
  only under `media.getty.edu/iiif/image/`, again the plugin's checks. The
  Rijksmuseum's plugin asks `data.rijksmuseum.nl` only its collection search,
  with a title and a maker as query parameters, and reads only records on
  `id.rijksmuseum.nl` of its own URL shape, an object only by a number it checks;
  it reads image services, returns an image and reads previews only on
  `iiif.micr.io`, from an access point of the one shape it checks, again the
  plugin's checks. Cleveland's plugin asks `openaccess-api.clevelandart.org`
  only its artwork search, with a title and a maker as query parameters, and
  records by an accession it checks (a year, then dotted parts of letters and
  digits, so it never leaves its path segment); it reads a museum web page on
  `clevelandart.org` only for its accession, never fetching it, and returns an
  image and reads previews only under `https://openaccess-cdn.clevelandart.org/`,
  again the plugin's checks.
  The V&A's plugin asks `api.vam.ac.uk` only its object search, with a title and
  a maker as query parameters, and records by a system number it checks
  (`O` and digits); it reads a web page on `collections.vam.ac.uk` only for its
  number, never fetching it, and reads image services, returns an image and
  reads previews only under `https://framemark.vam.ac.uk/collections/`, from a
  service of the one shape it checks (one asset id), refusing a record naming a
  service anywhere else, again the plugin's checks.
  The Smithsonian's plugin asks `api.si.edu` only its Open
  Access search, with a title and a maker in one query parameter, and records
  only by an art unit's record id it checks, sending its key in a header and
  never in an address; it returns an image only on `ids.si.edu`'s download and
  delivery routes, reads previews only from the delivery route, and reads an
  original's head only in the `smithsonian-open-access` bucket, after asking the
  download route with no redirect followed and checking the `Location` it
  answers; the key goes to no image host, and all of it is the plugin's checks. The IIIF parsers
  (interface 1.3) fetch nothing, so they add no request a plugin did not make. A
  third-party reader's locator gets bound 2 only: any public address.
- **A plugin's call ends at a deadline, and an answer is checked beyond its
  type** (interface 1.5, 2026-11-19). A finder, reader, preview or browse that has
  not answered in its deadline (60, 60, 30 and 120 seconds, or what the plugin
  declares, at most 3,600) is recorded as "could not be asked" and the run goes
  on. Python cannot stop it, so it runs on a daemon thread, at most four per
  plugin at once, after which new calls to that plugin are refused without being
  made: what a hung plugin costs is a few threads, no longer every Get. An image's
  dimensions must be positive whole numbers, its text at most 2,000 characters
  and a preview within `preview_max_bytes`, or the answer is a fault. Against a
  well-behaved or merely slow plugin this is the boundary; against a malicious one
  it is not, since it can start threads of its own in the same process, which is
  the reason the ceiling is a sanity bound and not a security one.
- **Arrt decides** a work's identity, its rights record, duplicates, review,
  quality, spending and storage. A plugin answers "what images exist, and where".
  Since interface 1.2 a plugin is handed a directory of its own under
  `ART_ROOT/sources/` for a copy of what it can fetch again (`source-plugins.md` §
  A plugin's own directory); the NGA's copy of its open data is the first. That
  directory is where the interface lets it write, which, like "a plugin writes no
  record", is not a barrier.
- **A plugin's error text is scrubbed** before the journal and the health panel.
  Every URL's query string is cut, found by running to whitespace, `"`, `<` or
  `>`, the characters an HTTP client always encodes. The scrub runs past `'` and
  `\`, which httpx leaves in a path and a query as they are (`O'Keeffe`), and a
  test checks every character httpx leaves unencoded, read from httpx itself. So
  `?q=van gogh&key=…` written raw would keep everything after the space, while an
  encoded URL, which is what an HTTP client's own error carries, has no space in
  it. *Mine*, accepted at review rather than built: no plugin here logs a raw
  URL, and `docs/source-plugins.md` tells authors not to.

**Why this is accepted.** One principal, who installs the plugin, on a LAN
appliance with no PII, tenancy or payment surface: the same reasons as
§ Supply Chain. **What would reopen it** (mine): a plugin from someone the operator does
not know, or a plugin that holds a credential of its own that it must not share
with Arrt. Either calls for the separate service the owner declined, not for a
check inside the process.

## Registry text *(2026-10-01)*

**The exposure.** The Artist page shows what Wikidata says about an artist:
descriptions, movement and work titles, collection names, and image URLs.
Anyone can edit Wikidata, so every one of those is attacker-influenceable text
arriving in the curator's browser, by a channel (`architecture.md` channel 9)
that no model reads, so the prompt-injection bounds above do not cover it.

**What bounds it, as built** (`build-plan-ia-foundations.md` Chunk 04):

- **Text is rendered as text, never as markup.** Every registry string reaches
  the page through `el`'s `text`, which sets `textContent`; a browser test feeds
  the page a description carrying an `<img onerror>` and asserts it arrives as
  words and runs nothing (`tests/browser/test_the_artist_page.py`).
- **An image URL is a Commons file or nothing.** The client keeps only
  `https://commons.wikimedia.org/wiki/Special:FilePath/…` and drops anything
  else the registry offers as an image, before it reaches an `img` source
  (`tests/unit/test_wikidata_client.py`); the page loads it with no referrer.
- **Links out are built from a checked QID**, never from a URL the registry
  supplied.
- **The server asks one constant endpoint and follows no redirect**, so nothing
  the registry says can steer a request at the operator's network.

**Wikipedia, since 2026-12-23** (`library/registry/wikipedia.py`). The server asks
the English Wikipedia for the opening paragraph of a work's article, when no museum
describes the work. The article's title is Wikidata's, so anyone can choose it:

- **One host, a constant, and no redirect followed**, HTTP or wiki. The title is a
  query parameter and nothing else; one holding a character no title can hold is not
  sent.
- **The answer must name the work's own item**, or it is not used, so a title moved
  onto another article describes nothing.
- **At most 256 KB read, in at most ten seconds over the whole answer**, not per
  read, so a server that trickles is given up on.
- **The paragraph is text.** It is escaped before `description_markup`, which every
  description passes through, so it reaches the page as the characters it is.
- **The link shown beside it is built here from the title**, on that host. A
  museum's credit links to that museum's own host: each built-in plugin builds the
  address from the object's id, or checks the one it was given as it checks a page it
  claims (`_facts` in `artic.py`, `cleveland.py`, `getty.py`, `rijksmuseum.py`).
  Arrt then keeps only an `https` address with nothing a link cannot carry
  (`sources/loading.py`), which is all it can say of a plugin from elsewhere.
- **A request says one title** and the deployment's `WIKIDATA_USER_AGENT`: nothing
  about the household or the library.

A stranger who edits an article can still put words on the operator's own screen,
under Wikipedia's name. That is accepted: they are credited, they are not markup,
and no model is given them as instructions.

**A picture off Commons, since 2026-12-24** (`library/registry/pictures.py`). The
server reads one small copy of the picture Wikidata names for a work the library does
not hold, for the colour its page stands it in. Which file it is, anyone can choose:

- **The first address is a Commons file path, and Commons answers it with a redirect**,
  so this one client follows them: at most three, each checked before it is asked, and
  only `https` on Commons' own three hosts.
- **Only what is served as a picture is read**, at most 1 MB of it, in at most ten
  seconds for the whole of it. An SVG is not a picture here.
- **It is kept** in the picture store, re-encoded, as every picture fetched from outside
  is (`data-model.md` § Direction), and read from there by the page's colour and by the
  comparing of a scan (`library/services/small_copies.py`, the one way to a copy). A file
  that would open to more than sixteen million pixels is not opened, and so not kept.
- **A request says one file name** and the deployment's `WIKIDATA_USER_AGENT`.

**Now a norm.** These were properties of one page, enforced by its tests. Since
2026-10-01 they are § Direction, which binds every page that shows outside text,
one-world search first.

## Open

- **Licence and rights enforcement — no longer open; this entry had gone stale.**
  Decided 2026-07-20: rights gate nothing. `rights_status` is a display-only
  provenance and source-quality signal, with named reopen triggers (sharing,
  export, or the catalogue becoming public). Decision and rationale live in
  `data-model.md` constraint 13; this entry is corrected rather than deleted
  because a reader of this document alone would have re-opened a settled question.
- ~~**Whether TV auto-update can be disabled.**~~ **Closed 2026-08-04: it can be,
  and it is.** Not strictly security, but it is the vendor-controlled capability the
  whole product rests on, and Samsung has already removed art mode from some units.
  The set is held at firmware 1310 with 1400 offered and declined; the standing
  recommendation is to stay there, because the update is one-way and every measured
  fact about this television is firmware-scoped. Reasoning, consequences and the
  re-verification path live in `operational-spec.md` § Risks — not restated here,
  because the version numbers will move and one home for them is enough.
- ~~**Opened 2026-10-01: a norm for showing external text in the browser.**~~
  **Closed 2026-10-01: ratified by the owner, and written as § Direction.** It was
  owed before one-world search (`build-plan-one-world-search.md`) ships, and is
  that plan's Chunk 01.
- **Opened 2026-09-30:**
  - **Player authentication on the LAN.** Closed 2026-09-30: a per-wall token
    (§ Trust Boundary, the note on the re-architecture); a per-client token
    since 2026-10-02.
  - **The re-derivation of § Prompt Injection for Watches.** Closed 2026-11-09:
    § The unattended trigger fired, written before any Watch can run
    (`build-plan-watches.md` Chunk 01).

  Both are closed; `re-architecture.md` § Open questions records each.
