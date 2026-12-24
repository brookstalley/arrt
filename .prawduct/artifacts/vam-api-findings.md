# V&A API Findings

Captured 2026-12-22 by twelve requests to the Victoria and Albert Museum's
collections API (v2) and its IIIF image server, made before writing the `vam`
source plugin (`arrt/src/arrt/library/sources/vam.py`). Each request was sent with
the agent string `arrt test suite (+https://github.com/brookstalley/arrt) bot`, at
least two seconds after the one before it. Everything below is **measured** from
those answers, except where a line says **inferred**. The durable form is
`arrt/tests/live/test_vam_shapes_are_still_real.py` (`live_museum`), and the
recorded answers the unit suite reads are `arrt/tests/fixtures/vam/`.

## The requests

| # | When (UTC) | Request | Status | What the code relies on |
|---|---|---|---|---|
| 1 | 2026-12-23 01:32:16 | `GET /v2/objects/search?q=Salisbury Cathedral from the Bishop's Grounds&q_actor=John Constable&images_exist=1&page_size=10` | 200 | the search's shape and order; another maker's near title; a 3D object among the hits |
| 2 | 01:32:44 | `GET /v2/objects/clusters/object_type/search?images_exist=1&cluster_size=100` | 200 | the count of imaged objects per object type, in one request |
| 3 | 01:33:12 | `GET /v2/objects/search?q_actor=John Constable&images_exist=1&page_size=1` | 200 | `q_actor` matches any of the name's words |
| 4 | 01:33:30 | `GET /v2/object/O56227` (Constable, *Salisbury Cathedral from the Bishop's Ground*) | 200 | the record's shape |
| 5 | 01:33:36 | `GET framemark.vam.ac.uk/collections/2015HW5093/info.json` | 200 | the original's size and the declared cap |
| 6 | 01:33:45 | `GET framemark.vam.ac.uk/collections/2015HW5093/full/full/0/default.jpg`, `Range: bytes=0-65535` | 200 | the full size is served in one request |
| 7 | 01:33:53 | `GET /v2/objects/search?q=Salisbury Cathedral&q_actor=Constable&images_exist=0&page_size=5` | 200 | `images_exist=0` filters nothing |
| 8 | 01:34:12 | `GET /v2/object/O117459` (Duncan Grant, *Salisbury - Homage to Constable*, 1976) | 200 | a second record; another maker's near title |
| 9 | 01:34:14 | `GET framemark.vam.ac.uk/collections/2009BX4005/info.json` | 200 | a small image of an in-copyright work |
| 10 | 01:34:21 | `GET /v2/object/O999999999` | 404 | the not-found shape |
| 11 | 01:34:24 | `GET /v2/objects/search?q=Salisbury Cathedral&q_actor=Constable&page_size=100` | 200 | which hits have no image |
| 12 | 01:34:30 | `GET /v2/object/O45648` (a print after Constable, no image) | 200 | a record with no image; a maker "after" another |

The plan's list asked for one `page_size=1` count per object type; request 2 counts
every type at once, which left requests for the empty-image and not-found records.
No search answering nothing was made, so `fixtures/vam/search_nothing.json` is
written by hand to the shape request 1 answered, and marked so.

## Access

- No key and no account. Base `https://api.vam.ac.uk/v2/`. Every API answer was
  `application/json`; none redirected.

## The search

- `GET /v2/objects/search` answers `{"info": {"record_count": n, "page_size": n,
  "pages": n, "page": 1, "image_count": n, "parameters": {}}, "records": [...]}`.
  `parameters` was empty on every answer, so it echoes nothing.
- **`q_actor` matches any word of the name**: `q_actor=John Constable` alone found
  26,307 objects (request 3), `q_actor=Constable` with a title 1,857 (request 7).
  The first of those 26,307 is The Constable Press's. **The order is by how well a
  hit matches `q`**: request 1 (26,309 records) returned the painting asked for
  first, then two more Constables of Salisbury, then Duncan Grant's print
  *Salisbury - Homage to Constable* and a chalice of no named maker.
- A hit carries `systemNumber` ("O56227"), `objectType`, `_primaryTitle` (empty on
  the chalice), `_primaryMaker` `{name, association}` (surname first, "Constable,
  John (RA)"), `_primaryImageId` and `_images` (`_iiif_image_base_url`,
  `_primary_thumbnail`, `imageResolution`). It does **not** carry a maker's note:
  O45648's hit names Constable, and its record says the print is after him (below).
- `images_exist=1` returned only hits with an image (requests 1 and 3). With
  `images_exist=0`, or none, hits without one are among them (request 11: 9 of 100
  had `_primaryImageId: null` and `_images: {}`), so `0` filters nothing.
- **`objectType` is free text**: "Oil painting", "Oil", "Drawing", "drawing",
  "Print", "Chalice", "Photograph", "photograph", "Head", "Plaster cast" (requests 1
  and 11).

## The object types (request 2)

Imaged objects by type, the 100 largest of 592,425 counted (the issue measured
750,779 imaged in all): Photograph 110,145 (and "photograph" 6,541); Print 101,615,
Woodblock print 25,835, Engraving 3,221, Etching 3,086, Woodcut 1,948, Lithograph 775
(and "print" 995); Drawing 49,674 (and "drawing" 1,382); Poster 17,672; Painting 9,846,
Oil painting 2,205; Watercolour 8,739, Watercolour drawing 938. Those come to about
345,000, more than half. The rest is fashion and costume design, fabric, tiles,
ceramics, metalwork and the like. **Photographs are kept**: they are the largest
two-dimensional type, and the plan keeps them unless these counts say otherwise.

## The record

- `GET /v2/object/O<n>` (the singular `object`) answers `{"meta": {...}, "record": {...}}`.
- `meta.images._iiif_image` is the image service's base, with a trailing slash
  (`https://framemark.vam.ac.uk/collections/2015HW5093/`); `meta.images.imageResolution`
  is `high` or `low`; `meta._links.collection_page.href` is the web page
  (`https://collections.vam.ac.uk/item/O56227/`).
- `record.systemNumber`, `record.titles` (`[{title, type}]`), `record.objectType`,
  `record.images` (asset ids, the first the primary), and the makers in
  `record.artistMakerPerson`, `artistMakerOrganisations` and `artistMakerPeople`,
  each `{name: {text, id}, association: {text, id}, note}`.
- **A maker's `note` says how the work stands to them**: O45648 lists Constable with
  `note: "After"` and David Lucas as `printmaker`. The print is Lucas's, after
  Constable.
- **A record with no image** (O45648) has `meta.images: null` and `record.images: []`.
- An unknown object is HTTP 404 with `{"detail": "Object not found"}` (request 10).
- Rights: each image's `copyright` is the photograph's ("© Victoria and Albert
  Museum, London"), on a 1823 painting and a 1976 print alike. Nothing read states
  the work's own rights.

## The image server

- `https://framemark.vam.ac.uk/collections/<asset>/info.json` is Image API 2
  (`application/ld+json`), its `@id` the base without the trailing slash.
- 2015HW5093 (an `imageResolution: high` image) is 2500 x 1942 and declares
  `maxWidth: 2500, maxHeight: 2500` in its profile. `full/full` served a JPEG whose
  frame says 2500 x 1942 (request 6). The server ignored the `Range` header and
  sent the whole file with HTTP 200; the read stopped at 64 KB.
- 2009BX4005 (`low`, Duncan Grant's print) is 768 x 594, with the same declared cap.
- **Inferred:** the cap is the server's for every image, so 2,500 px is the most
  the V&A serves, above the 1,000 px floor. The issue's one sample was 2,500 px too.

## Web pages and Wikidata (inferred)

- Wikidata's V&A item ID (P3929) is formatted as `https://collections.vam.ac.uk/item/<O-number>`
  (C-sources triage, recalled); the record's own page is that with a trailing
  slash, and the site adds a slug after it. All three spellings are read for their
  number; no page was requested.

## What the plugin does with this

- Searches by title (`q`) and maker (`q_actor`) with `images_exist=1`, `page_size=20`,
  and keeps the hits whose `objectType` names a painting, print, drawing,
  watercolour, poster or photograph (or a print process among the types above), at
  most ten. Then reads each kept hit's record, for its title and makers, and its
  image service, for its size: up to 21 requests a work.
- Puts a surname-first name in reading order, and writes a maker noted "After" as
  the other maker's work after them ("David Lucas after John Constable").
- Reports the original's size from `info.json`, asks for it in one `full/full`
  request when nothing declared is below it, and as tiles otherwise; rights as
  unknown.

**Live check 5/5, by hand on 2026-12-23** (`arrt/tests/live/test_vam_shapes_are_still_real.py`): it asks Wikidata
for a work carrying the V&A's item ID and resolves it, so P3929 and the page it gives are measured as far as that
test reads them.
