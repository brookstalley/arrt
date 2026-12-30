# Owner rulings

Dated rulings by the owner, recorded before work proceeds on them. Where an
artifact already carries a ruling inline, that artifact is the home and this
file points to it.

## 2026-12-29: v0.14.0 is released and goes to the NAS, and a bug in Prawduct is reported

With #488 merged, the builder put two numbered asks, each with a recommended yes, and the owner answered "Yes to all":

1. Release this as v0.14.0 and put it on the NAS: yes, both. The question said v0.13.0 can still open the catalogue if we
   need to go back.
   *Done the same day:* PR #489, tag `v0.14.0` on `6bc0e6c3`, and on the NAS. Going back needs
   one step on the catalogue first: `release-plan-v0.14.0.md` § Rollback.
2. Report to Prawduct that a review was recorded as clean before its second reviewer's four findings came in: yes, on the
   terms in the question, that the owner is shown the exact text before anything is sent.
   *Nothing was sent:* brookstalley/prawduct#1404 already
   reports it, open and with a design.

## 2026-12-29: Ask answers where art comes from, arranges the collection, and finds better scans

The owner asked for the chat to handle four things: "where can you get art from"; "find me something like Andy Warhol, it
modern"; "can you make a scene that plays my collection in chronological order / by theme / grouped by school"; and "what
artworks aren't at the best resolution, and can you fix them". The builder put three numbered asks, each with a recommended
answer, and the owner answered "1 yes keep ip to date", "2 yes please do", "3. Yes please":

1. **An arranged show keeps itself up to date**: a work that comes in later takes its place by year or school.
2. **Image upgrades are built, in the small version** the builder recommended: a bigger scan is looked for when somebody
   asks, checked to show the same picture, and the old file is kept so it can be undone. A museum's own scan is taken on the
   curator's press; from any other source the two are compared by the curator first. The question offered "a small version, or
   all of #177" and recommended small; "yes please do" is read as the recommendation. It takes #177 out of its parking of
   2026-10-02 for that much; its scheduler (#178) stays parked.
3. **Up to $2 of OpenRouter credit** to measure these questions on Ask's real model. A ceiling for this work, not a
   standing allowance.

Told to the owner as the builder's own choices, and not objected to: Ask proposes and the curator presses; works with no
recorded school or subject are placed by Ask in that show only, marked as its placing; "it modern" is read as "but
contemporary"; 3tears moves to its current release first.

## 2026-12-28: v0.13.0 is deployed without a Smithsonian key, and pull requests open without asking

The builder put four numbered asks, each with a recommended yes, and the owner answered "Yes to all. Where do I get a
Smithsonian key":

1. Deploy v0.13.0 to the NAS though it has no `SMITHSONIAN_API_KEY`: yes. The Smithsonian source declines until a key is
   set; the question says the owner means to get one.
2. Open the pull request for #478: yes. It names two wrong confirmations left in on purpose ("de Kooning, Elaine" for a
   work by Willem de Kooning, "Raphael Soyer" for one by Raphael), told to the owner in the same message as theirs to
   overrule.
3. Pull requests open without asking from now on: yes. `PR creation` in `project-preferences.md` is `automatic`. Deploys
   and releases are still asked for each time.
4. Dismiss Prawduct's advisory on the size of `.prawduct/project-state.yaml`: yes.

## 2026-12-28: v0.13.0 goes to the NAS, #478 is next, and there is a new Heresay client

With v0.13.0 released, the builder asked two things and the owner answered "Yes to all. And there's a new heresay client
out":

1. Deploy v0.13.0 to the NAS: yes, as it was put to them, which was to check first what the NAS runs and its settings, and
   to stop before changing anything if something is missing.
2. #478 is built next.
3. The refresh of testament's block in `AGENTS.md`, offered in the same message for the next branch, is read as covered by
   "all".
4. The new client is news and not an order; what it means is the ruling of 2026-11-29, that Arrt uses Heresay's current
   client.

## 2026-12-28: the redesign stands, v0.13.0 is released, and contract 1.4.0 is tagged

The builder reported where the work stood and ended with five numbered asks. The owner answered each:

1. Asked whether any of the redesign's changes needed reversing (home is *Today*; the *arr sections sit behind
   *Manage*; "your library" reads "your collection"; search results are not grouped Held and Not held; a work's page
   does not show it matted as on a wall): "all good, these are all improvements". So departures 1, 2, 4, 5 and 6 of
   2026-12-23, below, are the owner's rulings now and no longer wait for a veto.
2. Asked whether the builder may prepare and release v0.13.0, with a deploy to the NAS "a separate yes": "Yes please
   do". It is not permission to deploy. Released the same day by `release-plan-v0.13.0.md`: PR #484 merged into `main`
   (`f32c3b9e`), tag `v0.13.0`, `main` merged back into `develop`.
3. Asked whether to tag `contract-v1.4.0` with it: "yes please do".
4. Asked whether to add Prawduct's missing session-file entry to `.gitignore`: "tes", read as yes.
5. Asked whether to remove the leftover worktrees, five of them records of deleted folders and two old sweeps to be
   checked for unsaved work first: "yes". The two held nothing `develop` lacks, and all seven are gone.

## 2026-12-24: suites may run on cloud machines the pool rents

The owner asked for `fly = true` in `.testament.toml`, so that testament may run a suite on a machine it rents at Fly or
Azure when the queue is long, knowing that the code and test data then run on those providers' machines; and to leave
out any suite where that is not OK, any marked exclusive, and any that needs Chrome, a Mac or host access. The message
named no suite (it read `[suites]`), so the builder applied those tests to all six: `governance`, `curation`, `player`
and `contract` have it; `browser` (Chrome) and `image` (the host) do not. None is left out for its data: everything they
read is in this public repository.

## 2026-12-23: the app is for people who love art; the builder may take chances

Asked by the owner to think about IA and UX and answer three questions (are the goals and user needs documented well
enough, coherent and inspiring; does the app live up to them; how to get there), with this mandate: "Do not block on me.
Be opinionated and just run, and make this app awesome for people who love art. Discovery, collection, presentation. Take
chances! I'll be away a bit so don't wait for my approval, just go. Use 3tears when possible, build when not. Impress
me!"

Read by the builder as permission to depart from earlier rulings on the browser's layout where they stand in the way,
each departure recorded and open to the owner's veto (ruled on 2026-12-28, above). It is not read as permission to spend on model calls, to deploy,
to release, or to change the Player contract. What it departs from:

1. **The browser laid out like the *arr apps** (2026-09-30, "more important to be familiar than to have our own thing").
   The machinery keeps the *arr sections and names, behind one door called *Manage*. The rest of the app is laid out for
   someone looking at art.
2. **No new top-level sections** (2026-10-01, ruling 9 of `ia-proposal.md`) and **home is the library** (ruling 1, where
   the builder had recommended Now Showing). Home is *Today*, and the top level is Today, Discover, Collection and Walls.

3. **Almost nothing moves** (`design-direction.md` § Motion, the builder's own norm). A room's colour, a detail opening
   into its whole and, since 2026-12-24, a picture taking another's place each ease once; nothing else does, and none
   of it under reduced motion.
4. **"Collection" leaves what a person reads** (ruling 2 of 2026-11-19) and **the strings that say "your library" stay as
   they are** (ruling 4 of 2026-11-25), both reversed for the front of the house. This is wider than layout, so it is
   named here on its own. What the household holds is *your collection* in every sentence there, the
   section is *Collection* and its first page *Works* (it was *Artworks*). Behind *Manage*, in the records and to an
   agent it is still the Library; *catalogue* and *playlist* are still never said. The builder's reason: a person who
   loves art has a collection, and the owner's own words for this work were "Discovery, collection, presentation".
   A veto puts back *your library* and *Artworks*, in the client's strings and about ten sentences of the server's.
5. **The work's page shows the work as a wall does, mat and bars** (ruling 7 in `ia-proposal.md`, 2026-10-07). It now
   stands at its own shape in a room of its mat's colour, and is drawn as a wall hangs it where a wall is the subject:
   on Walls, when choosing a wall, and in what a Keep offers.
6. **Search results grouped *Held* and *Not held*, a mark on each** (2026-10-06, `build-plan-search-held-not-held.md`).
   Since 2026-12-24 the results page is one wall of pictures: the work the words name first and large, then the
   household's own, then the world's best known, each saying in words whether it is in your collection. The builder's
   reason: somebody who half remembers a picture was shown a list to read. The dropdown under the search box keeps the
   two groups, headed *In your collection* and *Everywhere else*. A veto puts the headings back on the page.

Where it landed: `.prawduct/artifacts/experience-vision.md` and `.prawduct/artifacts/archive/build-plan-art-first.md`.

## 2026-12-22: the backlog program's seven asks, "Yes to all"

Asked to "address all backlog items that are worth fixing, and close the rest", the builder ended its turns with seven
numbered asks, each with a recommendation where it had one. The owner: "Yes to all". Read as the recommendation of
each:

1. Git tidy: yes. One finished worktree and one merged local branch are removed (`prawduct-hook git-tidy`).
2. `.gitignore` reconcile: go (`prawduct-hook update-gitignore`).
3. Norm health sweep: go, after the backlog's first wave merges, as recommended. It reads and reports.
4. Paid evaluation runs: the builder may spend up to about $6 of OpenRouter credit, once, on the discovery and
   `source_found` measurement (#170, #300; bound $3.09), the mat-model measurement (#170) and the paid drift probes
   (#150). The amount is a ceiling for these runs, not a standing allowance.
5. #396 (edit catalogue fields in the browser) and #424 (moving media in the feed) are closed, not built.
6. #233 (Paris Musées) is closed. This replaces "demote, don't drop" of 2026-10-07 for that source.
7. #236 (Harvard) was put as "needs a key only you can supply", which a yes does not answer: it stays open until a
   key exists. That reading is the builder's.

## 2026-12-14: the palette facet is computed from the image, offline, first

Asked what a palette is and what computes it (computed from the image, labelled by a model, or left off the rail),
with the builder recommending computed from the image in a small fixed vocabulary, the owner: "For palette let's try
the free offline approach first, then see how it does". Read as: a free, deterministic rule over each work's
presentation master, no model call and no spend; how it does on the owner's catalogue is judged after it ships, and a
model-labelled palette stays open if it does badly. The vocabulary and the rule are the builder's, recorded in
`.prawduct/artifacts/archive/build-plan-artist-identity-and-facets.md` Chunk 03.

## 2026-12-14: #252 and #165 are next, built by subagents

Shown a ranked list of server-side UX work, with #252 (new artists stay unlinked until the matcher is hand-run) first
and #165 (the Artworks rail's artist and palette facets are always empty) second, the owner: "1. Yes we have to get
that", "2. Also important", "Let's get those two using subagents". Where it landed:
`.prawduct/artifacts/archive/build-plan-artist-identity-and-facets.md`, whose Goals record the open questions the builder
answered by inference. Palette's vocabulary is asked separately.

## 2026-12-14: #475 is filed, and the small backlog items go in one branch

1. Asked whether to file the clock-skew finding (a Pi with no clock battery sends its first heartbeat stamped with a
   stale time) with the builder recommending the server-side fix, the owner: "yes". Filed as #475. The "yes" was to filing it as the
   server-side item the builder recommended; how the server records receipt, and what the contract says of it, are
   open until #475 is picked up.
2. Shown the backlog's ready items, the owner: "yes let's get all of the small ones in one go". Read as #145, #166 and
   #120 (effort S). #475 is left out because it needs a contract release. Where it landed:
   `.prawduct/artifacts/archive/build-plan-small-backlog-2026-12.md`.

## 2026-12-01: v0.12.2 is released

1. With develop holding Heresay client 0.9.0 (#472) and the ports test's container name (#470), the owner: "please PR
   merge and release". The builder cut it as a patch, v0.12.2, because nothing shipped changes but a dependency, and
   released it by `release-plan-v0.12.2.md`: PR #473 merged into `main`, tag `v0.12.2`, `main` merged back into
   `develop`.
2. Told the release had merged and the deploy was theirs to ask for, the owner: "yes please do deploy when ready". It
   goes by the homelab runbook once `main` is back in `develop`, with `arrt-sources` pinned to v0.12.2 (`597206d2`).

## 2026-11-30: the Art Institute's downloads are fixed first, and the NAS waits for the fix

1. Shown that every full-size download from the Art Institute fails (its image host refuses PNG tiles, and dezoomify-rs
   asks for PNG), and asked "Shall I fix the Art Institute downloads now, and correct #109 and the drift rules with
   them?", with the builder recommending yes, checking the other IIIF hosts first, and a correcting comment on #109, the
   owner: "Yes please fix and correct". Where it landed: `.prawduct/artifacts/build-plan-artic-jpeg-tiles.md`.
2. Asked "Deploy v0.12.0 now, or wait for the fix?", with the builder recommending one deploy as v0.12.1 after it, the
   owner: "Wait for the fix". v0.12.0 is not deployed to the NAS by itself.
3. Mid-build, as the builder was measuring which User-Agents the museum's image host refuses, the owner: "we can also
   use my contact info". Read as: the museum may be given the owner's contact details as Arrt's identification. It lands
   as the deployment's own `ARTIC_USER_AGENT`, sent in the museum's `AIC-User-Agent` header with each tile request, as it
   already is with each API request. The details themselves stay out of this public repository and out of test requests.
4. Told that dezoomify-rs carries that header across a redirect, so a redirect off the museum's image host would give
   another site the contact address, that no tile fetched was redirected, and that a name without a contact is the
   alternative, the owner: "1 yes accepted". Recorded as a residual in `security-model.md`.
5. Asked whether to push and open the pull request into `develop`, the owner: "2 yes or and merge". Read as: push, open
   it, and merge it.
6. Asked three things after that merge, the owner: "Yes to all". They were: (a) open and merge a small pull request that
   lists the Art Institute download probe as intermittent under #110, citing drift run 46502326869; (b) prepare the release
   as v0.12.1, opening its pull request and stopping there; (c) after the release merges, deploy it to the NAS by the
   homelab runbook, once it is confirmed that the NAS has `ARTIC_USER_AGENT` set with the owner's contact address.
7. Shown the release pull request (#468) green and the read-only checks of the NAS, and asked four things, the owner:
   "Yes to all". They were: (a) merge #468, tag v0.12.1 and bring `main` back into `develop`; (b) the address in the NAS's
   `ARTIC_USER_AGENT` is the owner's and the one they want the museum to have, which (6c) made the deploy's condition;
   (c) the deploy includes the newer private plugins (`49bb520` to `3e1b558`); (d) post the finding about the runners'
   regions on #110.
8. Told that the deploy could not run as written, because the private plugins refuse to build on any Arrt but the commit
   their tests pin and the deploy script does not pass the two build arguments they now require, and asked four things,
   the owner: "Yes to,all". They were: (a) edit and merge the two changes, the pin moved to v0.12.1 in the private plugin
   repository and the two arguments passed in the private deployment repository, whose runbook gains a step for the pin;
   (b) once those are merged, deploy by the runbook from its first step, stopping before anything on the NAS changes if
   the image build's own checks fail; (c) whether to limit the server's published port in the same change, which the
   builder recommended keeping out; (d) remove the three leftover review worktrees with the review tool's guarded command.
   (c) is read as agreement with the recommendation: the owner named no address, so the port is unchanged, and the
   builder says so in the reply.
9. Told that v0.12.1 runs on the NAS, and asked three things, the owner: "Yes to all". They were: (a) retry the two Art
   Institute downloads that gave up on 2026-10-13, which sends the museum the owner's contact address (ruling 3);
   (b) push the private deployment repository's record of the deploy, and open this branch's pull request into `develop`
   and merge it when green; (c) the three curation tests testament cannot cache, whose cause is a random value in
   `test_a_real_player.py` (`ArrtContainer.<lambda>`): the builder recommended declaring it expected, having read the code
   first, and saying so if it turned out to be a simple fix.
   How each ended, the same day: (a) both downloads completed; (c) it was a simple fix, so the test names its container
   and nothing was declared in `.testament.toml`, which the 2026-11-29 ruling (a declaration only where the cause is the
   test's subject) asks for.
10. The private plugin repository on testament's pool, the owner: "You can allow arrt-sources on the popl". Done the same
    day, for the container executor alone; its suite then passed there (1,656 tests).
11. Told that its CI still lacked its three settings, and that 10% of its tests cannot be cached, the owner: "Yes to all
    recommendations". They were: (a) copy the two repository variables from this repository, mint a CI key for that
    repository alone with `testament keys new`, store it as the secret unprinted, and rerun the failed job; (b) fix the
    three cache causes testament named there, as separate work with its own review: a draw becomes a fixed value, and
    only a cause that is the test's subject is declared.
    Found after the ruling, the same day: (a)'s key cannot be minted that way. A key never mints keys; the command works
    only on the coordinator's own host, as the break-glass way. Told so, the owner: "I think you can do it from cli. If
    not, ping @testament". It can: `testament login --machine` enrols a machine of that name by a code the owner approves
    in the console, so the key is asked for that way.
    The owner approved its code, and the secret is set. Asked to merge (b)'s branch into that repository's `main` once the
    rerun is green and push it, and to push this branch, open its pull request into `develop` and merge it when green, the
    owner: "Please do merge".
    The rerun's tests passed on the pool and its guard step was red: testament calls the suite of a one-suite report
    `pytest`, and that repository's guard looked for the manifest's name. Asked to merge and push the guard's fix there
    first, and then (b)'s branch once CI is green, the owner: "Yes please to all".

## 2026-11-30: the catalogue's schema is written in one transaction, and two cache declarations stand

1. Told that opening a new catalogue commits its 78 `CREATE` statements one by one (*the figure told was wrong: there
   are 68, and 78 counted the word in comments; corrected 2026-11-30, the ruling unchanged*), which over the last 7 days was 63%
   of the curation suite's test time and 22% of the browser suite's, and asked "Wrap the catalogue's schema in one
   transaction?", with the builder recommending yes on a branch and review of its own because it changes how production
   opens a catalogue, the owner: "Yes". Where it landed:
   `.prawduct/artifacts/build-plan-catalogue-open-one-transaction.md`.
2. Shown the two declarations the builder chose without a ruling in the cache-advice-2 work (the OpenRouter test whose
   subject is a connection a real port refuses, and the probe that reads the machine's clock on purpose) and recommended
   to keep both, the owner: "Yes, agreed". They stand as rulings, with the reasons beside them in the tests.

## 2026-11-30: the hold on testament's cache advisories is lifted, and a browser vouch is asked for

Shown the two open cache advisories (suites `curation` and `browser`), which the session had been holding off on, the
owner: "let's get all of the advisories, and dig deeper into browser to actually free more tests". Then, of testament
vouching for a Playwright-driven browser as it does for git: "That vouch idea is a good one -- if it's not present, can
you ask @testament if there's a way to do that". Read as: clear every cause both advisories name, by a fix where the
cause is not the test's subject and a declaration where it is (the 2026-11-29 rulings below), and ask testament's
session, which was done the same day. Where it landed: `.prawduct/artifacts/build-plan-cache-advice-2.md`.

## 2026-11-30: Arrt's first production send to Heresay is approved (#451)

Heresay's session relayed that the owner had told it "Yes approved" to Arrt's first production send, recorded in
Heresay's rulings for `pd_35`. Asked here to confirm it, the owner: "Yes confirmed". Read as approval of the first
send, and nothing more: it does not skip the plan's steps before it (`build-plan-hearsay-tell.md` § Governance
Checkpoints, "Before the first send"): the branch's review, the PR and merge, a release and a deploy, each asked for,
and the owner reading a real `python -m arrt heresay --show` on the NAS before setting the four `HERESAY_*` variables
in the private deployment config.

## 2026-11-29: a stopped Heresay sender is a trouble in the top bar (#451)

Asked "Should a stopped Heresay sender also raise a warning in the top bar? Right now it shows only in the Status
panel", with the builder recommending leaving it until the first send, the owner: "1 yes". Read as yes to the question:
a sender that has stopped (nothing more is sent until the operator acts) is a trouble the top bar and the System badge
count, linking to Status, not only a sentence in its panel. A sender waiting to try again is not one. Where it landed:
the plan's Goals, 2026-11-29, and `HealthReading.troubles`.

## 2026-11-29: this session lands audit wave 3

Told that wave 3's coordinator session is gone, with Chunk 85 part-done and Chunk 86 not begun, and asked whether this
session takes over landing it, the owner: "Yes to your recommendations, there is no other arrt session". So this
session finishes Chunk 85 through a delegate, merges the Chunk 80 follow-up and Chunk 85, merges `develop` in (the
test-advice work, #456), runs Chunk 86's checks and the cumulative review, and opens and merges the pull request into
`develop` once CI is green and the review is clean. Chunk 81's Q1 part and Chunk 84 (Q3) move to the next plan, as
Chunk 85's brief says, since neither question is answered.
## 2026-11-29: Chunk 04 of the Heresay plan waits for audit Wave 3 (#451)

Asked whether Chunk 04 (the sender, its configuration and the health line) should wait for audit Wave 3 to land in
`develop`, since it edits `config.py` and the settings service Wave 3 rewrites, the owner: "Yes to your recs". So Wave 3
lands in `develop` first; then `develop` is merged into `feat/hearsay-tell`, Chunk 03's wiring is finished, and Chunk 04
is built against Wave 3's settings. Where it landed: the plan's Goals, 2026-11-29.

## 2026-11-29: Wikidata's SPARQL waits for Heresay to keep a request's body (#451)

Asked whether to leave the registry's SPARQL untold until Heresay can keep a request's body with its answer, or to have
the registry GET the queries that fit a URL, the owner: "Yes agree on wait, please make sure heresay has that as a
backlog item". So the registry's SPARQL POSTs stay untold (`arrt.library.heresay.registry.tells`), and Heresay's backlog
holds the request (brookstalley/hearsay#124). Where it landed: the 2026-11-29 lines under Goals in
`.prawduct/artifacts/archive/build-plan-hearsay-tell.md`.

## 2026-11-29: testament's cache advice, two more rulings

Put to the owner after the second round of the test-advice work left two causes:

1. **`build_large_catalogue`** (`arrt/tests/conftest.py`) draws its corpus from a seeded random stream, which earlier
   measurements were made on. Asked whether to freeze it as a data file so its tests can be cached without changing the
   corpus, the owner: "Yes". The corpus is generated once by the current code and committed, and the fixture reads it.
2. **The hypothesis property tests**, whose clock and random reads are hypothesis's own. Asked whether to declare them
   expected rather than run them derandomized, the owner: "Yes". They are declared expected in testament's
   configuration, with the reason beside them, and keep hypothesis's search.

## 2026-11-29: testament's cache advice, four rulings

Put to the owner after the test-advice work (`.prawduct/artifacts/build-plan-test-advice.md`) left four kinds of
cause unfixed. The owner, in their words:

1. **Shuffled walls:** "Tests should find a way to use a deterministic, cacheable approach here. We can accept a slight
   risk that a truly random order will perform differently than a fixed test-only frozen set (or whatever the right
   solution is)." So the suite replaces the shuffle's random source through the owner it already replaces for the
   clock and ids, and a test's shuffled order may differ from the order a deployed wall plays.
2. **The tile-fetch tests that start a stand-in child process:** "We should only test unique capabilities of the
   wrapper and service... if we're testing the same thing 22 times in a row, that's painful. Agree we do need
   integration tests but let's get crisp on what each test is really testing, and not make them heavier or more
   repetitive than they need to be." So each of those tests is held to the one capability it alone checks; a
   capability of the service alone is tested without the child, and the real child stays only where the wrapper and
   the service together are the subject.
3. **The guards' read of the checkout's own git index** (`tests/repository.py`): "Yes declare." It is declared
   expected in testament's configuration.
4. **Causes whose subject is a process** (Playwright's internals, the image suite's docker build, the wheel builds,
   the tests that prove a real command line or client process): "Yes, leave as is and declare." Left as they are, and
   declared expected.

## 2026-11-29: Arrt uses Heresay's current client, and Arrt's names follow the rename (#451)

Hearsay was renamed Heresay on 2026-11-29 as a hard cutover, with no old name kept on
the wire, so `hearsay-client` 0.2.1 can no longer reach production (relayed by
Heresay's coordinating session the same day). Three answers from the owner:

1. **Arrt uses the current Heresay client.** The owner: "replace with 'current
   heresay client'... we can't keep updating rulings for each new version". This
   replaces 2026-11-26 item 5 below. Arrt pins the client by commit, as Heresay asks of
   consumers, and moving the pin to Heresay's newest release needs no new ruling. On
   2026-11-29 that release was `heresay-client` 0.8.0, contract 1.7.
2. **Arrt's own names follow the rename.** The module, the queue, the command and the
   queue's directory under `ART_ROOT` are called Heresay. The owner: "Yes rename".
3. **The move to the current client comes before Chunk 02 (searches).** The owner:
   "Yes do now".

## 2026-11-26: the Art Institute's reader asks for the whole record (#451)

Building Chunk 01, a live read of object 27992 showed that the reader asked the
museum for `fields=id,image_id`, so the record told to Hearsay would be two ids
and a licence block. The advisor recommended asking for the whole record, still
one GET. The owner: "yes agreed on asking for the whole record". Where it
landed: `ArticReader.read` in `arrt/src/arrt/library/sources/artic.py`, and
`build-plan-hearsay-tell.md` § Goals, decisions made mid-build.

## 2026-11-26: what Hearsay takes from Arrt, and for how long (relayed)

Ruled in Hearsay's session, where the owner said "yes to all the recommendations"
of Hearsay's contributor proposal (Hearsay's private `hearsay:docs/decisions/contributors.md`).
Hearsay's session relayed the parts that bind Arrt on 2026-11-26. The owner's own
words are in that file; ask Hearsay's session for a section.

1. **Arrt keeps each body it sends**, and replays them after a production reset of
   Hearsay, until Hearsay's data is kept for good. `build-plan-hearsay-tell.md`'s
   queue keeps sent items for this, with a replay command.
2. **Arrt's judgements wait.** "Record R is, or isn't, work W" waits until a
   product's own statements resolve through curated schemes (Hearsay #47).
3. **What goes is museum records and what discovery learns, and nothing else.** The
   household's intents, rationales, verdicts and taste never go. For searches, the
   owner confirmed the line in their own words the same day, relayed by Hearsay's
   session: "agreed -- query and response are fine. your line is exactly right."
   Arrt tells the query exactly as the museum received it, and the museum's
   response. Why the search was asked is never told.
4. **"Keep only until after the demo" means keep-only.** Hearsay keeps what it is
   told and deletes nothing afterwards.
5. **The client is `hearsay-client` 0.2.1** (`1cc664d1`): 0.2.0 plus `py.typed`, for
   contract 1.1. *Replaced 2026-11-29 (above): Arrt uses the current Heresay client.*

On Hearsay's side: each mapping lists the products whose fetches it reads, approved
with the mapping, and a museum mapping will name `arrt`. Registering a product stays
an operator step.
## 2026-11-25: how Arrt tells Hearsay (#451)

Three recommendations put to the owner while #451's requirements were written, after
Hearsay's session had answered the intake questions (size, Wikidata, readers, the
Art Institute's search). The owner: "yes to all recommendations". As ruled:

1. **One copy point, in the host, and a label per plugin.** The code that loads and
   calls source plugins hands each one an HTTP layer that copies the text documents
   it reads into a queue on disk, and records each search where the host calls the
   plugin. Each plugin declares which of its requests are records and which carry
   Arrt's own query; an unlabelled request is never told. Chosen over a tell written
   into each plugin's fetch code, so a new in-tree plugin is covered by the same
   mechanism. Cost accepted: a third-party plugin that does not use the host's HTTP
   layer is not told.
2. **The queue fills before anything is sent.** Sending stays off until the owner has
   looked at what is queued and turned it on. This is how "the first send takes the
   owner's approval" is met.
3. **No backfill in the first plan.** Arrt kept no museum documents, so Hearsay
   starts with what Arrt fetches from now on. Refetching the Library's records for
   Hearsay is a backlog item of its own.

## 2026-11-25: Arrt contributes to Hearsay's knowledge graph

Asked what Arrt should contribute to Hearsay (the owner's attributed claim store),
the owner: "Yes museum records, as well as any learnings from the agentic discovery
path". As ruled:

1. **Museum records.** The museum documents Arrt fetches become a source Hearsay
   keeps, read into world claims by a mapping per museum that the owner approves.
2. **What discovery learns.** Phase 1's proposed works, phase 2's judgement that a
   museum record is or is not the requested work, and what each provider's search
   returned, told to Hearsay as Arrt's own attributed statements.

**Timing, the same day.** Hearsay's session proposed taking Arrt after its music
demo's current part ships. The owner declined: "we need to start contributing soon,
but the full stack may not accept or process our data until post-demo". So Arrt
starts telling Hearsay what it fetches and judges soon, and Hearsay may only keep it
(no mapping, no art vocabulary) until after the demo. The intake shape is still
Hearsay's to name, and anything leaving the machine still takes the owner's approval.
## 2026-11-25: contract-v1.3.0 may be cut during wave 3

Asked once the Player's wave-3 phases 1 to 3 were integrated, because the Player plan's
Chunks 07 and 08 move its pin to 1.3.0 and wait for the tag, and the plan has the owner approve
a contract tag (it cites a 2026-11-13 ruling for that, which this file's 2026-11-13 entry does not
state; asked either way). The advisor recommended cutting `contract-v1.3.0` on the server's
`fix/audit-wave-3` head once Chunks 72, 88 and 89 are merged, after confirming nothing has
changed `contract/` since Chunk 87. The owner: "yes please on your recommendations". As ruled:
the advisor cuts and pushes that tag on that head under that condition, and
`build-plan-audit-wave-3.md`'s Chunk 82 freezes 1.3.0 from it. The tag sits on a commit of the
integration branch, which a true merge into `develop` keeps in its history.

## 2026-11-25: five answers while wave 3 was being integrated

Seven questions stood at the end of the reports while `build-plan-audit-wave-3.md` was being
integrated, five of them with the advisor's recommendation. The owner: "yes to all
recommendations". The two without one stay open: whether the Player's once-a-minute status
poll keeps a sleeping television's network awake or shows anything (to be seen at a set), and
the two wave-2 questions (whether to amend the four norm texts, and which household settings
are set where; that plan's Chunks 81 and 84). As ruled:

1. **Contract 1.3.0's two narrowings are ratified as bounded exceptions to "a minor
   version only adds".** A Player's report (the client heartbeat) names at most 32 outputs
   and at most 32 label outputs, and a feed that lists the same staging entry twice is
   refused, where 1.2.0 accepted both. *(Corrected 2026-11-29: this first put the cap on a
   feed; the contract and the code put it on the report, `MAX_OUTPUTS_PER_REPORT`.)*
   The home is `player-contract.md` § Releases; the tag waits for nothing else from the
   owner.
2. **Before any Player deploy, the costs of "remove only what it recorded uploading" are
   accepted.** Pictures an older Player uploaded without recording them stay on the
   television until a person deletes them. Rolling back to the Player release before
   schema 5 brings back that release's sweep, which clears the household's own pictures,
   so **a Player rollback across that release needs the owner's say-so each time**.
   Recorded in Arrt Player's `owner-rulings.md` under the same date, which is its home.
3. **MCP keeps "run" in its names; every sentence a person reads says "Get".** `run_id`,
   `list_runs` and the action names stay, because changing them would break every MCP
   client a second time; a sentence the server writes that reaches a screen, or a refusal
   an agent relays to a person, says "Get".
4. **The strings that say "your library" stay as they are.** About thirty sentences say
   "your library" or "In your library" in lower case; they are not capitalised.
   *(Departed from on 2026-12-24, open to the owner's veto: item 4 of the 2026-12-23
   entry. They say *your collection*.)*
5. **The delegate-verification norm keeps "runs all five".** There are six suites; the
   sixth, `image`, runs only on a run signed with the owner's secret, which neither CI nor
   a delegate's run holds. `project-preferences.md` `## Workflow`, `Delegate verification`,
   is unchanged.

## 2026-11-20: six answers while part 2b was finishing

Six questions stood, each with the advisor's recommendation, at the end of every report
while part 2b (`build-plan-audit-wave-2b.md`) was being integrated. The owner: "Yes to all
recommendations, you can do the grant". As ruled:

1. **This project may use the pool's host executor, and the advisor may grant it.** Asked so
   that the server image's test stage can run on the pool, outside a container, at no cost
   in GitHub's minutes. Granted the same day: the pool's allowlist now gives this project
   the container and the host executors. What it permits is this repository's tests
   running image builds directly on a runner. Built in that plan as Chunk 65; until it
   lands, the image's test stage is still first met at a pull request into `main`.
2. **A wall may keep its first picture up to one interval longer when a neighbour is
   refused.** The schedule fix lines a republished wall up with the wall built just
   before it; when a same-pace neighbour is refused, the wall acted on is built against
   that neighbour's published schedule. Accepted as built.
3. **One scratch pull request, once, at the end of part 2b**, to see the reworked CI
   fallback run on GitHub's runner. It is closed unmerged. This is the one exception the
   same day's ruling on CI's minutes allows itself here.
4. **MCP keeps the new tool `art_spend`.** It adds one entry to every client's tool
   listing; the Spend history is not discovery, and `art_discovery`'s description was at
   the client's limit.
5. **The periodic reconcile of feeds may make an act wait, once per half hour, until its
   lookups are batched.** Measured in-process on one machine with nothing to fix: about
   0.4 s at 2,000 works and 1.1 to 2.5 s at 5,000, the store's lock held throughout,
   and longer on the deployment's slower machine. Batching the lookups is a third part's.
6. **The delegate-verification policy's count is corrected.** `project-preferences.md`
   `## Workflow`, `Delegate verification`, said a change to `contract/` "runs all four"
   suites; there are five since the real-Player suite. The norm's text now says five.
   This is a count brought up to date, and changes nothing else the policy says.

## 2026-11-20: an agent may post its measurements on the issue it is working

A build delegate working a flaky test (#442) posted what it had measured as a comment on
that issue, unasked. The advisor asked whether that is wanted, recommending "allowing it
for measurements on an issue the chunk is working, and nothing else". The owner: "Yes to
2". As ruled: an agent may comment on a GitHub issue when the issue is the one its own
work is settling and the comment is what it measured or established (what was run, what
was seen, what was ruled out). It opens, closes, labels and edits no issue on its own,
comments on no other issue, and writes nothing there that this public repository's rule
keeps out of a tracked file (no network address, hostname or username) and no attribution
line. Closing an issue stays the merge's act.

## 2026-11-20: a hang can be started from Walls; hanging for a duration waits

Asked while part 2b was being built (question 2 of the wave's decisions: hanging for a
duration, and a wall-side way to hang chosen works). The advisor recommended yes to starting
a hang from the Walls screen, "it's where you look when deciding what a wall shows", and
deferring durations "until you've used the rest". The owner: "Yes to your recommendations".
As ruled:

1. **Walls gains a way to hang chosen works on a wall.** A wall's *Hanging* picker, which
   today offers only themes, also offers choosing works: it opens Artworks selecting for
   that wall, and the selection's *Hang…* (built in `build-plan-audit-wave-2b.md`'s Chunk
   34) hangs them there. Built in this plan as Chunk 57.
2. **Hanging for a duration is not built now.** A hang still lasts until it is changed. It
   is a persisted format (what "before" is when two hangs overlap, what a delete does to
   it), so when it is built it is designed from its consumers' questions in a plan of its
   own. `user-scenarios.md`'s scenario of a day or two outside the household's taste stays
   unmet until then, and the records say so.

## 2026-11-20: CI is kept small, tests run on the pool first, and CI makes no paid call

Asked while part 2b was being built (which pool runners may run this repository, and what
ceiling the CI's model key should have). The owner: "All runners are fine. We should
minimize CI and prioritize local tests. We are almost out of ci minutes. The pool has six
runners, not one. Ci should not make paid calls". As ruled:

1. **Every runner of the pool may run this repository's tests.** The advisor's question
   assumed one runner; the pool has six.
2. **CI is kept small, and tests run from the machine doing the work come first.** A pull
   request's evidence is the pool run made before it is opened (`testament run`, `AGENTS.md`
   § Running tests); CI confirms that run, it is not where a change is first tested.
   GitHub's runner minutes are nearly spent, so nothing adds work to GitHub's runners, and
   work that runs there today is moved to the pool or to pull requests into `main` where it
   can be. This sharpens the 2026-11-18 ruling below (no heavy builds on GitHub's runners);
   it does not withdraw ruling 4 of 2026-11-19 (an outage must not block a merge): the
   fallback stays, and costs minutes only while the pool cannot answer.
3. **CI makes no paid call.** No workflow holds a model key or reaches a paid service;
   probes and evaluations that cost money are run by hand (`live_api`, `llm_eval`). That
   answers the standing question on the drift probes that need a key (#150): they are not
   CI's.

What it changes in `build-plan-audit-wave-2b.md`: the real-Player suite (Chunk 29) runs on
the pool and the fallback leaves it out by name; a chunk added the same day (56) takes the
image's test stage off GitHub's runner for ordinary pull requests.

## 2026-11-19: during wave 2 of the audit fixes, two rulings

Asked while part 2a's pull request (#446) was in its checks. The owner: "The testament
endpoints are public knowledge, not secrets. Other than that, yes to recommendations".

1. **The test pool's endpoints are public, not secrets.** The advisor had recommended
   turning the workflow's console and coordinator addresses from repository variables
   into secrets, because they print in the public Actions log of every run. Declined:
   they are public knowledge. They stay variables, and their appearing in a workflow log
   is not an exposure. This does not widen the repository's own rule: tracked files still
   carry no network address, hostname or username (`CLAUDE.md`, the hygiene guard).
2. **Arrt Player removes from a television only the pictures it recorded uploading**, in
   a later wave. Today it clears every uploaded picture it cannot account for on a set
   (`arrt-player`'s `security-model.md` § What it does to the television), so a Frame
   address that points at another television clears that set's uploads, the household's
   own included. Now that the Player's store records which set its bindings were made on,
   it can keep a record of its own uploads per set and leave everything else alone. Not
   built in wave 2, which ships the recorded behaviour unchanged; it goes in the next
   Arrt Player plan, with what replaces the orphan sweep's job of cleaning up after a
   failed upload. Recorded here because the question was asked in this repository's
   session; the Player's own rulings file takes a pointer when that plan is cut.

## 2026-11-19: after wave 1 of the audit fixes, ten rulings

Asked at the end of wave 1 (`build-plan-audit-wave-1.md`, merged as #445), each with
the advisor's recommendation. The owner: "Yes to all of your recommendations except
the root ownership in number 7", and a qualification on number 8. As ruled:

1. **Theme, not playlist, wherever a person reads.** The contract's `playlist`
   field keeps its name until the contract's next breaking version.
2. **The household's holdings are the Library; the screen is Artworks.** The other
   names (collection, catalogue) leave what a person reads. *(Departed from on
   2026-12-23, open to the owner's veto: item 4 of that day's entry.)*
3. **The MCP surface may break, once.** `work_id` becomes `artwork_id` in wall
   outputs and the acts on a wall are gathered into one tool, in one release,
   announced in the change record.
4. **CI is required to merge on `develop` and `main`, in all three repositories,
   once the pool has a fallback.** The fallback comes first: an outage of the pool
   must not block every merge.
5. **The API-drift alarm's blocked probes are marked known-blocked**, so a real
   drift shows again. They are not each investigated by hand.
6. **Five calls made in wave 1 are confirmed:** "copy for the walls" is the
   household's word for the presentation master; Select stands last on a list
   screen's toolbar, on the right; the `.local` name the Player's settings page and
   its tests use is an example, not a real host; a guesser with
   two addresses can hold a device that has never signed in out of a Player's
   settings page for as long as the guessing continues; a "database is locked"
   error pauses the acquisition queue and is not counted against the work.
7. **Not now: the Player's code owned by root with `ProtectSystem=strict`.**
   "That's just too heavy for right now. We may do that eventually, but not yet."
   mpv goes on running as the service account, able to read its settings; the
   sandboxing wave 1 added stands as it is.
8. **One label panel per Player is the recorded limit for now, and nothing may be
   designed that closes off several.** "I'm fine recording one label panel per
   player right now, but we shouldn't design anything that precludes having
   multiple labels, just as we don't prevent having multiple displays per player.
   In the future, there may be players that only do labels and might have multiple.
   We don't have to build that right now, but let's make sure we aren't closing off
   that path." So: a label is an output a Player has zero or more of, as a display
   is; a Player with labels and no display is a shape the contract, the server's
   records and the Player's configuration must be able to describe; what is built
   today may assume one.

9. **A Library/Programming split is not a requirement now.** Asked how media would
   be authorised after such a split (the contract promises a Player would not
   change; media is authorised by Programming's client tokens today), the owner:
   "Let's not worry about library and programming split. Right now, it's not a
   requirement." So the store split (`re-architecture.md` § Seam 1, rule 3; #216)
   has no wave and is not built toward; the seam rules already built and guarded
   (one-way imports through the facade, events after commit, reconciliation at
   start, the count of foreign keys crossing the seam) stand as they are, because
   they cost nothing to keep; and a sentence that promises what a split would or
   would not require of a Player describes a future nobody is building.
10. **WAL mode for the catalogue is the builder's judgement.** "For WAL, please use
    your judgment." The judgement, the coordinator's and not the owner's: stay on
    the rollback journal for now (`build-plan-audit-wave-2.md` records it and what
    would reopen it).

Earlier the same day, at the audit's close: the provider keys are temporary and
are not rotated ("don't sweat the keys"); the commits in public history that carry
private addresses are left alone for now ("leave commits alone, later we can get
that").

## 2026-11-18: CI runs on testament's pool, and no heavy builds on GitHub's runners

The owner, asked whether CI does too much: "please also check that we're not doing
too much in ci -- we should be using testament where possible and not doing heavy
builds. we keep running out of github actions minutes. I can get you a testament ci
token if we don't have one alread". They then created the CI key `arrt-ci-github`;
it is the `TESTAMENT_KEY` secret, and its coordinator the `TESTAMENT_COORDINATOR`
variable. This supersedes the 2026-10-06 ruling that sharded the browser suite
across four Actions jobs, and `build-plan-server-image.md`'s decision to build the
image on every pull request. Where it landed: `build-plan-ci-on-testament.md`.

## 2026-11-18: agentic patterns, four recommendations and a stopgap for #217

The advisor proposed four changes to how agents build here and a stopgap for the
stalled accessibility transition. The owner replied "yes to all recommendations":

1. Record the delegation policy in `project-preferences.md` § Workflow
   (`Delegation`, `Delegate verification`). It includes the two lessons of the
   #435/#374 cycle: plan deliverables are full repo-relative paths checked before
   dispatch, and a delegate returns proof that each new check fails on the unfixed
   code.
2. Turn the "a check that cannot fail" lesson into that required evidence, then
   compact `.claude/rules/learnings/core.md`, where it appears as several rules.
3. File the unfiled flaky browser tests and fix #432.
4. Move test-suite detail out of `CLAUDE.md` into `docs/testing.md`.
5. Record a stopgap, bounded at 60 days, on `accessibility-spec.md`'s
   in-transition norm, whose tracking item #217 has not moved since 2026-10-05.

Added by the owner the same day, mid-build: "for delegation please also capture
that subagents must never run heavy integration tests -- they run feature tests, and
the cooridnating agent or a dedicated integration subagent mainatin an integration
branch and are smart about testing proportionally". It is in `Delegate verification`.

Where each landed: `build-plan-agentic-patterns.md`.

## 2026-11-13: heartbeat minor 5, `capabilities.media` (#424, contract-v1.1.0)

The owner confirmed all four decisions
`archive/build-plan-player-media-capability.md` § Goals marked as inferred ("yes confirmed on all"):

1. The frame limit, `video_max_frame`, is in.
2. The manifest half is deferred: no `duration_s` in this minor.
3. Capabilities without `media` are read as `kinds: ["image"]`.
4. A reader ignores a kind name it does not know.

**How a clip compares to `video_max_frame`:** "We should assume walls are either
portrait or landscape, but NOT that a particular wall can rotate. So I think we
have to size based on a wall setting." The advisor's recommendation, a
rotation-tolerant comparison, was put to the owner again with its consequence
for a portrait wall stated, as two options: (A) the limit is reported as the
screen is hung and compared side by side, or (B) the limit is a decode limit,
compared long side to long side and short side to short side, and whether a
portrait or landscape clip belongs on a wall is the wall's shape range
(`data-model.md` § The wall's shapes). The owner chose **B** ("yeah B"), the
same day. `player-contract.md` § The heartbeat, minor 5 states it.

The owner approved pushing `contract-v1.1.0` once that sentence is merged, a
release, and its deploy to the NAS.
