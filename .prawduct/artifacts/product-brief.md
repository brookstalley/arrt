---
artifact: product-brief
version: 1
depends_on:
  - artifact: project-state
    section: product-definition
last_validated: null
---

# Product Brief

> **What it should be like to use is `experience-vision.md`** (2026-12-23): who it is for, what they want in their own
> words, and the nine rules every screen in the front of the house keeps. Read it before designing a screen.

## Vision

A curated art appliance for a Samsung Frame TV: the curator expresses intent in
natural language — "recent award-winning work", "American modernists" — and an
LLM-assisted discovery layer finds and acquires matching artwork at gallery
resolution, presents it on the wall with a museum-quality mat, and prints a
physical label beside it. The curator never manages files, URLs, or geometry.

The distinction that defines the product: **this is discovery, not search.** A
system that filters a known collection is a different, easier product. The
requirement is to find works the curator has not seen and could not have named.

> **Vision amended 2026-09-30 by the owner. Full record in `re-architecture.md`.**
> "A curated art appliance for a Samsung Frame TV" is what was built. The
> product being built toward is **two products**:
> - **A server, in the manner of Radarr/Sonarr,** that finds, acquires, maintains,
>   upgrades and enhances artwork (the *Library*) and decides what hangs on which
>   wall (*Programming*).
> - **A player, in the manner of a Plex client,** that "reads that library and
>   displays it, either on a Samsung tv or dumb LCD display or anything else". In
>   the owner's words: "the artwork cards on e-ink displays will be supported and
>   optional, with on-screen captions as an alternative."
>
> The defining distinction above, **discovery, not search**, is unchanged, and so
> is the curator's promise of never managing files, URLs or geometry. What changes
> is that the wall is no longer assumed to be one Samsung Frame. The Library gains
> **Watches** (standing searches that keep acquiring against an intent) and
> upgrade monitoring, the *arr half of the analogy.

## Landscape

The closest existing thing is [NickWaterton/gallery](https://github.com/NickWaterton/gallery),
by the author of the `samsungtvws` fork this project already depends on: a Flask
front-end on a Raspberry Pi with kiosk and display modes, a caption display, and
LLM-generated descriptions. It is worth reading before designing the curation UI —
it has already made many of the same decisions.

What it does not do, and this product does:

- **Curatorial intent as the input.** Gallery displays a folder you assembled.
  This product assembles the folder from a stated intent.
- **Acquisition at gallery resolution.** Tiled gigapixel fetching from museum
  sources, with metadata normalised across providers.
- **The mat-colour engine.** Vision-model-assisted selection reasoning in LAB
  space about mat area, artwork luminance, and the fact that an emissive display
  makes a bright mat overpower the work.

That third item is the hardest-won logic in the existing codebase and the clearest
reason to continue this project rather than adopt an existing one.

## Identity

> **Amended 2026-09-30.** "No chrome, no overlay" (below) stays the rule for the
> artwork itself. A **caption in the mat** is now a supported, per-wall label mode,
> as the 2026-08-07 ruling (`architecture.md` § Direction) already anticipated for
> a monitor with no e-ink. It is a label the Player sets in the mat area under the
> label typography rules (`accessibility-spec.md`), not an overlay on the work.

**Names, from 2026-10-08:** **Arrt** is the server (the Library and
Programming), and **Arrt Player** is the player at each wall. Both names are the
operator's. The server's was given on 2026-10-01 under a hard requirement,
replacing Curatarr. The player was Arrt on 2026-09-30, then Postarr, until the
owner renamed it on 2026-10-08: it is a player in the manner of a Plex or
Jellyfin client, not an *arr app, so it carries its server's name as theirs do.
"Samsung Frame Art Loader" describes the product as built, and retires as the
waves land. The server's *arr suffix is deliberate: the model is Radarr and
Sonarr (`re-architecture.md`). No branding reaches a wall, so the names appear
only on the curator's and operator's surfaces.

**Museum, not gadget.**

The curator-facing surface should read like a private collection management tool:
calm, typographic, image-forward. The household-facing surfaces — the TV and the
e-paper label — should disappear entirely into the artwork.

One hard constraint inherited from the existing product: **the TV output is the
artwork plus a mat, with no chrome, no overlay, and no branding.** The mat-colour
engine exists precisely so the bars read as a deliberate framing choice rather
than as letterboxing.

Beyond that, visual direction is deferred to design. The 2024 product had no
visual surface at all, so there is no existing style to honour or break from.

## Users & Personas

### The Curator (operator)

The single operator. Owns the hardware, the API keys, and every decision.

> **Direction, 2026-11-08 (`agents-and-memory.md` ruling 3).** Still one operator
> per installation, but no longer one installation: other households run Arrt
> from the public source on their own hardware. Defaults assume no particular
> household, Postgres is theirs to add or not, and unattended spending is off
> until they choose it.

- **Technical level:** advanced — authors the `3tears` framework this product may
  build on. The UI must not be condescending or hand-holding.
- **Needs:** express curatorial intent in natural language and get real candidates
  back; review, accept, and reject before anything reaches the wall; organise
  accepted work into themes and switch what the TV is showing; see what discovery
  cost, before and after running it.
- **Constraints:** will not run Kubernetes, NATS, or heavy infrastructure for a
  household appliance. Curation happens in short sessions — this is a leisure
  activity and must never feel like sysadmin work.

### The Household (viewers)

Everyone who sees the TV. **Non-interactive** — they never log in, configure, or
curate.

- **Technical level:** none.
- **Needs:** art that looks good on the wall at every time of day; enough context
  to know what they are looking at, via the physical label.
- **Constraints:** no interface, no accounts, no controls. This is the
  accessibility surface that matters most in this product, and it is a *physical*
  one — label legibility on a 16-level greyscale e-paper panel at reading
  distance, and artwork legibility at varying room brightness.

## Core Flows

> **2026-10-01:** these flows are pipeline stages. What the curator comes to do,
> and how often, is `user-scenarios.md`.

Framed as a pipeline with a human gate in the middle, because the product both
`runs_unattended` (display) and `has_human_interface` (curation).

| # | Flow | Priority |
|---|------|----------|
| 1 | Express curatorial intent — stated outright, or arrived at in conversation | must-have |
| 2 | LLM-assisted discovery — intent to works, then works to image instances | must-have |
| 3 | Review and accept a work with its selected image | must-have |
| 4 | Acquire and prepare | must-have |
| 5 | Organise into themes | must-have |
| 6 | Display and sync | must-have |
| 7 | Ambient adaptation | nice-to-have |
| 8 | Drive everything from an agent, over MCP | must-have |

**1. Express curatorial intent.** The curator states an intent — an artist, a
style, a prize, a period — in the web UI or through an agent. The system
interprets it into a discovery strategy. Cost visibility at the point of decision
is what makes the spend ceiling feel like a guardrail rather than a surprise; flow
2 explains where that estimate becomes a real number rather than a guess.

> **Direction changed 2026-10-08 — the owner's ruling. Read this before the
> 2026-08-10 amendment below.** Ask becomes one conversation with an agent that
> has the product's tools and searches as it talks: "the app exists to help
> people find art, artificial barriers around how people do that make no sense."
> So *Conversation forms intent; it does not perform discovery* no longer holds,
> and neither does the split between a direct intent box and a conversation:
> there is one box, and what the curator types says which kind of request it is.
> The agent spends without asking, and each reply shows what it cost after it
> ends; the ceiling stays on the provider's key (`nonfunctional-requirements.md`
> § Direction). **Built 2026-10-09** (`build-plan-ask-agent.md` Chunks 03 and
> 04), so the amendment below is history: threads are held in memory and not
> saved at first (old ones "are just gone"), which also retires the transcripts
> it kept for rebuilding affinities, and the direct box and the commit seam are
> gone.
>
> **Amended 2026-08-10: intent may be *arrived at* in conversation, not only
> stated.** This flow assumed a curator who already knows what to ask for. The one
> who says "I love Dalí and Delaunay — who else should I look at?" was not served
> by it at all, and that curator is the product's own Vision: finding works, and
> now artists, they could not have named.
>
> **Conversation forms intent; it does not perform discovery.** A turn answers
> from the model's own knowledge and shows a few sample pictures — seconds, and
> well under a cent. It acquires nothing, writes no artwork, and starts no run.
> When the curator commits to a direction, that direction seeds an ordinary
> discovery run, and **flow 2 is untouched from there**: the same two phases, the
> same estimate against a real work list, the same grid review.
>
> This is what preserves the two decisions that would otherwise have to be
> reversed. `data-model.md` chose one batch per run *because* a batch has a
> knowable scope to estimate "which an open-ended iterative conversation would
> not" — still true, and still why the estimate survives: the conversation is
> upstream of the thing being estimated. It also chose not to hold the curator at
> the keyboard while discovery works — also still true, because the turns that are
> fast are the ones that do no discovery, and the run the curator commits to still
> proceeds behind a handle.
>
> **What the conversation leaves behind is judgments, not just a transcript.** The
> curator's reactions accumulate as affinities across several dimensions — artist,
> movement, era, subject matter, and more as they earn their place — so a later
> conversation opens knowing that Kandinsky landed and Magritte did not. Transcripts
> are kept too, so the affinities can be rebuilt if their derivation changes.
> `data-model.md` owns both, and its "agent conversation history is deliberately not
> modelled" exclusion is amended there rather than contradicted here.
> *(2026-10-01: not built. Affinities are recorded, but no conversation or
> discovery code reads them. `user-scenarios.md` § Tested, the Delaunay request.)*
>
> **The known design risk is the seam.** A commitment that visibly ejects the
> curator from a conversation into a progress bar makes the conversation a wizard
> in costume. Continuity across the handoff is a stated requirement of the
> interface work, not a polish item — `information-architecture.md` owns it.

**2. LLM-assisted discovery, in two phases.** This is the flow with unbounded cost
and runtime, and therefore the one the spend ceiling exists to bound.

> **A work is not an image.** This distinction is the product's central
> requirement, not an implementation detail. *The Persistence of Memory* is one
> **work**; the MoMA page, the Google Arts & Culture scan, the Wikipedia upload and
> the poster shop's JPEG are four **instances** of it. A curator who asks for
> Dalí's most famous works and is handed ten copies of the same painting to
> approve one of has been failed by the product, even though nothing errored.

- **Phase 1 — intent to works.** A cheap, search-capable step resolves the intent
  into a set of *works*: titles and artists, not images. This is where "American
  modernists" or "Dalí's most famous" becomes an enumerable list.

  > **Amended 2026-07-20 from "one cheap call".** A text-only call can only
  > enumerate works the model already knows — and this Vision's first example,
  > "recent award-winning work", is by definition past any model's cutoff. For
  > recency-bound intents, phase 1 must be able to search the web before it can
  > enumerate; "phase 2 verifies phase 1" does not close this gap, because it
  > catches invented titles rather than finding works the model has never seen,
  > and finding works the curator could not have named is this product's stated
  > definition of discovery. Phase-1 cost becomes one call plus a handful of
  > searches — still small, still incurred before the work count exists, so the
  > estimate story below survives unchanged. The search-engine spike
  > (`nonfunctional-requirements.md` § Cost Constraints) already names a
  > recency-bound intent as a comparison case; this amendment makes explicit which
  > phase runs that search.
- **Phase 2 — works to instances.** Each work gets its own search across museum
  APIs and the open web, producing several candidate *image instances*. The system
  ranks them and selects one canonical instance per work, recording why.

Three consequences follow from the split, and each is load-bearing:

- **The cost estimate stops being a guess.** Phase 1 costs a call and at most a
  few searches; phase 2 costs roughly one search per work. So the moment phase 1
  finishes, the work count is known and the phase-2 cost is *computable* rather
  than predicted. The estimate is
  shown against a real list — "your intent resolved to 40 works, resolving images
  will cost about $X" — which is what flow 1's cost-visibility requirement actually
  needs.
- **The work list is the count.** How many candidates a run should produce is not a
  number set in advance. It is the phase-1 list, which the curator can trim before
  paying for phase 2.
- **Phase 2 verifies phase 1.** Models invent plausible artwork titles. A work for
  which no credible instance can be found is evidence the work is not real, and
  that must surface as its own outcome — never be silently dropped from the batch,
  and never be filled with a confident near-match.

**A run may offer the collection's own answer when it cannot confirm the model's.**
Phase 2 verifies phase 1, and a work it cannot confirm stays unresolved — that does
not change, and no image found by any other route may ever be attached to a work
phase 1 named. But a run that ends with nothing to review has told the curator
nothing about a collection that may hold a great deal for their intent, and on
2026-08-04 two real runs ended exactly there: every proposed work unresolved, not
one image to look at, and no way to tell an invented title from a collection that
simply does not hold the work. A run may therefore **additionally** offer works
drawn directly from a wired collection, chosen by filtering that collection rather
than by asking a model to recall it. Every such work is a separate candidate that:

- carries the collection's own title and artist **verbatim**, including an
  attribution that differs from anything that was asked for;
- is marked on every review surface as offered by the collection rather than
  proposed by the model, and is never merged with, or presented as, the work the
  curator asked about;
- is reviewed on a surface that says which query produced it and how many works
  that query matched, so being offered one work out of four hundred reads
  differently from being offered one out of one — **said once where the query's
  works are, not restated on every card**, and reconciled with the bound below so
  the two numbers cannot appear to disagree;
- counts against a per-run bound reported separately from the proposed count,
  because the curator approved a work list of a stated size and this adds to it.

[DECISION: the query and its match count move from each offered work's *rationale*
to the surface that presents that query's works, said once | The why is unchanged
and still binds — a curator must be able to tell one-of-four-hundred from
one-of-one, and nothing here weakens that. What changed is a fact about the
*reading*, learned from a real page: "in its rationale" put a per-**group** fact on
a per-**work** field, so a 19-work Dalí run printed one identical 30-word sentence
twelve times, and the sentence had to be composed before the per-run bound was
applied — leaving "one of 25 works it holds" beside twelve cards, with no view able
to reconcile the two. Saying it once, where the group is, is the only placement
that lets the match count and the bound be stated together. Issue #95; operator's
call, 2026-08-10 | user can veto/override]

**Adjacent, similar and derivative works are welcome — and the third of those is
not a loophole in the rule above.** A print after a painting, a study, a variant:
offered *as itself*, under the collection's own title and attribution, it is a work
a curator may well want, and refusing it would throw away much of what a print room
holds. The same object offered *as* the work the curator named is the confident
near-match this flow forbids, and the canonical-selection rule below names studies
and "after Dalí" specifically. The difference is not the object; it is whose name
it carries.

**What a collection can be asked is narrower than what may be offered, and the gap
is measured rather than assumed.** Adjacency is the requirement; the mechanism is
whatever a collection can actually be made to answer. At the Art Institute, artist
adjacency answers: a token-AND on the artist field, filtered to records carrying an
image above the display floor, returns that artist's wall-usable holdings. Style,
classification and period do not — their keyword fields hold museum-internal
strings that miss on the ordinary spelling ("Color Field" matches nothing, and
"Painting" matches nothing because it is indexed lowercase), and asking by
relevance instead returns *American Gothic* for a Dutch still-life query. So the
first form of this is artist adjacency, and each widening past it is a measurement
before it is a feature.

**An artist the collection spells its own way is a miss, and the repair for it is
bounded by ambiguity rather than by cleverness.** Measured 2026-08-04: the
token-AND requires every token, so `"Wassily Kandinsky"` returns nothing while
the collection holds twenty-four works under `"Vasily Kandinsky"`. The obvious
repair — retry on the surname — is not safe, and this was measured rather than
supposed: `"Martorell"` reaches both Antonio and Bernat, `"Stella"` reaches
Frank, Joseph, Jacques and Claudine. Offering one artist's work under another's
name is the same misattribution this flow already forbids, and here nothing
catches it, because a browse is *expected* to return works nobody named — there
is no identity comparison above it to refuse a near miss.

So the rule is: **when the full name matches nothing, the surname may be retried
only if the collection itself reports that surname reaching exactly one artist.**
The collection is asked how ambiguous the name is instead of being guessed at,
and a surname reaching two artists is refused for the same reason a surname
reaching six is. This recovers the clean case and declines every measured
collision. It does **not** recover a name the collection splits across
attribution qualifiers — `"Titian"` reaches `titian` alongside `circle of
titian`, `follower of titian` and `imitator of titian`, and is therefore
ambiguous by this rule and refused. That loss is accepted deliberately: the
alternative is a maintained vocabulary of qualifier prefixes, which drifts
silently as a collection adds forms, and a silent drift here spends a curator's
attention on a work by the wrong hand.

**A miss is a miss, not an error.** An artist whose name cannot be matched
offers nothing and the run says so, exactly as an artist the collection genuinely
does not hold does — the curator is never told a collection was searched in a
form it could not answer.

**This does not make the product a collection filter**, which the Vision above
distinguishes it from. Phase 1's universe is unchanged: it proposes from all of art
history, and every model-named work still goes through the gate. What is filtered
is the *supplement* — offered after the gate has refused, never before phase 1, and
never as the route by which a named work gets its image. The honest cost is that
the supplement comes from one collection with a measured skew, and that skew is
stated where a collection is wired rather than left for a curator to infer from
results that quietly favour whatever the collection happens to hold.

**Approving the work list is gated by scope, not by policy.** When the resolved
work count is small the run proceeds straight through; when it crosses a
configured threshold it stops and waits. A leisure activity in short sessions
should not demand two review passes for a modest run, and a run that has
interpreted the intent far more broadly than the curator meant should not proceed
unwatched.

> **Amended 2026-07-20** from "gated by cost". The gate stands; its trigger
> changed. Real per-run costs turned out to be $0.16–0.49, so a dollar threshold
> gated on the axis that does not matter. The estimate is still computed and still
> shown — it is what makes phase 2 authorisable — it is simply not what opens the
> gate.

> **Retired 2026-10-07 by the owner** (`ia-proposal.md` § Rulings (2026-10-07),
> ruling 3): *"Just doing the action is the approval."* No run stops for approval
> now; spend is held in view by a monthly budget in the sidebar and a cost tier on
> every spending action. The builder's push-back is recorded there: the gate
> guarded attention as well as money, and if eighty-card To review lists bite, the
> remedy is a bound on works per Ask, not a cost approval. A run stored awaiting
> approval before the change can still be approved or declined.

**Canonical selection trades two axes against each other.** *Confidence* asks
whether this instance is genuinely that work — not a detail crop, a study, a
poster, an "after Dalí", or a photograph of a gallery wall. *Quality* asks about
resolution, colour fidelity, rights, and whether the source is the holding
institution. They conflict: a museum's own page is maximum confidence and may be
lower resolution than a gigapixel scan elsewhere. Which axis dominates depends on
the source class — canonicity is the hard problem for institutional sources, where
many instances of one work exist; confidence is the hard problem for the
contemporary web, where a living artist's piece usually has exactly one image and
the risk is that it is the wrong one.

**3. Review and accept.** The curator reviews one card per *work*, showing the
selected image, the alternates that were found, and why this one was chosen. Only
accepted works enter the catalogue.

The decision bundles two judgements that fail independently — *do I want this
work* and *is this image good enough* — so there are three outcomes, not two:

| Verdict | Meaning |
|---|---|
| **Accept** | Add this work, using this image. |
| **Reject work** | I do not want this work. Do not propose it again. |
| **Reject image** | I want this work; this instance is not good enough. Find a better one. |

The third is the one an accept/reject binary cannot express, and it is not an edge
case — "yes, Persistence of Memory, but not that 900px poster scan" is ordinary.
It also means **suppression has two scopes**: rejecting a work suppresses the work;
rejecting an image suppresses *that image only* and must explicitly not suppress
the work. Getting that backwards silently blacklists a painting the curator asked
to keep.

This is the human-in-the-loop gate. It bounds three things, in ascending order of
how well the argument holds: spend (weakest — the ceiling is $20), taste, and
**content appropriateness** (strongest — see flow 8).

> **Flows 4–6 after 2026-09-30 (`re-architecture.md`).**
> - **Flow 4:** "prepare" splits. The Library prepares a device-independent
>   presentation master, and each Player composes its own mat.
> - **Flow 5:** themes become Programming's **playlists**, optionally smart
>   (rules over facts and household tags).
> - **Flow 6:** "keep the accepted library uploaded to the TV" becomes each
>   Player making its own screen match its wall's manifest, whatever the screen
>   is.
> - **New, under flows 1–2:** a **Watch** repeats flow 2 on a schedule against
>   a standing intent, with a spend cap, and queues matches for flow 3's review by
>   default.

**4. Acquire and prepare.** Fetch at gallery resolution (tiled where the source
requires it), extract and normalise metadata across providers, select a mat
colour, and render the 4K TV image. Largely exists today in `art.py` and
`image_utils.py`. **The e-paper label is not rendered here** — corrected
2026-07-20; label rendering belongs to the display plane, which owns the panel
(see flow 6 and § Platform). Panel geometry in the curation catalogue is the
violation the ratified data-model norm forbids, which is why
`Rendition(kind='label')` was removed.

**5. Organise into themes.** Group accepted works into named themes. Switching the
active theme changes what the TV shows. Themes are the curator's unit of
intention — this is what "per-user preferences" resolved to, and it is a naming
and grouping concept, not an accounts concept.

**6. Display and sync.** Keep the accepted library uploaded to the TV, **rotate
through the active theme's subset from the host**, and drive the label panel from
the resulting callbacks. Partly exists in `tvart.py` — but the rotation mechanism
changes: the TV's native slideshow can only be scoped to a whole category, so
switching themes through it would mean deleting and re-uploading every work.
Host-driven rotation makes a theme switch cost zero TV writes.

**7. Ambient adaptation.** Brightness follows sun position; art mode follows time
of day. Exists today in `local.py`; the auto art-mode logic is currently
commented out.

**8. Drive everything from an agent, over MCP.** Every content-management
operation is available as an MCP tool, at parity with the web UI. The worked
example: point Claude Code at the server and say *"add all of Salvador Dalí's most
famous works."* The same tools back the in-UI agent.

This is a **must-have**, and it is what flipped the product to having external
API consumers. Three consequences that are easy to miss:

- **The gate is that a human saw the artwork — not that a surface was withheld.**
  An earlier draft of this brief said the review gate was "deliberately not
  automatable, by any surface, agent or human", while also promising that *every*
  content-management operation is an MCP tool. Both cannot hold, and the conflict
  was resolved in favour of a sharper reading of what the gate is for.

  The gate's durable justification is **content appropriateness**, not spend.
  Discovery searches the open web, so a bad search can surface work that is
  explicit, disturbing, or simply wrong for a living room — and it would appear
  on a wall in a shared home, seen by household members and guests who have no
  interface with which to object, possibly while the curator is elsewhere. The
  failure is fully reversible but publicly visible while it lasts. Spend alone
  ($20 ceiling, ~$0.13 a run) would not justify the gate; this does.

  What actually prevents that failure is a person **looking at the picture**. So
  accepting is available over MCP, and the requirement that carries the gate is
  that **the reviewing surface must show the image**: candidate listings return
  thumbnails, not just titles and rationales. A curator accepting from a terminal
  on the strength of a title alone is the failure this gate exists to stop, and it
  is a failure the web UI would never have permitted.

- **The blast radius is smaller than "cannot", and the brief should say so.**
  Because an agent holds a verdict tool, a prompt-injected gallery page can in
  principle steer an acceptance. Three things bound it, and none of them is
  "impossible": acceptance is **visible** (it changes the wall), **fully
  reversible** (archive restores), and the curator is **present in the session**
  that issued the request. That is a weaker claim than the one this brief used to
  make, and stating the weaker true claim is the point.

- **Parity is structural, not aspirational.** Both the web UI's own agent and
  external clients such as Claude Code speak MCP; the UI's direct controls call
  HTTP. All of them are thin bindings over one service layer. Two implementations
  of "accept a work" diverge within weeks, invisibly. The norm lives in
  `architecture.md` § Direction (ratified 2026-07-20).

  **The in-UI agent is an MCP client rather than an in-process caller**, decided
  deliberately: either way the agent must be taught a surface, and MCP describes
  itself. More importantly it makes the server the unit of "an art library on a
  system", so one agent can manage several — which promotes multiple libraries
  from an accommodate-only concern toward a design driver. What that does *not*
  imply is routing the UI's own controls through MCP: tool results are shaped for
  a model to read, while a UI wants typed, paginated, partial data. Location
  transparency belongs in the service layer, beneath both surfaces, not in the
  choice of surface.

## Success Criteria

- A curator goes from natural-language intent to artwork on the wall without
  touching the filesystem, editing JSON, or SSHing into the Pi.
- **A discovery run proposes each work exactly once**, with one selected image and
  its alternates available behind it. Being shown the same painting several times
  and asked to pick counts as a failed run even if every instance is individually
  good.
- **A curator never accepts a work without having been shown its image.** The web
  UI enforces the strong form ("a human saw it"). Over MCP the enforceable form is
  weaker — the thumbnail is present in the transcript at the moment of acceptance;
  whether a human looked is a property of how the operator works, not something
  the surface can guarantee (`security-model.md` § Content Appropriateness).
- **The pipeline's resolution rate is a measured number with a floor, not an
  impression.** Partial success stays normal — a run that resolves 34 of 40
  succeeded partially and did not fail. But under every other rule written here, a
  run that resolves *none* of what it proposed is indistinguishable from one
  working correctly, and that is not hypothetical: it is what two runs did on
  2026-08-04 while both suites were green. The floor is therefore a measurement
  over a fixed corpus — the recorded phase-1 proposals in
  `arrt/tests/fixtures/phase_one_proposals.json` — and the authority for the
  current figure is the test that asserts it, never this sentence. It stood at 4 of
  51 when the corpus was first measured against the live provider on 2026-08-04,
  before any of the work aimed at raising it. Any change claiming to improve
  resolution states its own figure against that baseline; a change that does not
  move it says so. Lowering the floor takes the ratification that raising it does.

  > **The asserting test is
  > `arrt/tests/live/test_the_resolution_floor_still_holds.py`**, written the
  > same day this criterion was and deselected by default under `live_museum`,
  > because it needs the network. It was recorded here as *owed* for the few hours
  > before it existed rather than described as live — a criterion whose mechanism
  > is imaginary is worse than one with no mechanism, because it reads as covered,
  > and this repo has twice found a norm naming a test file that had never been
  > created.
  >
  > **It measured 5 of 51 on the day it was written**, one above the baseline
  > above, and the constant it asserts carries its own history so the trend is
  > legible from the one place that cannot go stale.

- Themes are switchable from the web UI and materialise on the TV without a
  redeploy.
- LLM spend stays under the declared monthly ceiling, and hitting the ceiling
  **stops** discovery rather than silently degrading it.
- The display plane keeps showing art when the curation plane is down.
- A failure in the unattended loader is visible **without inspecting the wall** —
  it reaches a log or surface a human actually reads.
- Mat-colour quality is at least as good as the 2024 implementation. This bar is
  subjective; the 41 existing artworks and their hand-tuned mats are the
  regression corpus.

## Scope

### v1

- Verify the Frame TV art API still works on current firmware — **done
  2026-07-19, art mode confirmed working**
- Curation plane and display plane, split as the architecture requires
- Web UI for curation: LLM-assisted discovery, review/accept, themes
- **MCP tool surface covering all content management, at parity with the web UI** —
  on the official `mcp` SDK, with a service layer that both MCP tools and the
  UI's HTTP handlers bind over
- New catalogue built through curation, seeded with the existing corpus as worked
  examples — 41 records in `all.json` describing 40 distinct works, two of them
  the same painting under one URL *(counted 2026-08-01; this said "41 artworks",
  which counted records)*
- Hard monthly LLM spend cap (USD 20) that fails closed
- OpenRouter multi-provider model access, with a separate cheap vision model for
  mat-colour selection
- E-paper label rendering behind a display interface
- **A test suite** *(done 2026-07-27 — one per plane that has code, both declared
  as `test_commands`. This read "none exists today" until 2026-08-01, five days
  after it stopped being true; and read "one suite per plane" until 2026-08-05,
  when a third plane's manifest landed ahead of its first module and made the
  count and the planes stop matching.)*
- Deployment values out of source (`ART_ROOT` first); `token_file` out of git
- **The wall is dark at bedtime and awake in the morning, without a second
  remote** — *promoted out of Later on 2026-08-17, by the operator, after living
  with the wall. The item below read "re-enabling automatic art-mode on/off
  scheduling", which described the 2024 code rather than a need; what promoted it
  was finding out what the need actually is. Sleeping the Apple TV sends HDMI-CEC
  `Standby`, the Frame answers that with **art mode** rather than off, and the
  display plane then does its job — a lit panel and a rotating picture at
  bedtime. The operator's fix today is to walk over and press power on the
  Samsung remote, which is the second remote this product exists to make
  unnecessary. So the deliverable is not a scheduler in the abstract: it is
  **one remote at bedtime**.*

### Accommodate (design for, don't build)

- Multiple household accounts with per-user curation
- Multiple TVs / multiple display planes
- Swapping the e-paper panel or driver without touching curation

> **Amended 2026-09-30.** "Multiple TVs / multiple display planes" and "swapping
> the panel without touching curation" move from *accommodate* to **target**, as
> multiple walls with one Player each and any screen type (`re-architecture.md`).
> Multiple household accounts stays in *accommodate*.

### Later

- ~~Re-enabling automatic art-mode on/off scheduling (commented out in
  `tvart.py`)~~ — **promoted into v1 on 2026-08-17**; see the v1 entry above for
  what the need turned out to be. The `tvart.py` code this pointed at is not the
  design being built: it powered the set on whenever it found it off, held its
  once-a-day guard in a module global that a `Restart=always` daemon clears on
  every restart, and never asked whether somebody was watching. It is a record of
  the shape of the problem, not a starting point.
- Weather-aware brightness (`local.py`'s `weather_adjustments` table is hardcoded
  to `"clear"`)

### Out of scope

| Excluded | Rationale |
|---|---|
| Kubernetes, NATS, multi-pod deployment | Stated directly by the operator. One household, one TV, one curation process — the coherence problems that infrastructure solves do not exist here. |
| 3tears agent memory | Depends on `pgvector`, which forces Postgres. Operator confirmed agents may be stateless across sessions, so this is dropped rather than deferred — and dropping it is what keeps the curation plane infrastructure-free. *(Reopened 2026-11-08, `agents-and-memory.md` ruling 3: Postgres becomes an optional addition that turns on memory; the catalogue stays on SQLite, and a household that adds nothing has what it has today.)* |
| Migrating the existing `all.json` schema | Decided to start over through curation. The 41 records have known defects (identity keyed on source URL, per-device TV state embedded, semi-structured `artist_details`, and `raw/` filenames in three mutually inconsistent conventions) and every work is re-fetchable from its source URL. |
| Public or third-party API consumers | The HTTP surface exists only to back this product's own UI and its display plane. |

> **Amended 2026-09-30.** The server↔Player contract becomes a published,
> versioned contract, because the Player is meant to be an independent product
> that could read any library emitting the manifest format. Its consumers are
> still this product's own Players, and it stays LAN-only. Kubernetes and NATS
> remain out of scope. The server is a single container on the operator's NAS,
> which is the "no heavy infrastructure" constraint honoured.

## Platform

> **Direction changed 2026-09-30, built 2026-10-02.** The server (the Library
> plus Programming) runs as one container on the operator's NAS (x86_64), and
> each wall's Player, Arrt Player in its own repository, runs on its own host
> and pulls from the server over HTTP on the LAN. `architecture.md` § Overview &
> Topology is the platform as built. What follows is the platform until
> 2026-10-02, two planes on one Raspberry Pi, kept as the record of that day.

Two processes, **one machine**.

Host: Raspberry Pi 4 Model B, 8 GB, Raspberry Pi OS Trixie, SD-card boot.

- **Curation plane** — a Python 3.14 FastAPI application under systemd. Owns
  discovery, acquisition, preparation, and the catalogue. Serves the web UI, its
  HTTP API, and the MCP endpoint from one ASGI application.
- **Display plane** — a Python 3.13 systemd daemon (`Restart=always`), driving a
  Samsung Frame TV over LAN websocket and a Waveshare 6" HD e-paper HAT
  (1448x1072, 16-level greyscale) over SPI. Renders the e-paper label.

They share `ART_ROOT` on local disk and communicate through exactly one file — the
theme manifest. The display plane makes no network call to curation. Topology,
channels, and failure modes are in `architecture.md`.

> **Amended 2026-07-20.** This previously read "deployed wherever a long-running
> process is available (desktop, NAS, or a second Pi)". The operator decided both
> planes run on the Pi. Storage was checked and does not force otherwise — 500
> works is roughly 10 GB.

**The split was originally forced by a Python version conflict. It is now a
choice — and it survives as one.**

Every `3tears` package declares `requires-python = ">=3.14"`, while the IT8951
e-paper driver compiles Cython from 2023-era sources and targets 3.13/3.12. An
audit confirmed 3.14 is genuinely required as shipped, but only by **16 mechanical
source sites**, with no third-party dependency imposing a floor above 3.10 — so
the constraint is removable.

That does not merge the planes, because **the display plane does not want 3tears
at all.** It needs `samsungtvws` and the e-paper driver.
Three-tier entities are of no use to it, and the shared-catalogue case that would
justify them is exactly the multi-pod coherence problem ruled out of scope.
(Corrected 2026-09-30: this said it also needs an HTTP client and PIL. It needs
neither — `architecture.md` § Direction carries the plane-isolation rule that
forbids the client, and wave 2's change to it.)

The separation therefore stands on its own merits:

- It matches the data contract recorded in `boundary-patterns.md` § `ART_ROOT` filesystem contract — upstream
  artifacts (`raw/`) are expensive and device-independent; derived artifacts
  (`ready/`, `thumbs/`, `tv-thumbs/`) are cheap and device-specific and must
  never be transported. (`presentation/`, the presentation masters added in
  wave 4b, is derived but specific to no device, and is the one derived class a
  Player receives, by hash; `boundary-patterns.md` records the ruling. `label/` belonged to this list in the 2024 layout; it is
  retired from the prospective contract — labels render on the display plane.
  `tile-cache/` was listed here as upstream until 2026-08-03, when acquisition
  was built and it turned out to be neither: it is transient working space
  holding the tiles of a *partial* download so a retry can resume, removed per
  source as soon as that work holds a complete image. Transporting it would carry
  the debris of an interrupted fetch to another machine. See
  `boundary-patterns.md`.)
- It makes "e-paper behind an interface" a process boundary rather than a
  convention.
- It is what lets the display plane keep working when curation is down — the
  availability asymmetry that matters, since the household experiences only the TV.
  Now a ratified norm (`nonfunctional-requirements.md` § Direction).

> **A rationale withdrawn, 2026-07-20.** This list previously included "it moves
> tiled gigapixel fetching, k-means over LAB pixel arrays, and 4K compositing off a
> Pi 4." Both planes now run on the Pi, so that is false and must not be cited. It
> was weaker than it read anyway: the existing code downsizes to 2048² before the
> colour work, so peak memory is a few hundred MB on an 8 GB machine.
>
> The split survives the change comfortably. Its *cost* was the distributed-systems
> tax, and a shared filesystem removes that; its *benefit* — the wall staying lit
> through a curation restart — matters more on one box, because that restart now
> happens constantly during development.

Relaxing 3tears remains worth doing on *its* merits — a latent portability limit
in a framework the operator maintains, plus two real defects the audit turned up —
but it is no longer a dependency of this product's architecture. See
`.prawduct/artifacts/3tears-integration-findings.md`.
