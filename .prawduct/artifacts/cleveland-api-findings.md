# Cleveland Museum of Art API Findings

Captured 2026-12-22 by ten requests to the Cleveland Museum of Art's open-access API
and image host, made before writing the `cleveland` source plugin
(`arrt/src/arrt/library/sources/cleveland.py`). Each request was sent with the agent
string `arrt test suite (+https://github.com/brookstalley/arrt) bot`, at least two
seconds after the one before it. Everything below is **measured** from those
answers, except where a line says **inferred**. The durable form is
`arrt/tests/live/test_cleveland_shapes_are_still_real.py` (`live_museum`), and the
recorded answers the unit suite reads are `arrt/tests/fixtures/cleveland/`.

## The requests

| # | When (UTC) | Request | Status | What the code relies on |
|---|---|---|---|---|
| 1 | 2026-12-23 01:30:52 | `GET /api/artworks/?title=Stag at Sharkey's&artists=Bellows&has_image=1&limit=10` | 200 | the search's shape; a title and an artist narrow together |
| 2 | 01:31:04 | `GET /api/artworks/?title=Wheat Field with Cypresses&artists=Vincent van Gogh&has_image=1&limit=10` | 200 | an empty answer is `total: 0` and `data: []` |
| 3 | 01:31:07 | `GET /api/artworks/1945.24` (Picasso, *La Vie*) | 200 | an in-copyright record has `images: {}` |
| 4 | 01:31:14 | `GET /api/artworks/?title=Stag&has_image=1&limit=5` | 200 | near titles by other makers; a record with no creator; a qualifier |
| 5 | 01:31:36 | `GET /api/artworks/1922.1133` (Bellows, *Stag at Sharkey's*) | 200 | a record by accession, for the reader; equal to its search hit |
| 6 | 01:31:39 | `GET /api/artworks/1922.99999` | 404 | the not-found shape |
| 7 | 01:31:45 | `GET` the print JPEG of 1922.1133, `Range: bytes=0-65535` | 206 | the stated print size is the file's |
| 8 | 01:31:48 | `GET` the web JPEG of 1922.1133, `Range: bytes=0-65535` | 206 | the stated web size is the file's |
| 9 | 01:32:02 | `GET /api/artworks/1922.81` (Dürer, *Holy Family with the Three Hares*) | 200 | an accession Wikidata states is the museum's accession |
| 10 | 01:32:04 | `GET /api/artworks/?title=Stag at Sharkey's&artists=George Bellows&has_image=1` | 200 | a full name matches as the surname did |

## Access

- No key and no account. Base `https://openaccess-api.clevelandart.org/api/`.
- Every answer was JSON (`application/json`); none redirected.

## The search

- `GET /api/artworks/` answers `{"info": {"total": n, "parameters": {...}}, "data": [record, ...]}`.
  `info.parameters` echoes the filters it applied (`title`, `artists`, `has_image`,
  `limit`, `skip`). No match is `{"info": {"total": 0, ...}, "data": []}` (request 2).
- **Each hit is the whole record**, the same object `GET /api/artworks/<accession>`
  answers (request 5 against request 1's first hit: equal, key for key). So a search
  costs one request per work and no record is read after it.
- `title=` and `artists=` together narrowed *Stag at Sharkey's* to Bellows'
  painting (1922.1133) and his lithograph *A Stag at Sharkey's* (1921.909), with
  `artists=Bellows` and `artists=George Bellows` alike (requests 1 and 10). How
  `artists` matches a name (words, a substring) is **inferred**, not measured.
- `title=Stag` alone (request 4, total 25) returned Bonheur's drawing *Stag Lying
  Down*, a sculpture and a ceramic of no named maker, and Bellows' painting first:
  titles by other makers, which the identity check refuses.
- A record is about 30 KB, most of it biography, provenance and citations; ten
  hits are about 300 KB. **Inferred:** `has_image=1` leaves out the in-copyright
  records, whose `images` are empty (request 3); a search for one was not made.

## The record

- Fields read: `accession_number`, `title`, `creators`, `share_license_status`,
  `images`. Also present and unread: `id` (an integer), `url` (the web page,
  `https://clevelandart.org/art/<accession>`, no `www`), `type` (`Painting`,
  `Print`, `Drawing`, `Sculpture`, `Ceramic`, `Ivory`), `culture`,
  `external_resources.wikidata` (the item the museum links, on every record read:
  1922.1133 names Q3425144, 1922.81 names Q3944478), `tombstone`, `alternate_images`.
- `creators` is a list. Each has `name` ("George Bellows"), `description` ("George
  Bellows (American, 1882–1925)"), `role` (`artist` on every one read) and
  `qualifier` (`null`, or `attributed to` on the Bisenzio Class's askos). A record
  of no named maker has `creators: []` (the sculpture and the plaque).
- `share_license_status` is `CC0` on the open records and `Copyrighted` on *La
  Vie*, whose `copyright` names the Picasso estate and whose `images` is `{}`.
- `images` has `web`, `print` and `full`, each `{url, width, height, filesize,
  filename}`, and **every size is a string** ("3400"). On 1922.1133: web 1194 x
  893, print 3400 x 2542, full a 249,794,924-byte TIFF of 10552 x 7890. The print
  is 3,400 px on its long side on every record read (four of four), the web image
  893 px on its short side.
- An unknown accession is HTTP 404 with `{"detail": "Artwork not found"}`
  (request 6).
- **An accession Wikidata states is the museum's.** Request 9 read 1922.81, the
  accession in the file name Wikidata's Q3944478 gives as its image (recorded in
  `arrt/tests/fixtures/wikidata_topics/answers.json`), and the record names
  Q3944478 back. P217 itself was not read: no request went to Wikidata.

## The image host

- Images are on `https://openaccess-cdn.clevelandart.org/<accession>/<file>`.
- The host honours `Range` (HTTP 206, `content-range: bytes 0-65535/1243594`).
  The print JPEG's frame says 3400 x 2542 and the web JPEG's 1194 x 893, as the
  record states; each frame lies within the first 3,816 bytes.
- `filesize` is not the file's length (1,240,178 stated, 1,243,594 served), so it
  is not read.

## Web pages and Wikidata (inferred)

- Wikidata's Cleveland identifier is formatted as a page
  `https://www.clevelandart.org/art/<accession>` (C-sources triage, 179 items carry
  it), and the record's own `url` is the same page without `www`. Both spellings
  are read for their accession; neither page was requested.

## What the plugin does with this

- Searches by title and maker in one request, `limit=10`, and reads no record after.
- Reports the **print** JPEG and its stated size (the owner's choice over the TIFF),
  the web JPEG as the preview, `CC0` as public domain and `Copyrighted` as in
  copyright, and a qualifier before the maker's name.
- Records a searched work under its API record URL, and a work found by item under
  the page as the item spells it; claims both shapes.

**Live check 3/3, by hand on 2026-12-23** (`arrt/tests/live/test_cleveland_shapes_are_still_real.py`): the
search, the record and the work found through its Wikidata item all answered as recorded here, so the item the
test reads is no longer recalled only.
