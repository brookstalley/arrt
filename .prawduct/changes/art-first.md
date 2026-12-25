---
schema: 1
type: feature
scope: art-first
date: 2026-12-24
title: Art first, the app rebuilt around looking at pictures
closes: []
---
The owner's request of 2026-12-23: make the app awesome for people who love art, in discovery, collection and
presentation. `experience-vision.md` says what that means as ten needs and nine rules, and `build-plan-art-first.md`
is the plan. What each screen does is in `information-architecture.md`.

- **Four places and a back room.** Today, Discover, Collection and Walls run across the top, on a phone along the
  bottom. Everything that keeps the machinery running is behind *Manage*, laid out as before.
- **The work sets the room.** A page that opens on a picture takes its colour from that picture's own mat, held or
  not. A picture is never cropped, and stands at its own shape everywhere.
- **Today** opens on one picture a day, says why it was chosen, and offers ways on from it, what came lately and what
  has not been seen for a while. A library with nothing in it opens on eight of two dozen well-known works, which ship
  with the server as names and addresses, so the first page has pictures with Wikidata slow or silent.
- **A reason is one a person would give.** *Same subject* is never a genre or a word as broad as *landscape*, and a
  shared movement is said only where it is true of both. A drawing or a mock-up of a work is never offered as the work.
- **Search** finds a work held by its nationality, movement, subject, medium, colour or decade, and says what matched.
- **Look closely** fills the screen with the largest copy held and zooms into it, by mouse, touch or keyboard.
- **Discover** wanders: pick any picture and go on from it, each step with its reason. Topics are pictures. Ask keeps
  its page.
- **Collection** shows the works hung, at true scale beside a person, by year, by colour, or as a list. *Narrow*
  replaces the filter rail.
- **A work's page** has its wall label, its size beside a person, a private note, its life in the house, what it is
  like among the works held, and where it leads elsewhere.
- **A theme is a show**: a title and words on its own wall, a cover, an order set by dragging or by keys, and *Walk
  through*. The page offers *Hang on…*.
- **New arrivals** (*To review* until now) shows each arrival as a picture to look at, with its scans side by side.
- **Walls** draws each wall as it hangs, lit or dark, in its frame and mat. Hanging is one press, and one press puts
  back what was there.
- **Keep** is one act. A work kept from any page is fetched, and is accepted by itself when its scan is confirmed, large
  enough, and shows the picture that was pressed; any other waits in New arrivals and says why. The page follows it to
  its end, and when the picture is yours it is drawn on one of the household's walls, beside what hangs there now, with
  *Hang it*.
- **A scan is compared with the picture.** One that seems a detail, a photograph of the room or a book's cover says so
  wherever scans are listed, after those that show the whole. None is hidden, and any can be chosen.
- **Nothing is learnt after the hang that could be said before.** A picture too small for a wall is drawn there at its
  own size first, and a theme somebody arranged says when the wall would shuffle it, with *Play in order*.
- **No page waits blank, and Back goes back.** A work or an artist not held opens on the picture that was pressed, while
  Wikidata is asked for the rest. Back returns to the picture that was opened, wherever on the page it hung. What the
  household holds is *your collection* on every page at the front.
- **Facts come with the work.** A work Arrt fetches by itself is filled from the museum's record, then Wikidata, and its
  few words from the museum, then Wikipedia, each with its source. Only empty fields are filled, and a corrected match
  takes its unedited facts with it.

## Consumer note

- **Settings:** none is new, renamed or removed. `WIKIDATA_USER_AGENT` now also covers Wikipedia, which is asked for
  the opening paragraph of a kept work no museum describes, and Wikimedia Commons, for a small copy of the picture of a
  work looked at or kept. Each copy is fetched once and stays in the picture store.
- **Network and cost:** no page and no act added here calls a paid model. Preparing a kept work makes the model calls
  it already made.
- **Addresses:** every old page address still opens. `#collection` is Works; `density=table` opens the list.
- **Catalogue:** new nullable columns for a work's note, the source of its description, a theme's cover and what a Get
  asked to keep, what a scan shows and whether a person chose it, and a table recording which works' facts were looked
  up. Added to an existing file at startup; no migration and no schema generation change; an older release ignores them.
- **Colours are read again.** By colour now files a picture under the vivid colour the eye goes to before a dull one
  covering more. Each held work is read again by itself, on this machine, in the background after the first start.
- **API and MCP:** new reads `GET /api/search`, `GET /api/today`, `/api/today/finds`, `/api/works/{id}/related`,
  `/life`, `/beyond` and `/picture`, and `/api/registry/works/{qid}/beyond` and `/mat`; new write `PUT
  /api/works/{id}/note`, which answers 409 when the note changed since it was read.
  Every scan carries `shows_picture`, and `not_kept_because` has three new values, `another_picture`, `not_compared` and
  `looked_again`. `POST /api/candidates/{id}/verdict` takes an optional `image_id`, the scan to accept the work on.
  A skip in the answer of `POST /api/gets` carries `asked`, `{run_id, work_id, artwork_id}` or null: the work proposed already, the
  search to follow it by, and what it became in the library.
  New tool `art_wander` (its `search` is the same search), with a new `keep` on `art_discovery(action='get')` and
  `cover_work_id` on `art_theme`. The note is on no tool: only the work's page shows it.
- **Player contract:** unchanged. No Player needs an update.
- **Sizes** follow the *label units* setting on every page, so a page that said centimetres may now say inches.
