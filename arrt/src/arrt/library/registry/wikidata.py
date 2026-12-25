"""Wikidata's query service, asked the questions a `Registry` answers.

Every shape here was measured before this module existed; the measurements are
`wikidata-findings.md`. Three of them decide how it is written:

**The User-Agent is the deployment's and has no default.** Wikimedia refuses or
blocks requests without a descriptive agent and contact details, and inventing
one would misrepresent whoever runs this, the same reasoning `ARTIC_USER_AGENT`
follows. The caller passes it, and nothing here constructs one.

**The endpoint is a constant, and redirects are not followed.** Nothing a curator
or a museum wrote ever becomes a URL here, so the source-URL guard
(`security-model.md`) has nothing to check; refusing redirects outright is the
stricter half of it, and the service has never been seen to send one.

**"Visual artist" no longer sits under "artist" in Wikidata's occupation tree**, so
`people_named` filters on the occupation that does reach painters, or on having
created something at all, and not on the root that once covered both.

**A topic's kind is read from the classes above it, in Python, not asked of the
service.** Asking whether an item sits under *visual artwork* walked the class
tree downwards from the root and took three to fourteen seconds; asking for the
item's own ancestors among a handful of roots takes half a second
(`wikidata-findings.md` § Topics).

**A work's inception year is handed on only where it is plausible**
(`plausible_year`), as the owner ruled for anything read from Wikidata
(`procurement-corpus.md` § Gaps, 4): every question that reads a work's year asks
for its makers' years of birth and death in the same query, and every inception
the work carries, each judged alone. A year outside what they allow is passed
over; the work's year is the earliest left, and unknown, logged as
`registry.year_implausible`, only when none is. So a century, a period's list
and a shown year never rest on one, and one wrong inception does not take a
believed one with it.
"""

import json
import logging
import re
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from functools import partial
from typing import Any, Final
from urllib.parse import quote, unquote, urlsplit

import httpx

from arrt import clock as ambient
from arrt.library.forms import PICTURE_CLASSES, TELLING, WorkForm, form_of
from arrt.library.movements import Made, of_a_work, parts_of
from arrt.library.naming import best_known_first
from arrt.library.registry import (
    PICTURES_WANTED,
    QID,
    RASTER_TYPES,
    UNTITLED,
    CommonsFile,
    ItemId,
    MuseumIdentifier,
    RegistryArtist,
    RegistryCreator,
    RegistryHolder,
    RegistryHolding,
    RegistryImageSize,
    RegistryPerson,
    RegistryPersonFacts,
    RegistrySimilar,
    RegistryText,
    RegistryTopic,
    RegistryTopicRef,
    RegistryTopicsOf,
    RegistryTopicWork,
    RegistryTopicWorksStage,
    RegistryUnavailable,
    RegistryWork,
    RegistryWorkEntry,
    RegistryWorkFacts,
    RegistryWorkMatch,
    TopicKind,
    WorkPage,
)
from arrt.library.registry.identifiers import IdentifierScheme
from arrt.library.reproductions import MAY_HAVE_NO_PICTURE_FROM, TELLING_KINDS, may_be_something_else, shows_the_work

log = logging.getLogger(__name__)

#: The query service. A constant: see the module docstring on redirects.
SPARQL_ENDPOINT: Final[str] = "https://query.wikidata.org/sparql"

#: Where a Commons file's own facts are asked: the registry names the file, and
#: only Commons knows how big it is. A constant, asked with no redirect followed,
#: for the same reason as the query service (see the module docstring). The
#: Commons image source asks the same endpoint; a source may read the registry,
#: never the reverse, so each holds its own copy of the address.
COMMONS_API: Final[str] = "https://commons.wikimedia.org/w/api.php"

#: The parts a measurement can be qualified with that surround a work rather
#: than being it: frame, framed, mount. The others (canvas above all, then
#: supports, panels, sheets) are the work itself, as measured in
#: `wikidata-findings.md` § A work's size.
_AROUND: Final[str] = "wd:Q860792, wd:Q101698846, wd:Q107105674"

#: Seconds to wait for Commons to size a picture. It answers in a fraction of a
#: second, and a page waits on it, so an outage costs a visit this rather than
#: the query service's own allowance.
COMMONS_TIMEOUT_SECONDS: Final[float] = 5.0

#: Values per query. The service's limit is on the query's running time, not its
#: text, and a batch this size of exact-identifier lookups measured well under a
#: second; a POST body carries it, so URL length does not bound it.
BATCH: Final[int] = 200

#: Seconds. A query that has not answered in this long is one the service is
#: about to time out itself (its limit is 60 s). For the hand-run matcher, which
#: nobody is waiting on.
TIMEOUT_SECONDS: Final[float] = 60.0

#: Seconds, for the server's pages, where a curator is waiting and a stalled
#: query holds one of the workers the library's own requests share. The slowest
#: artist or work page query measured was 7.4 s (Renoir's similar artists,
#: `wikidata-findings.md`); past this the page says Wikidata could not be asked,
#: and the next visit asks again. A topic's works and artists are the exception
#: (`SECTION_TIMEOUT_SECONDS`).
INTERACTIVE_TIMEOUT_SECONDS: Final[float] = 20.0

#: Seconds, for the two questions a Topic page asks after it has drawn: its
#: works and its artists. A named period's took 26-60 s when measured
#: (`wikidata-findings.md` § Topics), so at the pages' 20 s they could never
#: answer, and a failure is never kept, so they never would. Given the service's
#: own limit instead, a period is slow once and then kept for a week. Nothing
#: waits on these but the section that asked.
SECTION_TIMEOUT_SECONDS: Final[float] = TIMEOUT_SECONDS


#: Visual artist (`Q3391743`): the occupation painters, sculptors and
#: photographers sit under.
_VISUAL_ARTIST: Final[str] = "Q3391743"

#: Rows one work's query may return: every combination of its creators, media,
#: collections and inventory numbers. A few dozen for a work held in two places;
#: the cap is there so an item vandalised with hundreds of statements cannot
#: make one page read thousands of rows.
_WORK_ROWS: Final[int] = 2000

#: The classes a work found by search must be an instance of, as the search
#: index's own `haswbstatement` reads them: painting, sculpture, drawing, print,
#: photograph, mural, watercolor painting, work of art, triptych, panel painting.
#: Filtering in the index rather than in SPARQL is what keeps TV series and comics,
#: which carry a creator too, out of the list in well under two seconds; a
#: subclass walk took up to a minute and kept them in (`wikidata-findings.md`).
_ARTWORK_CLASSES: Final[tuple[str, ...]] = (
    "Q3305213",
    "Q860861",
    "Q93184",
    "Q11060274",
    "Q125191",
    "Q219423",
    "Q18761202",
    "Q838948",
    "Q79218",
    "Q55439",
)

#: The classes a *search* asks for besides: the kinds of picture Arrt knows by name
#: (`library/forms.py`), and fresco painting, wall painting, altarpiece, polyptych,
#: diptych, statue, group of sculptures, installation, relief and equestrian statue;
#: then group of paintings, cycle of paintings, cycle of frescoes, painted ceiling,
#: artwork series, sculpture series, drawing series, group of casts, bust, marble
#: sculpture, wooden sculpture, winged altarpiece, lost painting, and the prints
#: by their making: woodblock, copper engraving and aquatint.
#: An index reads what an item is called an instance of and nothing above it, so
#: *The Creation of Adam*, which is a fresco and nothing else, was in no search at
#: all while its parodies, paintings, were; nor was *The Scream*, a group of
#: paintings, nor *The Great Wave*, a woodblock print. All of them at once take the
#: index what the ten did (2026-12-24, `wikidata-findings.md` § Searching for works).
_SEARCHED_CLASSES: Final[tuple[str, ...]] = tuple(
    dict.fromkeys(
        (
            *_ARTWORK_CLASSES,
            *PICTURE_CLASSES,
            "Q134194",
            "Q99516640",
            "Q15711026",
            "Q1278452",
            "Q475476",
            "Q179700",
            "Q2334148",
            "Q20437094",
            "Q245117",
            "Q659396",
            "Q18573970",
            "Q16905563",
            "Q16905550",
            "Q19573550",
            "Q15709879",
            "Q19479037",
            "Q19828370",
            "Q28890616",
            "Q241045",
            "Q837249",
            "Q2793709",
            "Q11801536",
            "Q104438958",
            "Q28913685",
            "Q18887969",
            "Q18396864",
        )
    )
)

#: Wikimedia's list article: *list of works by Michelangelo* is a group of paintings too.
_LIST_ARTICLE: Final[str] = "Q13406463"

#: How many search hits are read before they are ranked. The query service
#: otherwise pages through every hit, which took 44 s for `david`.
_SEARCHED: Final[int] = 50

#: A word the search can be given: letters and digits, with the apostrophes and
#: hyphens names carry inside them. Everything else is search syntax and is never
#: passed through from a curator: `:` and `"` and `*`, and a leading `-`, which
#: the index reads as "not". Words are also lowercased before they are sent, since
#: `AND`, `OR` and `NOT` in capitals are operators and the index ignores case.
_WORD: Final[re.Pattern[str]] = re.compile(r"^\w[\w'’-]*$")

#: Label languages, in order. `mul` is Wikidata's language-neutral label, which
#: some items (the National Gallery of Art among them) now carry instead of an
#: English one; without it their QID comes back as the name.
_LABELS: Final[str] = "en,mul"

#: The languages a work with no English title is called by, after the one it was
#: made in: the ones a museum's own label is likeliest to be in.
_TITLES_ELSE: Final[tuple[str, ...]] = ("fr", "de", "it", "es", "nl", "ja")

#: English by another tag, which `_LABELS` does not reach: an English title all the same.
_ENGLISH_ELSE: Final[tuple[str, ...]] = ("en-gb", "en-ca", "en-us")

#: The same for a person or a museum, whose name is one name in most of them:
#: where Wikidata has no English one, another's spelling and never the item.
_NAMES: Final[str] = f"{_LABELS},{','.join(_TITLES_ELSE)},sv,pt,pl,cs,da,nb,fi,hu,ca,ru,uk,zh,ko,ar,fa,he,tr,el"

#: Joins an artist's movements in one result. A character no movement's name holds.
_SEPARATOR: Final[str] = "\u241e"

#: The classes a period is an instance of, directly or through a subclass:
#: century, decade, historical period. Being one is the only way to be a period.
_PERIOD_CLASSES: Final[frozenset[str]] = frozenset({"Q578", "Q39911", "Q11514315"})

#: The classes a movement is an instance of: art movement, art style. Read as
#: instances only: *woodcut print* is a subclass of *art style*, and a medium.
_MOVEMENT_CLASSES: Final[frozenset[str]] = frozenset({"Q968159", "Q1792644"})

#: Visual artwork (`Q4502142`): a medium is a subclass of it.
_VISUAL_ARTWORK: Final[str] = "Q4502142"

#: Century (`Q578`): the one period a held work's facts name.
_CENTURY: Final[str] = "Q578"

#: Millennium (`Q36507`). The Gregorian centuries are each part of one; the
#: Islamic calendar's are centuries too, with years of their own, and are not.
_MILLENNIUM: Final[str] = "Q36507"

#: When an item has more than one kind, the one its works are found by. A
#: movement's works are its artists', which is what a curator browsing Baroque
#: means; the same item's period would be everything made in 160 years.
_KIND_ORDER: Final[tuple[TopicKind, ...]] = (TopicKind.MOVEMENT, TopicKind.PERIOD, TopicKind.MEDIUM, TopicKind.SUBJECT)

#: How many search hits a topic search reads, as the search ranks them.
_TOPICS_SEARCHED: Final[int] = 20

#: Rows one item's pages may return. A famous painting carries a few dozen
#: identifiers; the cap is there for the same reason `_WORK_ROWS` is.
_PAGE_ROWS: Final[int] = 500

#: Rows a work's creators' names may return: one per name per language. Canaletto
#: alone takes 266 rows (172 distinct names, measured 2026-10-06), and a work by
#: a workshop names several people. A cap that truncates leaves a name out, which
#: refuses.
_NAME_ROWS: Final[int] = 5000

#: The characters an identifier keeps when it is put into a formatter URL, as
#: Wikibase's own `wfUrlencode` keeps them; everything else is percent-encoded, so
#: `fr:La_Persistance_de_la_mémoire` arrives as a URL and not as text.
_FORMATTER_SAFE: Final[str] = ";:@$!*(),/~"

#: The longest page URL kept. Past this it is not an address anyone typed.
_PAGE_URL_MAX: Final[int] = 2048

#: How many files Commons is asked about at once, its own limit for a client like this,
#: and how many answers one question may take: fifty files' categories fit in one.
_FILES_ASKED: Final[int] = 50
_CATEGORY_PAGES: Final[int] = 4

#: The only image URLs passed on: a Commons file, by name.
_FILE_PATH: Final[str] = "https://commons.wikimedia.org/wiki/Special:FilePath/"
_COMMONS_FILE: Final[re.Pattern[str]] = re.compile(r"^https?://commons\.wikimedia\.org/wiki/Special:FilePath/([^?#\s]+)$")

#: How many years before its earliest maker's birth a work's year may fall and
#: still be believed: a birth or a work recorded a year off.
BEFORE_BIRTH_YEARS: Final[int] = 1

#: How many years after its latest maker's death a work's year may fall and still
#: be believed. Long enough for a posthumous cast or edition; short enough to
#: catch an acquisition or photograph date standing in for an older work's
#: inception.
AFTER_DEATH_YEARS: Final[int] = 50

#: Wikidata's precision for a date known to the year (`wikibase:timePrecision`;
#: a decade is 8, a century 7). A birth or death known only to its decade or
#: century is stored as one year of it, which can stand decades from the real
#: one, so only a date at least this precise bounds a work's year.
_YEAR_PRECISION: Final[int] = 9


#: The *sourcing circumstances* (`P1480`) value for "circa".
_CIRCA: Final[ItemId] = ItemId("Q5727902")

#: The *applies to part* (`P518`) value for the surface a painting is on.
_SUPPORT_PART: Final[str] = "Q861259"

#: Materials that are what a work is on wherever another is named beside them,
#: since many items name a support without saying it is one: canvas and the
#: fabric, paper, panel (as a support and as a plank), oak and poplar panel,
#: and cardboard (as a support and as a material). Checked 2026-12-23.
_SUPPORTS: Final[frozenset[ItemId]] = frozenset(
    ItemId(qid)
    for qid in (
        "Q12321255",
        "Q4259259",
        "Q11472",
        "Q106857709",
        "Q1348059",
        "Q106857823",
        "Q106857865",
        "Q18668582",
        "Q389782",
    )
)

#: What Wikidata qualifies a plural demonym with ("Mexicans").
_PLURAL: Final[str] = "Q146786"

#: A time value of the common era, with its year.
_DATED: Final[re.Pattern[str]] = re.compile(r"^(\d{4})-\d{2}-\d{2}T")

#: How an English demonym that is also an adjective ends, and how one that is only a person does.
_ADJECTIVE: Final[re.Pattern[str]] = re.compile(r"(?:ish|ese|ch|an|i|ic)$")
_A_PERSON: Final[re.Pattern[str]] = re.compile(r"(?:sh|ch|s|se)(?:wo)?man$")


def plausible_year(year: int | None, *, born: int | None, died: int | None, this_year: int) -> int | None:
    """A work's year, or None when its makers' lives and the calendar say it cannot be.

    Implausible after `this_year`, before `born` (the earliest maker's birth) less
    `BEFORE_BIRTH_YEARS`, or more than `AFTER_DEATH_YEARS` after `died` (the latest
    maker's death). With neither known only the calendar applies. A wrong year
    inside a maker's life passes: this catches a gross error, not a wrong one.
    """
    if year is None or year > this_year:
        return None
    if born is not None and year < born - BEFORE_BIRTH_YEARS:
        return None
    if died is not None and year > died + AFTER_DEATH_YEARS:
        return None
    return year


class WikidataRegistry:
    """The `Registry` over Wikidata's query service."""

    def __init__(
        self,
        *,
        user_agent: str,
        client: httpx.Client | None = None,
        transport: httpx.BaseTransport | None = None,
        timeout: float = TIMEOUT_SECONDS,
    ) -> None:
        """`transport` is the host's, which tells Heresay what `arrt.library.heresay.registry.tells` marks; `client`,
        a test's own, takes its place."""
        self._headers = {"User-Agent": user_agent, "Accept": "application/sparql-results+json"}
        self._http = client or httpx.Client(
            transport=transport, timeout=httpx.Timeout(timeout, connect=10.0), follow_redirects=False
        )

    def works_by_identifier(
        self, scheme: IdentifierScheme, values: Sequence[str]
    ) -> Mapping[MuseumIdentifier, frozenset[ItemId]]:
        found: dict[MuseumIdentifier, set[ItemId]] = {}
        for batch in _batches(sorted(set(values))):
            asked = set(batch)
            listed = " ".join(_literal(value) for value in batch)
            rows = self._select(f"SELECT ?id ?item WHERE {{ VALUES ?id {{ {listed} }} ?item wdt:{scheme.value} ?id . }}")
            for row in rows:
                # The answer names the identifier it matched; one that was not asked
                # about is the service's mistake, or someone else's text, and not a key.
                value = _value(row, "id")
                if value in asked:
                    found.setdefault(MuseumIdentifier(value), set()).add(_qid(row, "item"))
        return {value: frozenset(items) for value, items in found.items()}

    def creators_of(self, work_qids: Sequence[str]) -> Mapping[ItemId, frozenset[ItemId]]:
        found: dict[ItemId, set[ItemId]] = {}
        for batch in _batches(sorted({_require_qid(qid) for qid in work_qids})):
            asked = set(batch)
            listed = " ".join(f"wd:{qid}" for qid in batch)
            rows = self._select(f"SELECT ?item ?creator WHERE {{ VALUES ?item {{ {listed} }} ?item wdt:P170 ?creator . }}")
            for row in rows:
                creator = _optional_qid(row, "creator")
                item = _qid(row, "item")
                # As in `works_by_identifier`: an item not asked about is not a key.
                if creator is not None and item in asked:
                    found.setdefault(item, set()).add(creator)
        return {item: frozenset(creators) for item, creators in found.items()}

    def people_named(self, name: str) -> Sequence[RegistryPerson]:
        rows = self._select(
            f"""SELECT ?item ?itemLabel ?links (MIN(YEAR(?born)) AS ?bornYear) (MIN(YEAR(?died)) AS ?diedYear) WHERE {{
              SERVICE wikibase:mwapi {{
                bd:serviceParam wikibase:endpoint "www.wikidata.org"; wikibase:api "EntitySearch";
                  mwapi:search {_literal(name)}; mwapi:language "en" .
                ?item wikibase:apiOutputItem mwapi:item .
              }}
              ?item wdt:P31 wd:Q5 ; wikibase:sitelinks ?links .
              FILTER EXISTS {{ {{ ?item wdt:P106/wdt:P279* wd:{_VISUAL_ARTIST} }} UNION {{ ?made wdt:P170 ?item }} }}
              OPTIONAL {{ ?item wdt:P569 ?born }}
              OPTIONAL {{ ?item wdt:P570 ?died }}
              SERVICE wikibase:label {{ bd:serviceParam wikibase:language "{_NAMES}". }}
            }} GROUP BY ?item ?itemLabel ?links ORDER BY DESC(?links) ?itemLabel"""
        )
        # By renown, as the work search is: a caller that keeps the first few
        # (the typeahead keeps three) keeps the famous one, not a namesake. The
        # sort key is selected as well as grouped by: the query service ignored
        # an ORDER BY on a grouped key it was not asked to return (measured
        # 2026-10-01: "dali" put Dalibor Chatrný, 4 sitelinks, before Dalí, 247).
        return [
            RegistryPerson(
                qid=_qid(row, "item"),
                label=RegistryText(_value(row, "itemLabel")),
                born=_integer(row, "bornYear"),
                died=_integer(row, "diedYear"),
            )
            for row in rows
        ]

    def artist(self, qid: str, *, works: int, holdings: int, include: Sequence[str] = ()) -> RegistryArtist:
        item = _require_qid(qid)
        profile = self._select(
            f"""SELECT ?description (GROUP_CONCAT(DISTINCT ?movementLabel; separator="{_SEPARATOR}") AS ?movements) WHERE {{
              OPTIONAL {{ wd:{item} schema:description ?description FILTER(LANG(?description) = "en") }}
              OPTIONAL {{ wd:{item} wdt:P135 ?movement }}
              SERVICE wikibase:label {{ bd:serviceParam wikibase:language "{_LABELS}" . ?movement rdfs:label ?movementLabel . }}
            }} GROUP BY ?description"""
        )
        named = self._select(f"""SELECT ?itemLabel (MIN(YEAR(?born)) AS ?bornYear) (MIN(YEAR(?died)) AS ?diedYear) WHERE {{
              VALUES ?item {{ wd:{item} }}
              OPTIONAL {{ ?item wdt:P569 ?born }}
              OPTIONAL {{ ?item wdt:P570 ?died }}
              SERVICE wikibase:label {{ bd:serviceParam wikibase:language "{_NAMES}". }}
            }} GROUP BY ?itemLabel""")
        by_them = f"?work wdt:P170 wd:{item} ."
        renowned = self._listed(by_them, limit=works)
        listed = self._with_pictures(renowned, f"{by_them} {_PICTURE}", cut_off=len(renowned) >= works)
        listed_qids = {_qid(row, "work") for row in listed}
        wanted = sorted({_require_qid(extra) for extra in include} - listed_qids)
        if wanted:
            listed += self._listed(f"VALUES ?work {{ {' '.join(f'wd:{extra}' for extra in wanted)} }}", limit=len(wanted))
        total = self._select(f"SELECT (COUNT(DISTINCT ?work) AS ?n) WHERE {{ ?work wdt:P170 wd:{item} . }}")
        held_by = self._select(f"""SELECT ?collection ?collectionLabel (COUNT(DISTINCT ?work) AS ?n) WHERE {{
              ?work wdt:P170 wd:{item} ; wdt:P195 ?collection .
              SERVICE wikibase:label {{ bd:serviceParam wikibase:language "{_NAMES}". }}
            }} GROUP BY ?collection ?collectionLabel ORDER BY DESC(?n) LIMIT {int(holdings)}""")
        first = profile[0] if profile else {}
        person = named[0] if named else {}
        titles = self._titles({_qid(row, "work"): _value(row, "workLabel") for row in listed})
        doubted = self._doubted(
            {_qid(row, "work"): _pictured(_qid(row, "work"), row, titles[_qid(row, "work")]) for row in listed}
        )
        return RegistryArtist(
            qid=item,
            name=RegistryText(person["itemLabel"]["value"]) if "itemLabel" in person else None,
            born=_integer(person, "bornYear"),
            died=_integer(person, "diedYear"),
            description=RegistryText(first["description"]["value"]) if "description" in first else None,
            # The label service answers a movement with no readable name with its
            # QID, which reads as a name; one with no name is left out instead.
            movements=tuple(
                RegistryText(name)
                for name in first.get("movements", {}).get("value", "").split(_SEPARATOR)
                if name and not QID.match(name)
            ),
            works=tuple(
                RegistryWorkEntry(
                    qid=_qid(row, "work"),
                    title=titles[_qid(row, "work")],
                    sitelinks=_integer(row, "links") or 0,
                    year=_earliest(_row_years(_qid(row, "work"), row)),
                    image=_picture_of(row, titles[_qid(row, "work")]),
                    image_doubted=doubted.get(_qid(row, "work"), False),
                    form=_form(row),
                )
                for row in listed
            ),
            works_total=(_integer(total[0], "n") or 0) if total else 0,
            holdings=tuple(
                RegistryHolding(
                    qid=_qid(row, "collection"), name=RegistryText(_value(row, "collectionLabel")), works=_integer(row, "n") or 0
                )
                for row in held_by
            ),
        )

    def work(self, qid: str) -> RegistryWork | None:
        item = _require_qid(qid)
        # One query whose rows are every combination of the work's creators,
        # media, collections and inventory numbers: a single work has few of each,
        # and one round trip beats four. Read back into sets below.
        # Its makers' lives and what it is are one row each, joined to every
        # combination, so they multiply none of them.
        rows = self._select(f"""SELECT ?workLabel ?links ?year ?img ?creator ?creatorLabel ?mediumLabel
                   ?collection ?collectionLabel ?inventory ?inventoryAt ?height ?width ?bornYear ?diedYear ?said WHERE {{
              VALUES ?work {{ wd:{item} }}
              ?work wikibase:sitelinks ?links .
              OPTIONAL {{ SELECT {_LIVES} WHERE {{ {_makers_lived(f"wd:{item}")} }} }}
              OPTIONAL {{ SELECT {_SAID} WHERE {{ {_told(f"wd:{item}")} }} }}
              OPTIONAL {{ ?work wdt:P571 ?inception . BIND(YEAR(?inception) AS ?year) }}
              OPTIONAL {{ ?work wdt:P18 ?img }}
              OPTIONAL {{ ?work wdt:P170 ?creator }}
              OPTIONAL {{ ?work wdt:P186 ?medium }}
              OPTIONAL {{ ?work wdt:P195 ?collection }}
              OPTIONAL {{ ?work p:P217 ?numbered . ?numbered ps:P217 ?inventory .
                         OPTIONAL {{ ?numbered pq:P195 ?inventoryAt }} }}
              {_measured("P2048", "height")}
              {_measured("P2049", "width")}
              SERVICE wikibase:label {{ bd:serviceParam wikibase:language "{_LABELS}" . ?work rdfs:label ?workLabel . }}
              SERVICE wikibase:label {{
                bd:serviceParam wikibase:language "{_NAMES}" . ?creator rdfs:label ?creatorLabel .
                ?medium rdfs:label ?mediumLabel . ?collection rdfs:label ?collectionLabel .
              }}
            }} LIMIT {_WORK_ROWS}""")
        if not rows:
            return None
        creators: dict[ItemId, RegistryText] = {}
        collections: dict[ItemId, RegistryText] = {}
        numbers: set[tuple[str, ItemId | None]] = set()
        media: set[RegistryText] = set()
        years: set[int] = set()
        images: set[CommonsFile] = set()
        for row in rows:
            creator = _optional_qid(row, "creator")
            if creator is not None:
                creators.setdefault(creator, RegistryText(_value(row, "creatorLabel")))
            collection = _optional_qid(row, "collection")
            if collection is not None:
                collections.setdefault(collection, RegistryText(_value(row, "collectionLabel")))
            if "inventory" in row:
                numbers.add((_value(row, "inventory"), _optional_qid(row, "inventoryAt")))
            if "mediumLabel" in row:
                media.add(RegistryText(_value(row, "mediumLabel")))
            year = _integer(row, "year")
            if year is not None:
                years.add(year)
            shown = _commons_file(row.get("img", {}).get("value"))
            if shown is not None:
                images.add(shown)
        first = rows[0]
        title = self._titles({item: _value(first, "workLabel")})[item]
        images = {image for image in images if _shows(image, title)}
        # The earliest believed, as the lists read theirs, so a page and a list agree.
        made = _earliest(_believed_years(item, years, _integer(first, "bornYear"), _integer(first, "diedYear")))
        image = min(images, default=None)
        looked = self._doubted({item: _Pictured(image=image, title=title, year=made, kinds=_said(first))})
        return RegistryWork(
            qid=item,
            title=title,
            sitelinks=_integer(first, "links") or 0,
            year=made,
            image=image,
            image_doubted=looked.get(item, False),
            creators=tuple(RegistryCreator(qid=qid, name=name) for qid, name in sorted(creators.items())),
            media=tuple(sorted(media)),
            holders=tuple(
                RegistryHolder(qid=qid, name=name, inventory=_inventory(qid, numbers, single=len(collections) == 1))
                for qid, name in sorted(collections.items(), key=lambda pair: pair[1])
            ),
            height_cm=_centimetres(rows, "height"),
            width_cm=_centimetres(rows, "width"),
            form=_form(first),
        )

    def image_size(self, image: CommonsFile) -> RegistryImageSize | None:
        found = _COMMONS_FILE.match(image)
        if found is None:
            raise ValueError(f"{image!r} is not a Commons file path.")
        answer = self._commons(prop="imageinfo", iiprop="size|mime", titles=f"File:{unquote(found.group(1))}")
        try:
            page = answer["query"]["pages"][0]
        except (KeyError, IndexError, TypeError) as exc:
            raise RegistryUnavailable("Commons' answer was not the imageinfo shape it documents.") from exc
        if isinstance(page, Mapping) and page.get("missing"):
            return None
        infos = page.get("imageinfo") if isinstance(page, Mapping) else None
        info = infos[0] if isinstance(infos, list) and infos and isinstance(infos[0], Mapping) else None
        if info is None:
            raise RegistryUnavailable("Commons described the file in a shape it does not document.")
        if info.get("mime") not in RASTER_TYPES:
            return None
        width, height = info.get("width"), info.get("height")
        # Only `missing` says there is no such file; a picture Commons gives no
        # size for is an answer not understood, not a file without one.
        if not isinstance(width, int) or not isinstance(height, int) or width <= 0 or height <= 0:
            raise RegistryUnavailable("Commons described a picture without its size.")
        return RegistryImageSize(width=width, height=height)

    def works_matching(self, words: Sequence[str], *, prefix: bool, limit: int) -> Sequence[RegistryWorkMatch]:
        plain = [word.lower() for word in words if _WORD.match(word)]
        if not plain:
            return []
        text = " ".join(plain) + ("*" if prefix else "")
        classes = "|".join(f"P31={qid}" for qid in _SEARCHED_CLASSES)
        only = f"haswbstatement:{classes} -haswbstatement:P31={_LIST_ARTICLE}"
        rows = self._select(f"""SELECT ?item ?itemLabel ?links {_INCEPTIONS} {_IMAGES} {_LIVES} {_SAID}
                   (SAMPLE(?maker) AS ?creator) (SAMPLE(?makerLabel) AS ?creatorLabel) WHERE {{
              SERVICE wikibase:mwapi {{
                bd:serviceParam wikibase:endpoint "www.wikidata.org"; wikibase:api "Search";
                  mwapi:srsearch {_literal(f"{text} {only}")}; mwapi:srlimit "{_SEARCHED}";
                  wikibase:limit {_SEARCHED} .
                ?item wikibase:apiOutputItem mwapi:title .
              }}
              ?item wikibase:sitelinks ?links .
              OPTIONAL {{ ?item wdt:P571 ?inception }}
              OPTIONAL {{ ?item wdt:P18 ?image }}
              OPTIONAL {{ ?item wdt:P170 ?maker }}
              OPTIONAL {{ {_told("?item")} }}
              {_makers_lived("?item")}
              SERVICE wikibase:label {{ bd:serviceParam wikibase:language "{_LABELS}" . ?item rdfs:label ?itemLabel . }}
              SERVICE wikibase:label {{ bd:serviceParam wikibase:language "{_NAMES}" . ?maker rdfs:label ?makerLabel . }}
            }} GROUP BY ?item ?itemLabel ?links ORDER BY DESC(?links) ?itemLabel""")
        # Every hit read is ranked, and the list cut after: the service orders by renown
        # alone, and cutting there could lose the one work the words are the name of. A
        # word half typed names nothing yet, and the typeahead keeps that order.
        ranked = (
            [(row, False) for row in rows]
            if prefix
            else best_known_first(
                " ".join(plain),
                rows,
                title=lambda row: _value(row, "itemLabel"),
                maker=_maker_named,
                known=lambda row: _integer(row, "links") or 0,
            )
        )[:limit]
        titles = self._titles({_qid(row, "item"): _value(row, "itemLabel") for row, _named in ranked})
        # Not while somebody is typing, who is waiting on every letter and shown no picture large.
        doubted = (
            {}
            if prefix
            else self._doubted(
                {_qid(row, "item"): _pictured(_qid(row, "item"), row, titles[_qid(row, "item")]) for row, _ in ranked}
            )
        )
        found = []
        for row, named in ranked:
            work = _qid(row, "item")
            title = titles[work]
            # The maker's name comes from the label service, as every other name
            # here does: it prefers `en` to `mul`, where a label filter accepting
            # both handed SAMPLE whichever it met first ("Pieter Bruegel" one
            # time, "Pieter Brueghel the Elder" the next).
            maker = _optional_qid(row, "creator")
            found.append(
                RegistryWorkMatch(
                    qid=work,
                    title=title,
                    sitelinks=_integer(row, "links") or 0,
                    year=_earliest(_row_years(work, row)),
                    image=_picture_of(row, title),
                    image_doubted=doubted.get(work, False),
                    creator=None if maker is None else RegistryCreator(qid=maker, name=RegistryText(_value(row, "creatorLabel"))),
                    named=named,
                )
            )
        return found

    def label_of(self, qid: str) -> RegistryText | None:
        item = _require_qid(qid)
        # `wikibase:sitelinks` is on every item that exists and on nothing else,
        # so a missing item gives no row where the label service alone would
        # still answer with the QID.
        rows = self._select(f"""SELECT ?itemLabel WHERE {{
              VALUES ?item {{ wd:{item} }}
              ?item wikibase:sitelinks ?links .
              SERVICE wikibase:label {{ bd:serviceParam wikibase:language "{_NAMES}" . ?item rdfs:label ?itemLabel . }}
            }}""")
        return RegistryText(_value(rows[0], "itemLabel")) if rows else None

    def similar_to(self, qid: str, *, limit: int) -> Sequence[RegistrySimilar]:
        item = _require_qid(qid)
        # Ranked by renown, not by how many movements are shared: the second put
        # four painters few have heard of ahead of Picasso for van Gogh. Visual
        # artists only, which drops critics and keeps those Wikidata also calls
        # painters (`wikidata-findings.md`).
        rows = self._select(f"""SELECT ?other ?otherLabel ?links (MIN(YEAR(?b)) AS ?born) (MIN(YEAR(?d)) AS ?died) WHERE {{
              wd:{item} wdt:P135 ?movement .
              ?other wdt:P135 ?movement ; wdt:P31 wd:Q5 ; wikibase:sitelinks ?links .
              FILTER(?other != wd:{item})
              FILTER EXISTS {{ ?other wdt:P106/wdt:P279* wd:{_VISUAL_ARTIST} }}
              OPTIONAL {{ ?other wdt:P569 ?b }}
              OPTIONAL {{ ?other wdt:P570 ?d }}
              SERVICE wikibase:label {{ bd:serviceParam wikibase:language "{_NAMES}" . ?other rdfs:label ?otherLabel . }}
            }} GROUP BY ?other ?otherLabel ?links ORDER BY DESC(?links) ?otherLabel LIMIT {int(limit)}""")
        return self._with_images([(_qid(row, "other"), row) for row in rows], "otherLabel")

    def topic(self, qid: str) -> RegistryTopic | None:
        item = _require_qid(qid)
        # `wikibase:sitelinks` is on every item that exists, so a missing item
        # gives no row (as in `label_of`).
        rows = self._select(f"""SELECT ?item ?itemLabel ?description ?start ?end ?via ?root WHERE {{
              VALUES ?item {{ wd:{item} }}
              ?item wikibase:sitelinks ?links .
              OPTIONAL {{ ?item schema:description ?description FILTER(LANG(?description) = "en") }}
              {_TOPIC_FACTS}
              SERVICE wikibase:label {{ bd:serviceParam wikibase:language "{_LABELS}" . ?item rdfs:label ?itemLabel . }}
            }} LIMIT {_WORK_ROWS}""")
        return _topic(item, rows) if rows else None

    def topic_works(self, topic: RegistryTopic, *, limit: int) -> Sequence[RegistryTopicWork]:
        last: tuple[RegistryTopicWork, ...] = ()
        for stage in self.topic_works_in_stages(topic, limit=limit):
            last = stage.works
        return list(last)

    def topic_works_in_stages(self, topic: RegistryTopic, *, limit: int) -> Iterator[RegistryTopicWorksStage]:
        # Two answers, yielded as each lands: the ranked works, which is the
        # query that takes seconds, and then their makers, asked by VALUES over
        # just those works. Nothing here is asked twice to make a first answer
        # sooner: the ranking is one scan and sort over the whole topic, and a
        # part of it (a decade, an OFFSET, one class of work) rescans it. The
        # pictures that bring a short list up are asked for before the first
        # answer, though they rescan it: the page opens on a picture from that
        # answer, and without them it may hold none but a statue's.
        where = _works_in(topic)
        if where is None:
            yield RegistryTopicWorksStage(works=(), complete=True)
            return
        asked = limit * _READ_FOR_A_MOVEMENT if topic.kind is TopicKind.MOVEMENT else limit
        rows = self._listed(where, limit=asked, timeout=SECTION_TIMEOUT_SECONDS)
        pictures = _works_in(topic, artwork=_PICTURE) if topic.kind in _BROUGHT_UP else None
        cut_off = len(rows) >= asked
        only: Callable[[list[Mapping[str, Any]]], list[Mapping[str, Any]]] | None = None
        if topic.kind is TopicKind.MOVEMENT:
            # Before the first answer, so no work is shown and then taken away.
            only = partial(self._of_the_movement, topic.qid)
            rows = only(rows)[:limit]
        if pictures is not None:
            rows = self._with_pictures(rows, pictures, cut_off=cut_off, only=only, timeout=SECTION_TIMEOUT_SECONDS)
        ranked = [(_qid(row, "work"), row) for row in rows]
        believed = {work: _row_years(work, row) for work, row in ranked}
        works = [
            (work, row)
            for work, row in ranked
            # A period's works are found by their inception, so one is in the
            # period only if an inception it was found by is believed: found by
            # a wrong year beside a believed one elsewhere, it is not of this
            # period, though its believed year stands on its own page.
            if topic.kind is not TopicKind.PERIOD or any(_within(topic, year) for year in believed[work])
        ]
        years = {work: _earliest(believed[work]) for work, _ in works}
        titles = self._titles({work: _value(row, "workLabel") for work, row in works})
        if not works:
            yield RegistryTopicWorksStage(works=(), complete=True)
            return
        shown = {work: _pictured(work, row, titles[work]) for work, row in works}
        yield RegistryTopicWorksStage(
            works=tuple(
                # Nobody has asked Commons yet: a picture it will be asked about is not one to open a page on.
                _topic_work(
                    work, row, titles[work], years[work], doubted=None if _to_look_into(shown[work]) is not None else False
                )
                for work, row in works
            ),
            complete=False,
        )
        made = self._select(f"""SELECT ?work ?maker ?makerLabel WHERE {{
              VALUES ?work {{ {" ".join(f"wd:{work}" for work, _ in works)} }}
              ?work wdt:P170 ?maker .
              SERVICE wikibase:label {{ bd:serviceParam wikibase:language "{_NAMES}" . ?maker rdfs:label ?makerLabel . }}
            }}""")
        makers: dict[ItemId, dict[ItemId, RegistryText]] = {}
        unknown: set[ItemId] = set()
        for row in made:
            work = _qid(row, "work")
            maker = _optional_qid(row, "maker")
            if maker is None:
                # "Somebody, unknown": a blank node, whose URL is nobody's name.
                unknown.add(work)
            else:
                makers.setdefault(work, {}).setdefault(maker, RegistryText(_value(row, "makerLabel")))
        doubted = self._doubted(shown)
        yield RegistryTopicWorksStage(
            works=tuple(
                _topic_work(
                    work,
                    row,
                    titles[work],
                    years[work],
                    doubted=doubted.get(work, False),
                    creators=tuple(RegistryCreator(qid=qid, name=name) for qid, name in sorted(makers.get(work, {}).items())),
                    creator_unknown=work in unknown,
                )
                for work, row in works
            ),
            complete=True,
        )

    def _of_the_movement(self, movement: ItemId, rows: list[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
        """The works among `rows` that the movement may be said of (`library/movements.py`), in their order.

        Two more questions, both by VALUES over the works read: which movements
        each is itself said to be in and who made it, and what its makers are
        known for. Asking for it in the ranking would weigh every work in the
        movement to choose fifty.
        """
        if not rows:
            return []
        made: dict[ItemId, Made] = {}
        for row in rows:
            work = _qid(row, "work")
            year = _earliest(_row_years(work, row))
            made[work] = None if year is None else (year, year)
        said = self._select(f"""SELECT ?work ?own ?maker WHERE {{
              VALUES ?work {{ {" ".join(f"wd:{work}" for work in made)} }}
              {{ ?work wdt:P135 ?own }} UNION {{ ?work wdt:P170 ?maker }}
            }}""")
        own: dict[ItemId, list[RegistryTopicRef]] = {}
        makers: dict[ItemId, set[ItemId]] = {}
        for row in said:
            work, itself, maker = _qid(row, "work"), _optional_qid(row, "own"), _optional_qid(row, "maker")
            if itself is not None:
                own.setdefault(work, []).append(RegistryTopicRef(qid=itself, label=RegistryText(itself), kind=TopicKind.MOVEMENT))
            if maker is not None:
                makers.setdefault(work, set()).add(maker)
        known_for = self._known_for({maker for theirs in makers.values() for maker in theirs})

        def may_be_said(work: ItemId) -> bool:
            itself = tuple(own.get(work, ()))
            # A work nobody is said to have made still says its own.
            known = [tuple(known_for.get(maker, ())) for maker in makers.get(work, ())] or [()]
            return any(ref.qid == movement for theirs in known for ref in of_a_work(itself, theirs, made=made[work]))

        return [row for row in rows if may_be_said(_qid(row, "work"))]

    def topic_artists(self, topic: RegistryTopic, *, limit: int) -> Sequence[RegistrySimilar]:
        # Ranked by the fame of their works in the topic, the sum of those works'
        # sitelinks, the artist's own breaking ties. Ranked by the artist's own
        # fame, Benjamin Franklin led woodcut for *Join, or Die* and Adolf Hitler
        # led watercolour; by how many works, whoever has an item per work led,
        # Philip Galle the 16th century and Leonardo out (`wikidata-findings.md`
        # § Topics).
        if topic.kind is TopicKind.MOVEMENT:
            # A movement's own artists (`P135` sits on people, not works), visual
            # artists only, as `similar_to` keeps them, and its works are theirs.
            # One with no work of visual art recorded is still the movement's.
            made = f"""?artist wdt:P135 wd:{_require_qid(topic.qid)} ; wdt:P31 wd:Q5 ; wikibase:sitelinks ?links .
                      FILTER EXISTS {{ ?artist wdt:P106/wdt:P279* wd:{_VISUAL_ARTIST} }}
                      OPTIONAL {{ ?work wdt:P170 ?artist . {_ARTWORK} ?work wikibase:sitelinks ?workLinks . }}"""
        else:
            where = _works_in(topic)
            if where is None:
                return []
            made = f"""{where}
                      ?work wdt:P170 ?artist ; wikibase:sitelinks ?workLinks .
                      ?artist wdt:P31 wd:Q5 ; wikibase:sitelinks ?links ."""
        # Each work once per artist before it is summed: a work reached twice (two
        # of the ten classes, depicting and of the genre, two inceptions) would
        # otherwise count its fame twice. An artist with no work sums to nought.
        # How many works is asked too, so an answer shows what the fame outranked.
        rows = self._select(
            f"""SELECT ?artist ?artistLabel ?links ?fame ?works (MIN(YEAR(?b)) AS ?born) (MIN(YEAR(?d)) AS ?died)
            WHERE {{
              {{ SELECT ?artist ?links (SUM(COALESCE(?workLinks, 0)) AS ?fame) (COUNT(?work) AS ?works) WHERE {{
                  {{ SELECT DISTINCT ?artist ?links ?work ?workLinks WHERE {{
                      {made}
                  }} }}
                }} GROUP BY ?artist ?links ORDER BY DESC(?fame) DESC(?links) STR(?artist) LIMIT {int(limit)} }}
              OPTIONAL {{ ?artist wdt:P569 ?b }}
              OPTIONAL {{ ?artist wdt:P570 ?d }}
              SERVICE wikibase:label {{ bd:serviceParam wikibase:language "{_NAMES}" . ?artist rdfs:label ?artistLabel . }}
            }} GROUP BY ?artist ?artistLabel ?links ?fame ?works""",
            timeout=SECTION_TIMEOUT_SECONDS,
        )
        people = [(_qid(row, "artist"), row) for row in rows]
        # The service chose them in this order, and the grouping around the
        # choice promises none, so the order is put back here.
        people.sort(key=lambda person: (-(_integer(person[1], "fame") or 0), -(_integer(person[1], "links") or 0), person[0]))
        return self._with_images(people, "artistLabel")

    def topics_named(self, text: str) -> Sequence[RegistryTopic]:
        # A subject is anything else, so the kinds alone would offer every hit:
        # a hit with no kind of its own is kept only if something depicts it or
        # has it as its genre. That is what drops the French political party
        # *Renaissance*, which the search ranks first. Asking for a work of
        # visual art in particular took seconds for *still life* and dropped
        # nothing more (`wikidata-findings.md` § Topics). A movement is kept only
        # if some work of visual art has a maker in it, which drops
        # *impressionism in music*, whose page would list no works. Baroque
        # music stays: composers who also drew name it as their movement.
        rows = self._select(f"""SELECT ?item ?itemLabel ?description ?links ?start ?end ?via ?root ?depicted ?followed WHERE {{
              SERVICE wikibase:mwapi {{
                bd:serviceParam wikibase:endpoint "www.wikidata.org"; wikibase:api "EntitySearch";
                  mwapi:search {_literal(text)}; mwapi:language "en"; mwapi:limit "{_TOPICS_SEARCHED}";
                  wikibase:limit {_TOPICS_SEARCHED} .
                ?item wikibase:apiOutputItem mwapi:item .
              }}
              ?item wikibase:sitelinks ?links .
              OPTIONAL {{ ?item schema:description ?description FILTER(LANG(?description) = "en") }}
              {_TOPIC_FACTS}
              BIND(EXISTS {{ ?work wdt:P180|wdt:P136 ?item }} AS ?depicted)
              BIND(EXISTS {{ ?maker wdt:P135 ?item . ?work wdt:P170 ?maker . {_ARTWORK} }} AS ?followed)
              SERVICE wikibase:label {{ bd:serviceParam wikibase:language "{_LABELS}" . ?item rdfs:label ?itemLabel . }}
            }} ORDER BY DESC(?links) ?itemLabel""")
        grouped: dict[ItemId, list[Mapping[str, Any]]] = {}
        for row in rows:
            grouped.setdefault(_qid(row, "item"), []).append(row)
        found = []
        for item, its in grouped.items():
            if any(_is_work(row) for row in its):
                # A work is not a topic to browse, whatever its class makes it:
                # Kunisada's woodcut print *Woodcut* read as a movement, because
                # *woodcut print* is a subclass of *art style*.
                continue
            topic = _topic(item, its)
            # Dropped only when the service says no: any other answer is not the
            # service's to give, and the hit is kept.
            if topic.kind is TopicKind.SUBJECT and _said_no(its[0], "depicted"):
                continue
            if topic.kind is TopicKind.MOVEMENT and _said_no(its[0], "followed"):
                continue
            found.append(topic)
        return found

    def topics_of(self, work_qids: Sequence[str], artist_qids: Sequence[str]) -> RegistryTopicsOf:
        # Each route binds its own variable, so a topic's kind is the route that
        # reached it and never a string read back from the answer.
        works: dict[ItemId, set[RegistryTopicRef]] = {}
        for batch in _batches(sorted({_require_qid(qid) for qid in work_qids})):
            # A work's century is the Gregorian century item whose years hold
            # its inception's (two, where the registry's centuries before 1000
            # overlap by a year); its kind of work is a class it is an instance
            # of that sits under visual artwork (painting, woodcut print). The
            # century is chosen here and its year sent back with it, beside the
            # makers' lives, so a century whose year is not believed is dropped
            # (`_believed_centuries`).
            rows = self._select(f"""SELECT ?item ?period ?periodLabel ?year ?bornYear ?diedYear ?subject ?subjectLabel
                       ?medium ?mediumLabel ?movement ?movementLabel WHERE {{
                  VALUES ?item {{ {" ".join(f"wd:{qid}" for qid in batch)} }}
                  {{ ?item wdt:P571 ?inception .
                     ?period wdt:P31 wd:{_CENTURY} ; wdt:P361/wdt:P31 wd:{_MILLENNIUM} ; wdt:P580 ?s ; wdt:P582 ?e .
                     FILTER(YEAR(?inception) >= YEAR(?s) && YEAR(?inception) <= YEAR(?e))
                     BIND(YEAR(?inception) AS ?year) }}
                  UNION {{ {_lived("?item", "P569", "born")} BIND(YEAR(?born) AS ?bornYear) }}
                  UNION {{ {_lived("?item", "P570", "died")} BIND(YEAR(?died) AS ?diedYear) }}
                  UNION {{ ?item wdt:P180|wdt:P136 ?subject }}
                  UNION {{ ?item wdt:P135 ?movement }}
                  UNION {{ ?item wdt:P31 ?medium . ?medium wdt:P279* ?root . FILTER(?root IN (wd:{_VISUAL_ARTWORK})) }}
                  SERVICE wikibase:label {{
                    bd:serviceParam wikibase:language "{_LABELS}" .
                    ?period rdfs:label ?periodLabel . ?subject rdfs:label ?subjectLabel . ?medium rdfs:label ?mediumLabel .
                    ?movement rdfs:label ?movementLabel .
                  }}
                }}""")
            _collect(_believed_centuries(rows), set(batch), works, _WORK_ROUTES)
        return RegistryTopicsOf(works=_sorted_refs(works), artists=_sorted_refs(self._known_for(artist_qids)))

    def _known_for(self, artist_qids: Iterable[str]) -> dict[ItemId, set[RegistryTopicRef]]:
        """Each artist's movements, with how many of their own works are said to be in each (`library/movements.py`)."""
        artists: dict[ItemId, set[RegistryTopicRef]] = {}
        for batch in _batches(sorted({_require_qid(qid) for qid in artist_qids})):
            asked = " ".join(f"wd:{qid}" for qid in batch)
            rows = self._select(f"""SELECT ?item ?movement ?movementLabel (COUNT(DISTINCT ?work) AS ?works) WHERE {{
                  VALUES ?item {{ {asked} }}
                  ?item wdt:P135 ?movement .
                  OPTIONAL {{ ?work wdt:P170 ?item ; wdt:P135 ?movement }}
                  SERVICE wikibase:label {{
                    bd:serviceParam wikibase:language "{_LABELS}" . ?movement rdfs:label ?movementLabel .
                  }}
                }} GROUP BY ?item ?movement ?movementLabel""")
            _collect(rows, set(batch), artists, {"movement": TopicKind.MOVEMENT})
        return artists

    def pages_about(self, qid: str) -> Sequence[WorkPage]:
        item = _require_qid(qid)
        # Two kinds of statement give a page: an external identifier, put into
        # its property's formatter URL (MoMA's P2014 and
        # `https://www.moma.org/collection/works/$1`), and "described at URL"
        # (P973), which is a URL already. Measured 2026-10-03 on four corpus items.
        rows = self._select(f"""SELECT ?prop ?value ?formatter ?described WHERE {{
              {{ wd:{item} ?direct ?value .
                 ?prop wikibase:directClaim ?direct ; wikibase:propertyType wikibase:ExternalId ; wdt:P1630 ?formatter . }}
              UNION {{ wd:{item} wdt:P973 ?described . }}
            }} LIMIT {_PAGE_ROWS}""")
        pages: set[WorkPage] = set()
        for row in rows:
            described = row.get("described", {}).get("value")
            formatter, value = row.get("formatter", {}).get("value"), row.get("value", {}).get("value")
            if isinstance(described, str):
                page = _work_page(described)
            elif isinstance(formatter, str) and isinstance(value, str) and "$1" in formatter:
                page = _work_page(formatter.replace("$1", quote(value, safe=_FORMATTER_SAFE)))
            else:
                # A formatter with nowhere to put the identifier names no page.
                page = None
            if page is not None:
                pages.add(page)
        return sorted(pages)

    def creator_names(self, qid: str) -> Mapping[ItemId, frozenset[RegistryText]]:
        item = _require_qid(qid)
        rows = self._select(f"""SELECT ?creator ?name WHERE {{
              wd:{item} wdt:P170 ?creator .
              {{ ?creator rdfs:label ?name }} UNION {{ ?creator skos:altLabel ?name }}
            }} LIMIT {_NAME_ROWS}""")
        names: dict[ItemId, set[RegistryText]] = {}
        for row in rows:
            # An unknown creator is a blank node, not an item: it has no names to compare.
            creator = _optional_qid(row, "creator")
            name = row.get("name", {}).get("value")
            if creator is not None and isinstance(name, str) and name.strip():
                names.setdefault(creator, set()).add(RegistryText(name))
        return {creator: frozenset(written) for creator, written in names.items()}

    def work_facts(self, qid: str) -> RegistryWorkFacts | None:
        item = _require_qid(qid)
        # Each statement of a date or a material is a row of its own, beside one
        # row (or a few) for what the work has one of: a date and its bounds are
        # read together, which a join of everything would lose.
        rows = self._select(f"""SELECT ?links ?article ?height ?width ?image ?bornYear ?diedYear ?said
                   ?dated ?time ?precision ?certainty ?from ?fromPrecision ?to ?toPrecision
                   ?material ?materialLabel ?support WHERE {{
              {{ VALUES ?work {{ wd:{item} }}
                 ?work wikibase:sitelinks ?links .
                 OPTIONAL {{ SELECT {_LIVES} WHERE {{ {_makers_lived(f"wd:{item}")} }} }}
                 OPTIONAL {{ SELECT {_SAID} WHERE {{ {_told(f"wd:{item}")} }} }}
                 OPTIONAL {{ ?page schema:about ?work ; schema:isPartOf <https://en.wikipedia.org/> ; schema:name ?article . }}
                 OPTIONAL {{ ?work wdt:P18 ?image }}
                 {_measured("P2048", "height")}
                 {_measured("P2049", "width")} }}
              UNION
              {{ wd:{item} p:P571 ?dated . ?dated a wikibase:BestRank ; psv:P571 ?when .
                 ?when wikibase:timeValue ?time ; wikibase:timePrecision ?precision .
                 OPTIONAL {{ ?dated pq:P1480 ?certainty }}
                 OPTIONAL {{ ?dated pqv:P1319|pqv:P580 ?since .
                            ?since wikibase:timeValue ?from ; wikibase:timePrecision ?fromPrecision }}
                 OPTIONAL {{ ?dated pqv:P1326|pqv:P582 ?until .
                            ?until wikibase:timeValue ?to ; wikibase:timePrecision ?toPrecision }} }}
              UNION
              {{ wd:{item} p:P186 ?made . ?made a wikibase:BestRank ; ps:P186 ?material .
                 BIND(EXISTS {{ ?made pq:P518 wd:{_SUPPORT_PART} }} AS ?support) }}
              SERVICE wikibase:label {{ bd:serviceParam wikibase:language "{_LABELS}". }}
            }} LIMIT {_WORK_ROWS}""")
        known = [row for row in rows if "links" in row]
        if not known:
            return None
        articles = {_value(row, "article") for row in known if "article" in row}
        images = {_commons_file(_value(row, "image")) for row in known if "image" in row}
        year, year_to, circa = _made(item, rows, _integer(known[0], "bornYear"), _integer(known[0], "diedYear"))
        materials, supports = _made_of(rows)
        return RegistryWorkFacts(
            year=year,
            year_to=year_to,
            circa=circa,
            materials=materials,
            supports=supports,
            height_cm=_centimetres(known, "height"),
            width_cm=_centimetres(known, "width"),
            image=min((image for image in images if image is not None and _shows(image, None)), default=None),
            article=RegistryText(articles.pop()) if len(articles) == 1 else None,
            form=_form(known[0]),
        )

    def person_facts(self, qid: str) -> RegistryPersonFacts | None:
        item = _require_qid(qid)
        rows = self._select(f"""SELECT ?links ?born ?died ?country ?demonym WHERE {{
              {{ wd:{item} wikibase:sitelinks ?links . }}
              UNION {{ {_sure_year(item, "P569", "born")} }}
              UNION {{ {_sure_year(item, "P570", "died")} }}
              UNION
              {{ wd:{item} wdt:P27 ?country .
                 OPTIONAL {{ ?country p:P1549 ?called . ?called ps:P1549 ?demonym .
                            FILTER(LANG(?demonym) = "en") FILTER NOT EXISTS {{ ?called ?as wd:{_PLURAL} }} }} }}
            }} LIMIT {_WORK_ROWS}""")
        if not any("links" in row for row in rows):
            return None
        born, died = _only_year(rows, "born"), _only_year(rows, "died")
        backwards = born is not None and died is not None and died <= born
        return RegistryPersonFacts(
            born=None if backwards else born, died=None if backwards else died, nationality=_nationality(rows)
        )

    def close(self) -> None:
        self._http.close()

    def _commons(self, **asked: str) -> Mapping[str, Any]:
        """Commons' answer about its files, or why there is none.

        A question about many files goes in the body: fifty names are longer than an address may be.
        """
        question = {"action": "query", "format": "json", "formatversion": "2", **asked}
        many = "|" in asked["titles"]
        try:
            response = self._http.request(
                "POST" if many else "GET",
                COMMONS_API,
                params=None if many else question,
                data=question if many else None,
                headers={**self._headers, "Accept": "application/json"},
                timeout=httpx.Timeout(COMMONS_TIMEOUT_SECONDS),
            )
        except httpx.HTTPError as exc:
            raise RegistryUnavailable(f"Commons could not be reached: {exc}") from exc
        if response.status_code != httpx.codes.OK:
            # A redirect lands here too, as it does for the query service.
            raise RegistryUnavailable(f"Commons answered HTTP {response.status_code}.")
        try:
            answer = response.json()
        except json.JSONDecodeError as exc:
            raise RegistryUnavailable("Commons' answer was not JSON.") from exc
        if not isinstance(answer, Mapping):
            raise RegistryUnavailable("Commons' answer was not the shape it documents.")
        return answer

    def _doubted(self, works: Mapping[ItemId, _Pictured]) -> dict[ItemId, bool | None]:
        """Whether each picture that was looked into may not be of the work itself, by what Commons files it under.

        One request for every fifty, and none for works old enough to have a picture of
        their own, which are not in the answer. **Commons not answering is None**, neither
        a doubt nor an all clear: the list it was asked for is there to be looked at, and
        whoever keeps it asks again soon (`services/remembered.py`).
        """
        asked: dict[str, list[ItemId]] = {}
        for qid, work in works.items():
            file = _to_look_into(work)
            if file is not None:
                asked.setdefault(file, []).append(qid)
        doubted: dict[ItemId, bool | None] = {qid: None for wanted in asked.values() for qid in wanted}
        files = list(asked)
        for start in range(0, len(files), _FILES_ASKED):
            chunk = files[start : start + _FILES_ASKED]
            try:
                filed = self._categories_of(chunk)
            except RegistryUnavailable as exc:
                log.info("wikidata.pictures_not_looked_into", extra={"files": len(files), "why": str(exc)})
                break
            # A file the answer leaves out is filed under nothing: asked again, it would be left out again.
            for file in chunk:
                for qid in asked[file]:
                    doubted[qid] = may_be_something_else(filed.get(file, ()), title=works[qid].title, kinds=works[qid].kinds)
        return doubted

    def _categories_of(self, files: Sequence[str]) -> dict[str, list[str]]:
        """What Commons files each of `files` under, the categories it hides from readers left out."""
        filed: dict[str, list[str]] = {}
        more: dict[str, str] = {}
        for _ in range(_CATEGORY_PAGES):
            answer = self._commons(prop="categories", clshow="!hidden", cllimit="max", titles="|".join(files), **more)
            try:
                for page in answer["query"]["pages"]:
                    names = [str(category["title"]).split(":", 1)[-1] for category in page.get("categories", ())]
                    filed.setdefault(_file_title(str(page["title"]).split(":", 1)[-1]), []).extend(names)
            except (KeyError, TypeError, AttributeError) as exc:
                raise RegistryUnavailable("Commons' answer was not the categories shape it documents.") from exc
            going_on = answer.get("continue")
            if not isinstance(going_on, Mapping):
                break
            more = {str(name): str(value) for name, value in going_on.items()}
        return filed

    def _listed(self, where: str, *, limit: int, timeout: float | None = None) -> list[Mapping[str, Any]]:
        """The `limit` most renowned works `where` binds as `?work`, one row each, with what a list shows of one.

        They are chosen first and described after: the label service and the
        optional facts, run over every work in a century, are what would make
        this slow. One row per work, however many made it.
        """
        return self._select(
            f"""SELECT ?work ?workLabel ?links {_INCEPTIONS} {_IMAGES} (SAMPLE(?by) AS ?maker) {_LIVES} {_SAID}
            WHERE {{
              {{ SELECT DISTINCT ?work ?links WHERE {{
                  {where}
                  ?work wikibase:sitelinks ?links .
                }} ORDER BY DESC(?links) STR(?work) LIMIT {int(limit)} }}
              OPTIONAL {{ ?work wdt:P571 ?inception }}
              OPTIONAL {{ ?work wdt:P18 ?image }}
              OPTIONAL {{ ?work wdt:P170 ?by }}
              OPTIONAL {{ {_told("?work")} }}
              {_makers_lived("?work")}
              SERVICE wikibase:label {{ bd:serviceParam wikibase:language "{_LABELS}" . ?work rdfs:label ?workLabel . }}
            }} GROUP BY ?work ?workLabel ?links ORDER BY DESC(?links) ?workLabel""",
            timeout=timeout,
        )

    def _with_pictures(
        self,
        rows: list[Mapping[str, Any]],
        pictures: str,
        *,
        cut_off: bool,
        only: Callable[[list[Mapping[str, Any]]], list[Mapping[str, Any]]] | None = None,
        timeout: float | None = None,
    ) -> list[Mapping[str, Any]]:
        """`rows`, then the most renowned of what `pictures` binds, where `rows` has fewer than `PICTURES_WANTED` to show.

        One more question, asked only of a list that is short of them and was
        `cut_off`: one that holds everything there is has nothing to add. `only`
        keeps those of them that belong in the list.
        No maker has more than `_EACH_MAKER` while another has any, because
        renown says nothing this far down, where most works are in no Wikipedia.
        """
        seen = {row["work"]["value"] for row in rows if "work" in row}
        short = PICTURES_WANTED - sum(1 for row in rows if _form(row) is WorkForm.PICTURE and _picture_of(row, None))
        if short <= 0 or not cut_off:
            return rows
        found = [row for row in self._listed(pictures, limit=_PICTURES_READ, timeout=timeout) if row["work"]["value"] not in seen]
        if only is not None:
            found = only(found)
        by_maker: dict[str, int] = {}
        turns: list[tuple[int, int]] = []
        for place, row in enumerate(found):
            maker = row.get("maker", row["work"])["value"]
            turns.append((by_maker.get(maker, 0) // _EACH_MAKER, place))
            by_maker[maker] = by_maker.get(maker, 0) + 1
        return rows + [found[place] for place in sorted(place for _, place in sorted(turns)[:short])]

    def _titles(self, labels: Mapping[ItemId, str]) -> dict[ItemId, RegistryText]:
        """A title for each work, from the label the service gave it: the item itself where there is no English one.

        Those are asked about once more, together, for what they are called in any
        language: an English one under another tag; the title recorded on the work, which is in the language it was
        made in; then what it is called in that language, by what the work says of
        itself or else its maker's own; then in the languages of `_TITLES_ELSE`,
        and then in any. A museum's Caillebotte is *Portraits à la campagne* on
        its wall, and `UNTITLED` only where nobody has written anything.
        """
        nameless = sorted(work for work, label in labels.items() if label == work)
        titles = {work: RegistryText(label) for work, label in labels.items()}
        for batch in _batches(nameless):
            rows = self._select(f"""SELECT ?work ?label ?title ?language ?spoken WHERE {{
                  VALUES ?work {{ {" ".join(f"wd:{work}" for work in batch)} }}
                  {{ ?work rdfs:label ?label }}
                  UNION {{ ?work wdt:P1476 ?title }}
                  UNION {{ ?work wdt:P407/wdt:P218 ?language }}
                  UNION {{ ?work wdt:P170/wdt:P103/wdt:P218 ?spoken }}
                }}""")
            said: dict[str, list[Mapping[str, Any]]] = {}
            for row in rows:
                said.setdefault(_entity(row, "work"), []).append(row)
            titles.update((ItemId(work), _title(said.get(work, []))) for work in batch)
        return titles

    def _with_images(self, people: Sequence[tuple[ItemId, Mapping[str, Any]]], label: str) -> list[RegistrySimilar]:
        """People listed, each with a count of their works that have a free image: one more question, or none for nobody."""
        if not people:
            return []
        listed = " ".join(f"wd:{person}" for person, _ in people)
        seen = self._select(f"""SELECT ?person (COUNT(DISTINCT ?work) AS ?n) WHERE {{
              VALUES ?person {{ {listed} }}
              ?work wdt:P170 ?person ; wdt:P18 ?image .
            }} GROUP BY ?person""")
        images = {_qid(row, "person"): _integer(row, "n") or 0 for row in seen}
        return [
            RegistrySimilar(
                qid=person,
                name=RegistryText(_value(row, label)),
                sitelinks=_integer(row, "links") or 0,
                born=_integer(row, "born"),
                died=_integer(row, "died"),
                images=images.get(person, 0),
            )
            for person, row in people
        ]

    def _select(self, query: str, *, timeout: float | None = None) -> list[Mapping[str, Any]]:
        """Run one SELECT and return its bindings, or say why it could not be run.

        `timeout` overrides the client's for this one question; none keeps it.
        """
        # `USE_CLIENT_DEFAULT` is the argument's own default: the client's timeout.
        per_call = httpx.USE_CLIENT_DEFAULT if timeout is None else httpx.Timeout(timeout, connect=10.0)
        try:
            response = self._http.post(SPARQL_ENDPOINT, data={"query": query}, headers=self._headers, timeout=per_call)
        except httpx.HTTPError as exc:
            raise RegistryUnavailable(f"Wikidata could not be reached: {exc}") from exc
        if response.status_code != httpx.codes.OK:
            # A redirect lands here too, deliberately: see the module docstring.
            raise RegistryUnavailable(f"Wikidata answered HTTP {response.status_code}.")
        try:
            bindings = response.json()["results"]["bindings"]
        except (json.JSONDecodeError, KeyError, TypeError) as exc:
            raise RegistryUnavailable("Wikidata's answer was not the JSON results shape it documents.") from exc
        if not isinstance(bindings, list):
            raise RegistryUnavailable("Wikidata's answer carried no list of results.")
        return bindings


#: A topic's facts beyond its name: its years, and which of the kind roots sit
#: above it, by instance (`P31`) or by subclass (`P279`). The roots are asked for
#: by name from the item upwards; see the module docstring on why.
_ROOTS: Final[str] = ", ".join(f"wd:{qid}" for qid in sorted(_PERIOD_CLASSES | _MOVEMENT_CLASSES | {_VISUAL_ARTWORK}))
_TOPIC_FACTS: Final[str] = f"""OPTIONAL {{ ?item wdt:P580 ?s . BIND(YEAR(?s) AS ?start) }}
              OPTIONAL {{ ?item wdt:P582 ?e . BIND(YEAR(?e) AS ?end) }}
              OPTIONAL {{
                {{ ?item wdt:P31/wdt:P279* ?root . BIND("P31" AS ?via) }} UNION {{ ?item wdt:P279* ?root . BIND("P279" AS ?via) }}
                FILTER(?root IN ({_ROOTS}))
              }}"""


def _topic(item: ItemId, rows: Sequence[Mapping[str, Any]]) -> RegistryTopic:
    """One topic from the rows its facts arrived as: every combination of its years and the roots above it."""
    instance_of: set[str] = set()
    subclass_of: set[str] = set()
    starts: set[int] = set()
    ends: set[int] = set()
    for row in rows:
        root = _optional_qid(row, "root")
        if root is not None:
            (instance_of if row.get("via", {}).get("value") == "P31" else subclass_of).add(root)
        start, end = _integer(row, "start"), _integer(row, "end")
        if start is not None:
            starts.add(start)
        if end is not None:
            ends.add(end)
    found = set()
    # A start and an end alone make nothing a period: they let in exhibitions, a
    # war and *16th-century clothing*, and made Romanticism one. Every period a
    # person named is an instance of a period class (`wikidata-findings.md` § Topics).
    if instance_of & _PERIOD_CLASSES:
        found.add(TopicKind.PERIOD)
    if instance_of & _MOVEMENT_CLASSES:
        found.add(TopicKind.MOVEMENT)
    if _VISUAL_ARTWORK in subclass_of:
        found.add(TopicKind.MEDIUM)
    first = rows[0]
    return RegistryTopic(
        qid=item,
        label=RegistryText(_value(first, "itemLabel")),
        kinds=tuple(kind for kind in _KIND_ORDER if kind in found) or (TopicKind.SUBJECT,),
        description=RegistryText(_value(first, "description")) if "description" in first else None,
        # The widest span its statements give: a period recorded twice is the
        # whole of both.
        start=min(starts) if starts else None,
        end=max(ends) if ends else None,
    )


def _said_no(row: Mapping[str, Any], name: str) -> bool:
    """Whether the service answered a yes-or-no question in `row` with no: a missing or other answer is not a no."""
    return row.get(name, {}).get("value") == "false"


def _is_work(row: Mapping[str, Any]) -> bool:
    """Whether a row of a topic's facts says it is an instance of visual artwork: a work, not a topic."""
    return row.get("via", {}).get("value") == "P31" and _optional_qid(row, "root") == _VISUAL_ARTWORK


#: Every picture a work has, joined into its one row (`_picture_of` chooses).
_IMAGES: Final[str] = "(GROUP_CONCAT(DISTINCT STR(?image)) AS ?img)"


def _picture_of(row: Mapping[str, Any], title: str | None) -> CommonsFile | None:
    """A row's picture that shows the work, the first by name of those that do, so a page and a list agree; or None."""
    files = (_commons_file(url) for url in row.get("img", {}).get("value", "").split())
    return min((file for file in files if file is not None and _shows(file, title)), default=None)


def _shows(file: CommonsFile, title: str | None) -> bool:
    return shows_the_work(unquote(file.removeprefix(_FILE_PATH)), title)


#: Binds `?work` to a work of visual art: an instance of one of the ten classes.
_ARTWORK: Final[str] = f"?work wdt:P31 ?class . VALUES ?class {{ {' '.join(f'wd:{qid}' for qid in _ARTWORK_CLASSES)} }}"

#: Binds `?work` to a picture made to hang that has an image.
_PICTURE: Final[str] = (
    f"?work wdt:P18 ?pictured ; wdt:P31 ?class . VALUES ?class {{ {' '.join(f'wd:{qid}' for qid in PICTURE_CLASSES)} }}"
)

#: How many times over a movement's works are read, to choose the ones it is known
#: for: about a third of the best known by its artists were made outside its years
#: or belong to another of their movements (`wikidata-findings.md`).
_READ_FOR_A_MOVEMENT: Final[int] = 2

#: The kinds of topic whose list is brought up to `PICTURES_WANTED`. A medium's
#: works are all of one kind already. A period's ranking takes 7 to 26 seconds,
#: and a second scan of it would double that.
_BROUGHT_UP: Final[frozenset[TopicKind]] = frozenset({TopicKind.MOVEMENT, TopicKind.SUBJECT})

#: How many pictures are read to choose the ones a list is brought up with, and
#: how many one maker may have of them while there are others.
_PICTURES_READ: Final[int] = 100
_EACH_MAKER: Final[int] = 4

#: What a work is an instance of, with everything above it, and what it is made
#: of, as far as either tells its form (`library/forms.py`): joined in one value.
#: And whether it is itself a mural, a stamp or a photograph (`library/reproductions.py`).
#: Asked for by name from the item upwards, as a topic's kind is.
_SAID: Final[str] = "(GROUP_CONCAT(DISTINCT STR(?told)) AS ?said)"


def _told(work: str) -> str:
    """Binds `?told` to each telling thing `work` is or is made of, for `_SAID` to join."""
    telling = ", ".join(f"wd:{qid}" for qid in sorted(TELLING | TELLING_KINDS))
    return f"{{ {work} wdt:P31/wdt:P279* ?told }} UNION {{ {work} wdt:P186 ?told }} FILTER(?told IN ({telling}))"


def _form(row: Mapping[str, Any]) -> WorkForm:
    """What a row's work is, from the items `_SAID` joined."""
    return form_of(_said(row))


def _said(row: Mapping[str, Any]) -> frozenset[str]:
    return frozenset(said.rsplit("/", 1)[-1] for said in row.get("said", {}).get("value", "").split())


@dataclass(frozen=True, slots=True)
class _Pictured:
    """A work whose picture is to be looked into, and what tells whether it is odd (`may_be_something_else`)."""

    image: CommonsFile | None
    title: str
    year: int | None
    kinds: frozenset[str]


def _to_look_into(work: _Pictured) -> str | None:
    """The file Commons is asked about to tell whether a work's picture is of the work, or None where it is not asked.

    Not where there is no picture, and not of a work old enough to have one of its own.
    """
    if work.image is None or (work.year is not None and work.year < MAY_HAVE_NO_PICTURE_FROM):
        return None
    found = _COMMONS_FILE.match(work.image)
    return None if found is None else _file_title(unquote(found.group(1)))


def _title(rows: Sequence[Mapping[str, Any]]) -> RegistryText:
    """What a work with no English title is called, from everything it is called (`WikidataRegistry._titles`)."""
    called = {row["label"].get("xml:lang", ""): _value(row, "label") for row in rows if "label" in row}
    english = [called[language] for language in _ENGLISH_ELSE if language in called]
    own = sorted(_value(row, "title") for row in rows if "title" in row)
    if english or own:
        return RegistryText([*english, *own][0])
    languages = [
        *sorted(_value(row, "language") for row in rows if "language" in row),
        *sorted(_value(row, "spoken") for row in rows if "spoken" in row),
        *_TITLES_ELSE,
        *sorted(called),
    ]
    return next((RegistryText(called[language]) for language in languages if language in called), UNTITLED)


def _maker_named(row: Mapping[str, Any]) -> str | None:
    """The name of a search hit's maker, or None where it has none anybody can read."""
    maker = _optional_qid(row, "creator")
    name = None if maker is None else _value(row, "creatorLabel")
    return None if name == maker else name


def _pictured(work: ItemId, row: Mapping[str, Any], title: str) -> _Pictured:
    """A row's work as `_doubted` reads one."""
    return _Pictured(image=_picture_of(row, title), title=title, year=_earliest(_row_years(work, row)), kinds=_said(row))


def _topic_work(
    work: ItemId,
    row: Mapping[str, Any],
    title: RegistryText,
    year: int | None,
    *,
    doubted: bool | None = False,
    creators: tuple[RegistryCreator, ...] = (),
    creator_unknown: bool = False,
) -> RegistryTopicWork:
    """One ranked work from its row and its checked year; its makers are a second answer's, so a first stage has none."""
    return RegistryTopicWork(
        qid=work,
        title=title,
        sitelinks=_integer(row, "links") or 0,
        year=year,
        image=_picture_of(row, title),
        image_doubted=doubted,
        creators=creators,
        creator_unknown=creator_unknown,
        form=_form(row),
    )


def _works_in(topic: RegistryTopic, *, artwork: str = _ARTWORK) -> str | None:
    """The pattern binding `?work` to the topic's works of visual art, by its kind; None for a period with no years.

    `artwork` is what makes one a work of visual art, or `_PICTURE` for a picture that can be seen.
    """
    item = _require_qid(topic.qid)
    match topic.kind:
        case TopicKind.MOVEMENT:
            # `P135` sits on artists far more than on works (`wikidata-findings.md` § Topics).
            # Both, because a work can be said to be in a movement its maker is not.
            within = " ".join(f"wd:{part}" for part in (item, *parts_of(item)))
            return f"""VALUES ?movement {{ {within} }}
                       {{ ?maker wdt:P135 ?movement . ?work wdt:P170 ?maker }} UNION {{ ?work wdt:P135 ?movement }} {artwork}"""
        case TopicKind.PERIOD:
            if topic.start is None or topic.end is None:
                return None
            # Read as a range of the inception index, which the hint allows. A
            # filter on YEAR() over the works of art timed out at a minute for
            # the 16th century; the range answered in 7 to 26 seconds for a
            # century, a decade and the Dutch Golden Age, and still took 50 s or
            # more for the Belle Époque and the Edo period (`wikidata-findings.md`).
            return (
                "?work wdt:P571 ?made . hint:Prior hint:rangeSafe true . "
                f"FILTER(?made >= {_instant(topic.start)} && ?made < {_instant(topic.end + 1)}) {artwork}"
            )
        case TopicKind.MEDIUM:
            # A kind of work is itself the class, and is often not one of the ten.
            return f"?work wdt:P31 wd:{item} ."
        case TopicKind.SUBJECT:
            return f"{{ ?work wdt:P180 wd:{item} }} UNION {{ ?work wdt:P136 wd:{item} }} {artwork}"


def _within(topic: RegistryTopic, year: int) -> bool:
    """Whether `year` is one of the period's, as `_works_in` reads its range of the inception index."""
    return topic.start is not None and topic.end is not None and topic.start <= year <= topic.end


def _instant(year: int) -> str:
    """The first moment of `year` as a SPARQL dateTime, the form the inception index holds."""
    year = int(year)
    return f'"{"-" if year < 0 else ""}{abs(year):04d}-01-01T00:00:00Z"^^xsd:dateTime'


#: The years of a work's makers' lives, aggregated over its rows from `_makers_lived`.
_LIVES: Final[str] = "(MIN(YEAR(?born)) AS ?bornYear) (MAX(YEAR(?died)) AS ?diedYear)"

#: Every distinct inception year of a work, joined into its one row (`_years`
#: reads them back). Not their MIN: the earliest may be the implausible one, and
#: a later one the year to believe, so each is judged in Python. As strings,
#: because SPARQL 1.1 joins literals.
_INCEPTIONS: Final[str] = f'(GROUP_CONCAT(DISTINCT STR(YEAR(?inception)); separator="{_SEPARATOR}") AS ?year)'


def _lived(work: str, prop: str, name: str) -> str:
    """Binds `?<name>` to a maker of `work`'s date of `prop` (birth or death), where it is known to the year."""
    return (
        f"{work} wdt:P170/p:{prop}/psv:{prop} ?{name}At . "
        f"?{name}At wikibase:timePrecision ?{name}Precision ; wikibase:timeValue ?{name} . "
        f"FILTER(?{name}Precision >= {_YEAR_PRECISION})"
    )


def _makers_lived(work: str) -> str:
    """Binds `?born` and `?died` to each of `work`'s makers' dates, where known, for `_LIVES` to aggregate."""
    return f'OPTIONAL {{ {_lived(work, "P569", "born")} }} OPTIONAL {{ {_lived(work, "P570", "died")} }}'


def _believed_years(work: ItemId, years: Iterable[int], born: int | None, died: int | None) -> frozenset[int]:
    """Those of a work's inception `years` that are plausible against its makers' lives.

    A work can carry several inceptions, and the earliest is no likelier to be
    the right one, so each is judged. What is passed over is logged with the
    work's QID: as `registry.year_implausible` when nothing is left, so the
    work's year is unknown, and as `registry.inception_passed_over` when a
    believed year still stands.
    """
    asked = set(years)
    this_year = ambient.now().year
    believed = frozenset(year for year in asked if plausible_year(year, born=born, died=died, this_year=this_year) is not None)
    rejected = sorted(asked - believed)
    if rejected and believed:
        log.info(
            "an implausible inception from Wikidata is passed over for a believed one",
            extra={
                "event": "registry.inception_passed_over",
                "qid": work,
                "kept": min(believed),
                "rejected": rejected,
                "born": born,
                "died": died,
            },
        )
    elif rejected:
        log.info(
            "an implausible inception year from Wikidata is treated as unknown",
            extra={
                "event": "registry.year_implausible",
                "qid": work,
                "year": rejected[0],
                "rejected": rejected,
                "born": born,
                "died": died,
            },
        )
    return believed


def _earliest(years: frozenset[int]) -> int | None:
    """A work's year: the earliest of its believed inceptions, or unknown when none is."""
    return min(years) if years else None


def _row_years(work: ItemId, row: Mapping[str, Any]) -> frozenset[int]:
    """A row's believed inceptions (`_INCEPTIONS`), checked against the makers' lives the same row aggregates (`_LIVES`)."""
    return _believed_years(work, _years(row, "year"), _integer(row, "bornYear"), _integer(row, "diedYear"))


def _years(row: Mapping[str, Any], name: str) -> set[int]:
    """The years `_INCEPTIONS` joined into one value; a part that is not a year is left out, as `_integer` leaves it."""
    found: set[int] = set()
    for part in row.get(name, {}).get("value", "").split(_SEPARATOR):
        try:
            found.add(int(float(part)))
        except ValueError:
            continue
    return found


def _believed_centuries(rows: Sequence[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    """`topics_of`'s rows without a century reached from an implausible year.

    A work's makers' lives arrive as rows of their own, one date each, and each
    century row carries the year that chose it, so lives and years are gathered
    per work before any century row is judged: once per work, as a work's own
    page judges its inceptions (`_believed_years`).
    """
    born: dict[ItemId, int] = {}
    died: dict[ItemId, int] = {}
    years: dict[ItemId, set[int]] = {}
    for row in rows:
        item = ItemId(_entity(row, "item"))
        if (year := _integer(row, "bornYear")) is not None:
            born[item] = min(year, born.get(item, year))
        if (year := _integer(row, "diedYear")) is not None:
            died[item] = max(year, died.get(item, year))
        if "period" in row and (year := _integer(row, "year")) is not None:
            years.setdefault(item, set()).add(year)
    believed = {item: _believed_years(item, its, born.get(item), died.get(item)) for item, its in years.items()}
    kept: list[Mapping[str, Any]] = []
    for row in rows:
        year = _integer(row, "year")
        if "period" in row and year is not None and year not in believed[ItemId(_entity(row, "item"))]:
            continue
        kept.append(row)
    return kept


#: The variables `topics_of` binds for a work, and the kind each route gives.
_WORK_ROUTES: Final[Mapping[str, TopicKind]] = {
    "period": TopicKind.PERIOD,
    "subject": TopicKind.SUBJECT,
    "medium": TopicKind.MEDIUM,
    "movement": TopicKind.MOVEMENT,
}


def _collect(
    rows: Sequence[Mapping[str, Any]],
    asked: set[str],
    into: dict[ItemId, set[RegistryTopicRef]],
    routes: Mapping[str, TopicKind],
) -> None:
    for row in rows:
        item = _qid(row, "item")
        if item not in asked:
            # As in `works_by_identifier`: an item not asked about is not a key.
            continue
        for name, kind in routes.items():
            topic = _optional_qid(row, name)
            # An unknown value ("depicts: somebody") is no topic.
            if topic is not None:
                into.setdefault(item, set()).add(
                    RegistryTopicRef(
                        qid=topic, label=RegistryText(_value(row, f"{name}Label")), kind=kind, works=_integer(row, "works") or 0
                    )
                )


def _sorted_refs(found: Mapping[ItemId, set[RegistryTopicRef]]) -> dict[ItemId, tuple[RegistryTopicRef, ...]]:
    """Each item's topics in the order a page lists them, without any that has no name in a language this reads.

    The label service gives such a topic's own number for its name, and *Q66686028*
    stood among the subjects of the Great Wave.
    """
    order = {kind: index for index, kind in enumerate(_KIND_ORDER)}
    named = {item: [ref for ref in refs if not QID.match(ref.label)] for item, refs in sorted(found.items())}
    return {
        item: tuple(sorted(refs, key=lambda ref: (order[ref.kind], ref.label.casefold(), ref.qid)))
        for item, refs in named.items()
        if refs
    }


def _inventory(collection: ItemId, numbers: set[tuple[str, ItemId | None]], *, single: bool) -> RegistryText | None:
    """The number this collection gives the work: the one qualified with it, or an unqualified one if it is the only holder."""
    for number, at in sorted(numbers, key=lambda pair: pair[0]):
        if at == collection or (at is None and single):
            return RegistryText(number)
    return None


def _batches(values: Sequence[str]) -> Iterator[Sequence[str]]:
    for start in range(0, len(values), BATCH):
        yield values[start : start + BATCH]


def _literal(text: str) -> str:
    """`text` as a SPARQL string literal: quoted, with what could end it escaped."""
    escaped = text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n").replace("\r", "\\r")
    return f'"{escaped}"'


def _require_qid(qid: str) -> ItemId:
    if not QID.match(qid):
        raise ValueError(f"{qid!r} is not a Wikidata item id.")
    return ItemId(qid)


def _value(row: Mapping[str, Any], name: str) -> str:
    try:
        return str(row[name]["value"])
    except (KeyError, TypeError) as exc:
        raise RegistryUnavailable(f"A Wikidata result had no {name!r}.") from exc


def _qid(row: Mapping[str, Any], name: str) -> ItemId:
    """The QID at the end of an entity URI; a row without one is the service's mistake, and raises."""
    candidate = _entity(row, name)
    if QID.match(candidate):
        return ItemId(candidate)
    raise RegistryUnavailable(f"A Wikidata result's {name!r} was not an item: {candidate!r}.")


def _optional_qid(row: Mapping[str, Any], name: str) -> ItemId | None:
    """The QID at the end of an entity URI, or None for an absent value or one that is not an item (an unknown creator)."""
    if name not in row:
        return None
    candidate = _entity(row, name)
    return ItemId(candidate) if QID.match(candidate) else None


def _entity(row: Mapping[str, Any], name: str) -> str:
    return _value(row, name).rsplit("/", 1)[-1]


def _work_page(url: str) -> WorkPage | None:
    """`url` when it is an `http(s)` address with a host and nothing a URL cannot carry; else None.

    The only check a work page gets, because nothing here sends one to the browser
    (`WorkPage`). A value no reader could fetch, or one that would log as more
    than one line, is dropped here rather than stored.
    """
    if len(url) > _PAGE_URL_MAX or any(character <= " " or character == "\x7f" for character in url):
        return None
    try:
        parts = urlsplit(url)
    except ValueError:
        return None
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return None
    return WorkPage(url)


def _file_title(name: str) -> str:
    """A file's name as Commons titles its page: spaces for underscores, and its first letter a capital."""
    spaced = f"File:{' '.join(name.replace('_', ' ').split())}"
    return spaced[:5] + spaced[5:6].upper() + spaced[6:]


def _commons_file(url: str | None) -> CommonsFile | None:
    """A Commons file URL, made `https`, or None for anything else the registry offered as an image."""
    found = _COMMONS_FILE.match(url or "")
    return None if found is None else CommonsFile(f"{_FILE_PATH}{found.group(1)}")


def commons_file_named(name: str) -> CommonsFile:
    """The file called `name` on Commons, as the registry's own answers address one."""
    return CommonsFile(f"{_FILE_PATH}{quote(name, safe='')}")


def _measured(prop: str, name: str) -> str:
    """The clause reading one dimension of a work as `?name`, in metres.

    Only the best-ranked statements (`wikibase:BestRank`, which is what `wdt:`
    reads), and none whose *applies to part* (`P518`) is what surrounds the work
    (`_AROUND`). Other parts are the work's own: a painting's height is most
    often recorded as the canvas's. `psn:` is the value Wikidata has already
    normalised to metres, so no unit is read here; a value in a unit with no
    metric equivalent has none and is left out.
    """
    return f"""OPTIONAL {{ ?work p:{prop} ?{name}Said . ?{name}Said a wikibase:BestRank ;
                           psn:{prop}/wikibase:quantityAmount ?{name} .
                         FILTER NOT EXISTS {{ ?{name}Said pq:P518 ?{name}Part . FILTER(?{name}Part IN ({_AROUND})) }} }}"""


def _centimetres(rows: Sequence[Mapping[str, Any]], name: str) -> float | None:
    """The one measurement `?name` holds across a work's rows, in centimetres to the millimetre.

    None when there is none, or more than one: the rows repeat a measurement once
    per combination of the work's other facts, so it is the distinct values that
    count, and two of them disagree.
    """
    metres: set[float] = set()
    for row in rows:
        if name not in row:
            continue
        try:
            value = float(_value(row, name))
        except ValueError:
            continue
        if value > 0:
            metres.add(value)
    if len(metres) != 1:
        return None
    return round(next(iter(metres)) * 100, 1)


def _sure_year(person: ItemId, prop: str, name: str) -> str:
    """Binds `?<name>` to a person's best-ranked year of `prop`, where it is known to the year and not marked unsure."""
    return (
        f"wd:{person} p:{prop} ?said . ?said a wikibase:BestRank ; psv:{prop} ?at . "
        f"?at wikibase:timePrecision ?known ; wikibase:timeValue ?day . "
        f"FILTER(?known >= {_YEAR_PRECISION}) FILTER NOT EXISTS {{ ?said pq:P1480 ?unsure }} BIND(YEAR(?day) AS ?{name})"
    )


def _only_year(rows: Sequence[Mapping[str, Any]], name: str) -> int | None:
    """The one year these rows give, of the common era and not still to come; None for none, or for two."""
    years = {_integer(row, name) for row in rows if name in row}
    if len(years) != 1:
        return None
    (year,) = years
    return year if year is not None and 0 < year <= ambient.now().year else None


def _year_of(row: Mapping[str, Any], name: str, precision: str) -> int | None:
    """The year a time value names, where it is known at least to the year and is of the common era."""
    known = _integer(row, precision)
    found = _DATED.match(row.get(name, {}).get("value", ""))
    if known is None or known < _YEAR_PRECISION or found is None:
        return None
    return int(found.group(1)) or None


def _made(
    work: ItemId, rows: Sequence[Mapping[str, Any]], born: int | None, died: int | None
) -> tuple[int | None, int | None, bool]:
    """When a work was made, as `(year, last year, circa)`, or three nothings where no statement says.

    A statement is read by its bounds where it has exactly one of each, else by
    its own year. One known only to its decade or century says nothing, and so
    does one qualified as anything but "circa" ("presumably"), and one whose years
    are outside its makers' lives.

    **Of several, the earliest, and with it all the years a statement gives that
    begins there**: "1942" and "1942 to 1943" is one picture begun and finished.
    Two that differ are two opinions, and the lists and the work's page show the
    earlier (`_earliest`): a work that was *The Lovers, 1928* where it was found
    is the same once it is kept, and not a picture nobody could date.
    """
    said: dict[str, list[Mapping[str, Any]]] = {}
    for row in rows:
        if "dated" in row:
            said.setdefault(_value(row, "dated"), []).append(row)
    readings = {reading for statement in said.values() if (reading := _reading(statement)) is not None}
    years = {year for start, end, _circa in readings for year in (start, end) if year is not None}
    believed = _believed_years(work, years, born, died) if years else frozenset()
    stand = [reading for reading in readings if {reading[0], reading[1] or reading[0]} <= believed]
    if not stand:
        return None, None, False
    first = min(start for start, _end, _circa in stand)
    begun = [reading for reading in stand if reading[0] == first]
    last = max(end or start for start, end, _circa in begun)
    return first, None if last == first else last, any(circa for _start, _end, circa in begun)


def _reading(statement: Sequence[Mapping[str, Any]]) -> tuple[int, int | None, bool] | None:
    """One inception statement's rows as `(year, last year, circa)`, or None where it does not say."""
    certainties = {_optional_qid(row, "certainty") for row in statement if "certainty" in row}
    if certainties - {_CIRCA}:
        return None
    starts = {_year_of(row, "from", "fromPrecision") for row in statement if "from" in row}
    ends = {_year_of(row, "to", "toPrecision") for row in statement if "to" in row}
    if starts or ends:
        start, end = (bound.pop() if len(bound) == 1 else None for bound in (starts, ends))
        if start is None or end is None or end < start:
            return None
        return (start, None if end == start else end, bool(certainties))
    year = _year_of(statement[0], "time", "precision")
    return None if year is None else (year, None, bool(certainties))


def _made_of(rows: Sequence[Mapping[str, Any]]) -> tuple[tuple[RegistryText, ...], tuple[RegistryText, ...]]:
    """A work's materials and its supports, each by name.

    A support is what a statement says is one, or a material that is nothing else
    beside another (`_SUPPORTS`). One with no readable name is left out with the
    rest: "oil paint" alone, of a work on something unnamed, would be half a line.
    """
    materials: dict[ItemId, RegistryText] = {}
    marked: set[ItemId] = set()
    for row in rows:
        material = _optional_qid(row, "material")
        if material is None:
            continue
        name = _value(row, "materialLabel")
        if QID.match(name):
            return (), ()
        materials[material] = RegistryText(name)
        if row.get("support", {}).get("value") == "true":
            marked.add(material)
    supports = marked or (materials.keys() & _SUPPORTS)
    made_with = tuple(sorted(name for material, name in materials.items() if material not in supports))
    return made_with, tuple(sorted(materials[material] for material in supports)) if made_with else ()


def _nationality(rows: Sequence[Mapping[str, Any]]) -> RegistryText | None:
    """The one word every country of a person's gives its people, or None: a citizen of two has no single answer."""
    countries: dict[str, set[str]] = {}
    for row in rows:
        if "country" in row:
            words = countries.setdefault(_value(row, "country"), set())
            if "demonym" in row:
                words.add(_value(row, "demonym"))
    named = {_adjective(words) for words in countries.values()}
    if len(named) != 1:
        return None
    (word,) = named
    return None if word is None else RegistryText(word)


def _adjective(words: set[str]) -> str | None:
    """Of a country's words for its people, the one that also describes them: "Danish", not "Dane"."""
    if len(words) == 1:
        return next(iter(words))
    adjectives = [word for word in words if _ADJECTIVE.search(word) and not _A_PERSON.search(word)]
    return adjectives[0] if len(adjectives) == 1 else None


def _integer(row: Mapping[str, Any], name: str) -> int | None:
    if name not in row:
        return None
    try:
        return int(float(_value(row, name)))
    except ValueError:
        return None
