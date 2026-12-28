---
artifact: build-plan
version: 1
scope: second-walk
branch: feature/second-walk
partition: three builders in worktrees; 02 and 03 share no file and start at once; 01 starts when art-first's review fixes have landed, because it changes the same files; the coordinator integrates, runs the whole suites and the review
depends_on:
  - artifact: experience-vision
  - artifact: information-architecture
  - artifact: build-plan-art-first
governed_by:
  - artifact: information-architecture
    dispositions:
      - "§ Direction, the machinery behind *Manage* and the rest laid out for someone looking at art → conforms: search, Today and Walls change within their places; no section, page or setting is added"
      - "§ Direction, navigation is a link and an act is a button → conforms: a picture's name is a link to its page; *Keep*, *Hang…* and *Keep it anyway* are buttons"
  - artifact: design-direction
    dispositions:
      - "§ Direction, token values live in the stylesheet → conforms: no colour is added outside the token blocks"
  - artifact: accessibility-spec
    dispositions:
      - "norm 2 (WCAG 2.1 AA on the browser; colour never the sole carrier of state) → conforms: what became of a Keep, a doubted picture and a wall no Player shows are each said in words"
  - artifact: architecture
    dispositions:
      - "§ Direction, operation logic lives only in the service layer → conforms: which kept works are searched for again, and when, is decided in `DiscoveryService`; the scheduler, the runner and the routes ask it"
      - "§ Direction, the manifest is the only channel to a display → inapplicable: no feed or Player contract changes"
  - artifact: data-model
    dispositions:
      - "§ Direction, a picture Arrt fetches is kept under `ART_ROOT/pictures/` → conforms: the pictures compared are the kept previews; the columns added hold no address of a file"
  - artifact: nonfunctional-requirements
    dispositions:
      - "§ Direction, spend ceilings are the provider's → inapplicable: nothing here calls a paid model"
  - artifact: security-model
    dispositions:
      - "§ Direction, text from outside reaches the page as text → conforms: the search wall and the Ways in write a registry's words through the same element builders"
last_validated: null
lifecycle: completed
archived: 2026-12-28
released_in: v0.13.0
maintained: false
---

> **Archived — no longer maintained.** This plan records what was built, not what will be. Do not edit it to reflect later changes; write those where they are true.

# Build Plan — What the second walk found

## Goals

The owner's goal of 2026-12-23 stands (`owner-rulings.md`): an app that is awesome for people who love art. On
2026-12-24 somebody who had read none of the plans walked the app as built by `art-first`, from an empty library and
from a household's, and pressed *Keep* on 34 pictures. 26 became theirs, and 25 of those were the right picture, whole.
The artist's page, a page taking its picture's colour, and seeing a picture on the wall before hanging it worked best and
stay as they are. **Both journeys ended badly, and some of what the app said was not true.** That is what this fixes.

**Out of scope:** the Player contract; any paid model call; deploying or releasing; a new section or setting.

## Chunks

### Chunk 01: what became of a Keep is told truly

- **A copy that was found is never called not found.** Where the best copy that shows the picture is only too small, that
  is what is said, with its size, whatever else could not be asked; and *Keep it anyway* takes it, since the person can
  see it. `[DECISION: found but small outranks a museum that could not be asked | the person can act on the first today]`
- **A busy museum is named, and what happens next is said.** A sentence that promises another try is written only where
  something makes that try.
- **"May show only part of it" is said only of a scan that may.** The words for a scan that seems another picture cover a
  person standing before it as well as a detail.
- **A Keep pressed is a Keep remembered.** Discover says how an earlier Keep went, after a reload and on a later visit, as
  the work's own page does. The button answers under the finger, before the server has.
- **A work just kept in Discover offers *Hang…*** as every other work of yours there does.
- **New arrivals shows the picture that was pressed** where no copy of it came, says that none did, and puts those after
  the arrivals there is something to look at.

- **What the review of the comparison left** (rev-20261224T153022Z and rev-20261224T164447Z). A recorded size does not
  condemn a scan while the picture it should be checked against is named and could not be fetched: nothing is said of the
  scan until it can be. And a sculpture's size is not checked against the shape of its photograph where its label is
  filled or its page drawn, as it already is not where scans are compared: a true size is left off a label today.

### Chunk 02: the first minute, and the wall

- **A hung picture is on its wall.** Walls draws a wall as it would hang whether or not a Player shows it, and says
  beside it that none does yet. `[DECISION: the drawing is what the wall holds, and the Player is a line under it | an
  empty box after *Hang it* reads as a failure]`
- **What a Player is is said once, where a wall lacks one**, in a sentence or two with the way to add one; a list with
  nothing in it to choose is not offered.
- **Pictures are on the first screen.** In an empty library whole pictures stand above the fold at 1440 by 900 and at
  390 by 844, and the words give way to them.
- **Keeping the first picture does not take the rest away.** Today goes on offering the first edition's others until
  the library has enough of its own to go on, and never fewer than it did the visit before for want of a reason.
- **One picture stands for one way in.** Discover's *Ways in* never shows a picture twice; a way with none of its own says
  its name.
- Small: on a phone, what *Hang* answered is not under the bar; the hanging sheet opens on the wall and its focus ring is
  whole; one work hung alone is called that; a work that came today came *today*.

### Chunk 03: search is pictures, and a picture is of the work it names

- **The one everybody means comes first.** A search by title or artist puts an exact title and the best known before a
  parody that contains the words.
- **Search is a wall of pictures**, large enough to know one by, each with *Keep*, yours first; not rows with badges.
- **A picture that is not the work is not offered as the work.** Where the recorded size and the picture's shape
  disagree, or the file says it is a mural, a street copy or a photograph of the artist and the work is not one, the work
  is left out of what Today and Discover offer, and its own page says that the picture may not be the work itself.
  Measured on real records before the rule is set, honest works lost included, as art-first's rules were.
- **A date does not go missing on the way in**, and an item number never stands as a subject.

## Done when

Each new test was seen red. The whole suites pass on the integrated branch, the review at the merge boundary has nothing
blocking, and the coordinator has looked at each changed screen at both sizes. The pull request goes into `develop` after
`art-first`'s.
