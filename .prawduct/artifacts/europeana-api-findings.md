# Europeana API Findings

Captured 2026-12-23 (UTC) by probing Europeana's Search and Record APIs, and the
image hosts its records name, before writing a `europeana` source plugin. **No
plugin is built from these yet**: the measurements below found that the holders
Europeana was to reach answer a plain request for their images with a challenge
or a refusal (§ The holders' image hosts), which the plan's shape (read the
holder's own image, size it from its head, fetch it directly) cannot get past.
What a plugin would still need is § What a plugin still needs.

Thirteen requests went to Europeana and its holders, and one count to Wikidata,
each listed below, with Europeana's public `api2demo` key and an agent string
naming the tool and this repository, at least two seconds apart per host.
Everything is **measured** unless a line says **inferred**.

## The requests

| # | When (UTC) | Host | Asked | Status | What it showed |
|---|---|---|---|---|---|
| 1 | 01:52:50 | api.europeana.eu | `record/v2/search.json?query=who:"Gustav Klimt" AND title:"Kuss"&reusability=open&qf=TYPE:IMAGE&media=true&profile=rich&rows=5`, key in `X-Api-Key` | 200 | the key is taken in a header; three hits, the Belvedere's *Der Kuss (Liebespaar)* and two Albertina studies |
| 2 | 01:53:24 | api.europeana.eu | the same for `who:"Egon Schiele" AND title:"Umarmung"` | 200 | a German-only title found; the Albertina's records name their maker by a GND URI alone |
| 3 | 01:53:38 | api.europeana.eu | `record/v2/1320/https___id_kulturpool_at_b8fb1daa_9870_48bc_9c4b_46f8fb3d1bd1_cho.json` | 200 | the record's shape; it echoes the key |
| 4 | 01:53:51 | sammlung.belvedere.at | the Kiss's `edmIsShownBy`, `Range: bytes=0-262143` | 403 | a "Verify that you are a human" challenge page |
| 5, 6 | between 01:53:51 and 01:54:34 | sammlungenonline.albertina.at | an *Umarmung*'s `edmIsShownBy`, ranged | (transport error) | the connection closed early, twice; the recording script kept nothing |
| 7 | 01:54:34 | sammlungenonline.albertina.at | the same, once more | 206 | 801 x 1200 JPEG; `Content-Range: bytes 0-262143/121781` with 121,781 bytes sent, then the connection closed |
| 8 | 01:54:47 | api.europeana.eu | `query=DATA_PROVIDER:"Finnish National Gallery" OR …&rows=0&profile=facets&facet=DATA_PROVIDER&facet=RIGHTS` | 200 | 13,735 records, every one CC0 |
| 9 | 01:54:57 | api.europeana.eu | `query=who:"Mark Rothko"&reusability=open&…` | 200 | an empty answer: `totalResults: 0`, no `items` |
| 10 | 01:55:00 | api.europeana.eu | `query=who:"Gallen-Kallela" AND title:"Symposium"&…` | 200 | none |
| 11 | 01:55:08 | api.europeana.eu | `query=who:"Albert Edelfelt"&qf=DATA_PROVIDER:"Finnish National Gallery"&…` | 200 | none, though the gallery holds 1,268 of his (12) |
| 12 | 01:55:16 | api.europeana.eu | `query=who:Edelfelt&qf=DATA_PROVIDER:"Finnish National Gallery"&…` | 200 | 1,268; the gallery writes `Edelfelt, Albert`, surname first |
| 13 | 01:55:23 | mpfinlandrepox.zetcom.app | a Finnish National Gallery `edmIsShownBy`, ranged | 401 | refused without credentials |
| W | after 13 | query.wikidata.org | count of paintings (Q3305213) carrying P727, and of those with no P18 | 200 | 0 and 0 |

Not asked, of the plan's list: a holder answering 3xx (none of the three did), a
record under 1,000 px by its own record (request 7's image is one, by its head),
a record in a non-Latin script (seen only in the agents' labels below), a near
title by another maker (request 1's near titles, the Albertina's studies "for
*Der Kuss*", are by the same maker), and the query-parameter form of the key (the header worked, so the
plugin would never use the other).

## Access

- `X-Api-Key: <key>` is taken (request 1). **Every answer echoes the key in its
  body** (`"apikey": "api2demo"`), and each search hit's `link`
  (`...json?wskey=<key>`) and `guid` (`...?utm_campaign=<key>`) carry it too. The
  host's tap copies a told record's body to Heresay whole, so a plugin's label
  must tell **no record fetch** of this API, and a told search's results must be
  built from each hit's `id`, never its `link` or `guid`. A search is safe to tell:
  the tap tells its query, scope and the results the label reads, not its body.

## The search

- `GET record/v2/search.json` with `query`, `qf` (repeatable), `reusability=open`,
  `media=true`, `profile=rich`, `rows`. Answer: `{"success": true, "itemsCount",
  "totalResults", "items": [...]}`; none is `totalResults: 0` with no `items`.
- **`who:"<First Last>"` misses a maker the holder writes surname first**
  (requests 11, 12): the Finnish National Gallery writes `Edelfelt, Albert`. A
  search by maker has to ask by surname, or in both orders.
- A hit carries `id` (`/<dataset>/<local id>`), `title`, `dcTitleLangAware`
  (`{"def": [...]}`, or by language: `{"en", "sv", "fi"}` for the Finnish
  gallery), `dcCreator`, `dataProvider` (`["Austrian Gallery Belvedere"]`),
  `rights`, `edmIsShownBy`, `edmIsShownAt` and `edmPreview` (Europeana's own
  thumbnail service).
- **`dcCreator` may be only a URI.** The Albertina's are GND URIs
  (`https://d-nb.info/gnd/118607499`), with no name in the hit; `edmAgentLabel`
  gives labels with no URI to match them to. The name is in the record's
  `agents[]` (`about`, `prefLabel` by language), so naming the maker costs one
  record read per hit.

## The record

- `GET record/v2/<dataset>/<local id>.json`: `{"success", "object": {...}}`.
  `object.proxies[]`: the provider's proxy (`europeanaProxy: false`) holds
  `dcTitle` and `dcCreator` in the holder's words; Europeana's proxy holds
  `dcCreator` as an agent URI. `object.agents[]` names each agent in up to 28
  languages (`Gustav Klimt`, `Густав Климт`, `Γκούσταφ Κλιμτ`).
- `object.aggregations[0]`: `edmIsShownBy` (the holder's own image),
  `edmIsShownAt` (its page), `edmObject`, `edmRights`, and `webResources[]`, which
  give each resource's `ebucoreWidth`/`ebucoreHeight` and byte size as Europeana
  last measured them: the Kiss's `edmIsShownBy` 7093 x 7200, 71,466,193 bytes,
  with a IIIF service on the holder's host (`svcsHasService`).

## The holders' image hosts

- **The Belvedere** (`sammlung.belvedere.at`), the holder of the one painting
  asked for: HTTP 403 with a human-verification page (request 4). Whether the challenge
  keys on the agent string, which says `bot`, or on any client without a
  browser's cookies is **not measured**. Its IIIF
  service is on the same host and is **inferred** to be behind the same challenge.
- **The Albertina** (`sammlungenonline.albertina.at`): a JPEG of 801 x 1200, with
  a `Content-Range` that claims more than it sends, then a closed connection
  (requests 5 to 7). The frame is read before the close, so a bounded head read
  sizes it; a whole fetch would see a transport error.
- **The Finnish National Gallery** (`mpfinlandrepox.zetcom.app`): HTTP 401
  (request 13).
- None redirected, so no `Location` was recorded.

## The Finnish National Gallery (#237)

Europeana holds 13,735 of its records, every one CC0 (request 8). Its images sit
on a host that refused a plain request (request 13), so reading them through
Europeana would not reach them either.

## A finder by Wikidata item

No painting on Wikidata carries P727 (request W), so a finder by item has nothing
to read; that P727 is the property Europeana's items would be recorded under is
recalled, not measured.

## What a plugin still needs

1. **A way to the holders' images.** Two of the three hosts asked refuse a plain
   request. Either a reader for each holder (the Belvedere's challenge makes it
   a private plugin's, as the Met's web pages are), or Europeana's own copies,
   which the owner rejected on 2026-10-06 as small (option C), or a measurement
   across more holders showing enough of them answer. One sample of holders
   (the issue's 27 hosts in 300 paintings) has the host list to start from.
2. **A search that finds surname-first makers**, and names a maker the hit
   gives only as a URI, from the record's agents.
3. **A label that tells searches only**, with results from each hit's `id`.
4. Everything else in the plan (the open-host predicate composed with
   `check_fetchable`, no redirect followed, the reader's direct locator) is
   unaffected by these findings.
