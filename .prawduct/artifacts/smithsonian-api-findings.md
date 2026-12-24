# Smithsonian Open Access API Findings

Captured 2026-12-23 (UTC) by probing the Smithsonian's Open Access API before
writing the `smithsonian` source plugin
(`arrt/src/arrt/library/sources/smithsonian.py`). Twelve requests were made, each
listed below, with api.data.gov's public `DEMO_KEY` and an agent string naming the
tool and this repository, at least two seconds apart per host. Everything below is
**measured** unless a line says **inferred**. The durable form is
`arrt/tests/live/test_smithsonian_shapes_are_still_real.py` (`live_museum`, with
`DEMO_KEY`), and the recorded answers the unit suite reads are
`arrt/tests/fixtures/smithsonian/`.

## The requests

| # | When (UTC) | Host | Asked | Status | What the code relies on |
|---|---|---|---|---|---|
| 1 | 01:30:41 | api.si.edu | `search?q="Among the Sierra Nevada" AND unit_code:SAAM&rows=10`, key in `X-Api-Key` | 200 | the key is taken in a header; a quoted title and a unit restrict the search; the row shape |
| 2 | 01:31:08 | api.si.edu | `search?q=Eakins AND unit_code:(HMSG OR FSG) AND online_media_type:Images&rows=5` | 200 | units grouped with `OR` in parentheses; `Artist` and `Formerly attributed to` credits; a 1,024-pixel image among large ones |
| 3 | 01:31:22 | ids.si.edu | `deliveryService?id=SAAM-1977.107.1_2`, `Range: bytes=0-262143` | 206 | the delivery service answers in place, honouring `Range`, at 2999 x 1799 |
| 4 | 01:31:25 | ids.si.edu | `download?id=SAAM-1977.107.1_2.jpg`, ranged | 307 | the High-resolution JPEG redirects to the open-access bucket |
| 5 | 01:31:28 | ids.si.edu | `deliveryService?id=HMSG-83.96-000001`, ranged | 200 | the delivery service may ignore `Range`; it serves 4000 x 2421 of an 8232 x 4982 original |
| 6 | 01:31:48 | ids.si.edu | `download?id=HMSG-83.96-000001.jpg`, ranged | 307 | the redirect's `Location` is `smithsonian-open-access.s3-us-west-2.amazonaws.com/media/<unit>/<idsId>.jpg` |
| 7 | 01:31:54 | smithsonian-open-access.s3-us-west-2.amazonaws.com | `media/hmsg/HMSG-83.96-000001.jpg`, ranged | 206 | the original is 8232 x 4982 (49,682,416 bytes), as the record's High-resolution JPEG states; its frame sits at byte 33,941 |
| 8 | 01:32:28 | api.si.edu | `search?q=Winslow Homer AND unit_code:CHNDM AND online_media_type:Images&rows=10` | 200 | Cooper Hewitt's `object_type` (`Drawings`, `Prints`); `After`, `Engraver` and `Publisher` credits |
| 9 | 01:32:54 | api.si.edu | `search?q=Bierstadt AND online_media_type:Images&rows=10`, no unit | 200 | a search without a unit answers non-art units (NMAH, NMNHBOTANY), some with no media at all; NPG's `Sitter` credit |
| 10 | 01:33:08 | api.si.edu | `search?q="Cape Cod Morning" AND unit_code:SAAM&rows=10` | 200 | an empty answer: `rowCount: 0`, `rows: []`, `message: "no results found"` |
| 11 | 01:33:20 | api.si.edu | `content/edanmdm:hmsg_83.96` | 200 | one record by its `url`, in the shape of a search row |
| 12 | 01:33:23 | api.si.edu | `content/saam_1977.107.1` (the record id alone) | 404 | the content route needs the `edanmdm:` prefix; its not-found answer |

## Access

- Base: `https://api.si.edu/openaccess/api/v1.0/`. An api.data.gov key is needed;
  **`X-Api-Key` carries it** (request 1). The key was never sent in the query, so
  whether `api_key=` is also taken is not measured, and the plugin never sends one
  there: Heresay is told a request's address whole.
- `DEMO_KEY` answered with `x-ratelimit-limit: 10` and a remaining count that fell
  by one per API request (9 after the first, 3 after the twelfth); the image hosts
  are not counted against it. The window is **inferred** to be an hour from
  api.data.gov's documentation. So a probe with `DEMO_KEY` asks the API at most a
  handful of times.
- What the API answers without a key was not measured (**inferred**: api.data.gov
  refuses it), so the plugin declines without `SMITHSONIAN_API_KEY` rather than ask.

## The search

- `GET search?q=<query>&rows=<n>`. The query takes a quoted phrase, `AND`, and
  `unit_code:` and `online_media_type:` fields, with units grouped as
  `unit_code:(HMSG OR FSG)` (requests 1, 2). The plugin's query,
  `"<title>" AND <the artist's last word> AND unit_code:(SAAM OR NPG OR HMSG OR FSG OR CHNDM) AND online_media_type:Images`,
  combines those pieces; that combination as a whole was inferred, and the live
  check below measured it, by finding one named SAAM work.
- Answer: `{"status": 200, "responseCode": 1, "response": {"rows": [...], "rowCount": n, "message": "content found"}}`.
  None: `rowCount: 0`, `rows: []`, `"no results found"` (request 10). *Cape Cod
  Morning*, in copyright at SAAM, is not in the open-access answer at all; that
  in-copyright records are absent rather than imageless is **inferred** from that
  one answer.
- A search with no unit answers objects of every unit, NMAH's and botany's among
  them (request 9), so the unit is part of every search and is checked again on
  each row.

## A row, and a record

A search row and a `content/<url>` record share one shape (requests 1, 11):

- `url` is `edanmdm:<record_ID>`, `unitCode` the unit, `title` the title.
- `content.descriptiveNonRepeating.record_ID` is `<unit prefix>_<number>`
  (`saam_1977.107.1`, `hmsg_83.96`, `npg_NPG.76.106`, `chndm_1912-12-180`).
  `record_link` is the unit's own page (`americanart.si.edu/...`,
  `hirshhorn.si.edu/...`, `npg.si.edu/object/npg_NPG.76.106`,
  `collection.cooperhewitt.org/...`), never read.
- `content.freetext.name[]` is each credit as `{label, content}`, the content the
  name followed by a comma and the unit's own note: `Albert Bierstadt, born
  Solingen, Germany 1830-died New York City 1902`, `Thomas Eakins, American, b.
  Philadelphia, Pennsylvania, 1844–1916`, `Napoleon Sarony, 9 Mar 1821 - 9 Nov
  1896`. Labels seen in the art units: `Artist`, `Formerly attributed to`,
  `After`, `Engraver`, `Publisher`, `Sitter`. `indexedStructured.name` gives the
  same people surname first (`Eakins, Thomas Cowperthwait`), with no role.
- `content.indexedStructured.object_type` names the kind: `Paintings`,
  `Photographs`, `Drawings`, `Prints`. Cooper Hewitt's are among
  `Drawings`, `Prints`, `Figures (representations)`, `Seascapes`. `Posters` was
  not seen and is **inferred** to be the poster's word.
- `content.descriptiveNonRepeating.online_media.media[]`: each image with `type:
  "Images"`, `usage.access` (`CC0` on every one seen), `idsId`, a stated
  `width`/`height`, `content` and `thumbnail` (the same `deliveryService` URL),
  and `resources[]`: `High-resolution JPEG` (`download?id=<idsId>.jpg`, with
  `width`, `height`), often `High-resolution TIFF`, `Screen Image`,
  `Thumbnail Image`. A non-art unit's record may carry no `online_media` at all.
- **The media's own `width`/`height` is not what is served.** *Among the Sierra
  Nevada* states 10240 x 6142 with `maxsize: 3000`, and its High-resolution JPEG
  states 3000 x 1799; *Wrestlers in Eakins's Studio* states 8000 x 4842, and its
  High-resolution JPEG 8232 x 4982, which is what its original measured (7).
- A record not found: HTTP 404 with `{"response": {"error": "not found: the resource
  you were acting on could not be found", "message": "No results found"}}`
  (request 12).

## The images

- **`deliveryService` is a capped copy**, answered in place on `ids.si.edu`: 2999
  x 1799 for SAAM's (3, `Range` honoured) and 4000 x 2421 for an 8232 x 4982
  original (5, `Range` ignored, 1,829,474 bytes whole). The plugin uses it as the
  preview, and as the image only where a record names no High-resolution JPEG.
- **The High-resolution JPEG is the original.** `ids.si.edu/ids/download?id=<idsId>.jpg`
  answers 307 to `https://smithsonian-open-access.s3-us-west-2.amazonaws.com/media/<unit, lower case>/<idsId>.jpg`
  (4, 6), and the bucket honours `Range` (7). So the finder reads its size by
  asking the download address with no redirect followed, checking that the
  `Location` is that bucket, and reading the head there. The reader answers the
  download address; acquisition's direct fetch follows the redirect, checking
  each hop.
- The SAAM original's own head was not read; its size is the record's 3000 x 1799
  and the delivery service's 2999 x 1799, and the unit test stands the delivery
  head in for it, saying so.

## The museums' pages

- The units' pages sit behind a challenge (issue #231), so none is read.
- Wikidata's Smithsonian ID (P7851) gives `https://si.edu/object/$1`, on the bare
  host (measured 2026-12-23: item Q109537473 carries `saam_1999.27.81` and the
  property's formatter is that address), so the plugin claims the page on
  `si.edu` and on `www.si.edu`. Its values are the record ids above (measured
  on that item; inferred for the other units), as NPG's own
  `record_link` (`npg.si.edu/object/npg_NPG.76.106`) spells one, possibly after a
  title slug and a colon. The plugin maps either to `content/edanmdm:<record_ID>`,
  which request 12 shows is the form the content route takes. The live test reads
  the page Wikidata gives for one SAAM work and resolves it, which settles it.
- The art units, and the record-id prefixes the reader claims: `SAAM` (`saam_`),
  `NPG` (`npg_`), `HMSG` (`hmsg_`), `CHNDM` (`chndm_`), all measured; `FSG`
  (`fsg_`) is **inferred** (no Freer row was answered).

**Live check, 3/3, by hand on 2026-12-24 at 05:55 UTC**
(`arrt/tests/live/test_smithsonian_shapes_are_still_real.py`, `DEMO_KEY`): the
search finds a named work sized from its original, the reader reads a page to the
download that redirects to the bucket and a 404 for a record not held, and the
page Wikidata gives for one SAAM item is claimed and its record read. The first
run, on 2026-12-23, passed 2 of 3: the plugin claimed only `www.si.edu`, which is
corrected above, and its re-runs that day were refused with HTTP 429, the
demonstration key's hourly limit.
