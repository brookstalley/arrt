"""Every built-in plugin, built as the host builds it on the tap, tells Heresay what its label says and nothing else.

One scenario per `arrt.sources` entry point, the symbol that names the set, so a
plugin added there without one fails here by name. Each scenario builds the
plugin from its own factory with a `SourceContext` carrying the tap, reads a work
through the plugin's own reader (or finder, for a plugin with no reader) against
recorded answers from its museum, and checks the queue the tap wrote. A plugin
that stopped building its clients on the host's transport would leave the mock
museum unasked through the tap, and fail here.
"""

import functools
import importlib.metadata
import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import quote

import httpx
import pytest
from fakes import FakeRegistry
from heresay_museum import INSTANT, Chunked

from arrt.library.heresay import registry as registry_label
from arrt.library.heresay.tap import TellingTransport
from arrt.library.registry import CommonsFile, ItemId, RegistryCreator, RegistryText, RegistryWork, WorkPage
from arrt.library.registry import wikidata as registry_wikidata
from arrt.library.sources import (
    API_VERSION,
    Declined,
    ImageQuery,
    OutgoingRequest,
    SourceContext,
    SourceParts,
    TellFetch,
    TellSearch,
    artic,
    nga,
)
from arrt.library.sources.plugin import SourcePlugin
from arrt.persistence.heresay_outbox import Kind, Outbox

FIXTURES = Path(__file__).parent.parent / "fixtures"

#: Every variable a built-in reads, set to a value no request may carry, so a
#: label that told a request carrying one would show in the queue.
MARKER = "marker-7f3a9c"
ENVIRON = {
    "ARTIC_USER_AGENT": f"arrt-test ({MARKER}@example.org)",
    "WIKIDATA_USER_AGENT": f"arrt-test ({MARKER})",
    "SMITHSONIAN_API_KEY": f"{MARKER}-smithsonian",
}

ENTRY_POINTS = {entry.name: entry for entry in importlib.metadata.entry_points(group="arrt.sources")}


@pytest.fixture
def outbox(tmp_path):
    box = Outbox(tmp_path / "heresay" / "outbox.sqlite", now=lambda: INSTANT)
    yield box
    box.close()


def queued(outbox: Outbox) -> list:
    return list(outbox.next_waiting(500))


def recorded(path: str, content_type: str = "application/json") -> httpx.Response:
    """A recorded answer, streamed in small chunks as a museum's arrives."""
    return httpx.Response(200, stream=Chunked((FIXTURES / path).read_bytes()), headers={"content-type": content_type})


class Recorded:
    """A museum that answers each address it was recorded at, and keeps every request it received.

    An address is matched whole first, then without its query, so a SPARQL
    endpoint answers whatever was asked of it.
    """

    def __init__(self, routes: Mapping[str, Callable[[], httpx.Response]]) -> None:
        self._routes = routes
        self.received: list[httpx.Request] = []
        #: The addresses answered as an image: every one the recording does not hold.
        self.images: list[str] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        request.read()
        self.received.append(request)
        url = str(request.url)
        answer = self._routes.get(url) or self._routes.get(str(request.url.copy_with(query=None)))
        if answer is None:
            # An image, a tile or a preview: never text, so never told.
            self.images.append(url)
            return httpx.Response(200, content=b"\xff\xd8\xff", headers={"content-type": "image/jpeg"})
        return answer()


def _commons_work() -> FakeRegistry:
    starry = "Van Gogh - Starry Night - Google Art Project.jpg"
    work = RegistryWork(
        qid=ItemId("Q45585"),
        title=RegistryText("The Starry Night"),
        sitelinks=100,
        image=CommonsFile(f"https://commons.wikimedia.org/wiki/Special:FilePath/{quote(starry)}"),
        creators=(RegistryCreator(qid=ItemId("Q5582"), name=RegistryText("Vincent van Gogh")),),
    )
    return FakeRegistry(works={"Q45585": work})


COMMONS_INFO = (
    "https://commons.wikimedia.org/w/api.php?action=query&format=json&formatversion=2&prop=imageinfo"
    "&iiprop=size%7Curl%7Cmime%7Cextmetadata&iiextmetadatafilter=Copyrighted%7CLicenseShortName"
    "&iiurlwidth={width}&titles=File%3AVan+Gogh+-+Starry+Night+-+Google+Art+Project.jpg"
)

#: The search for the files marked as the work's reproductions (P6243), answered as
#: Commons answers one matching nothing. It names no file, so it is asked and not told.
COMMONS_REPRODUCTIONS = (
    "https://commons.wikimedia.org/w/api.php?action=query&format=json&formatversion=2&generator=search"
    "&gsrsearch=haswbstatement%3AP6243%3DQ45585&gsrnamespace=6&gsrlimit=10&prop=imageinfo"
    "&iiprop=size%7Curl%7Cmime%7Cextmetadata&iiextmetadatafilter=Copyrighted%7CLicenseShortName&iiurlwidth=3840"
)

MET_OBJECT = "https://collectionapi.metmuseum.org/public/collection/v1/objects/436535"
SMK_OBJECT = "https://api.smk.dk/api/v1/art/?object_number=KMS1&lang=en"
NAVIGART_RECORD = "https://api.navigart.fr/14/artworks/140000000027457"
YALE_MANIFEST = "https://manifests.collections.yale.edu/yuag/obj/12507"
YALE_INFO = "https://images.collections.yale.edu/iiif/2/yuag:3b072179-2fc7-42bc-87cc-9ee4d782b270/info.json"
GETTY_SPARQL = "https://data.getty.edu/museum/collection/sparql"
GETTY_RECORD = "https://data.getty.edu/museum/collection/object/c88b3df0-de91-4f5b-a9ef-7b2b9a6d8abb"
GETTY_MANIFEST = "https://media.getty.edu/iiif/manifest/3/53be857e-41e8-4198-b45d-2e0f52d3051b"
GETTY_INFO = "https://media.getty.edu/iiif/image/8c255d80-7382-46db-9fa8-892c0d37247e/info.json"
RIJKS_RECORDS = ("https://id.rijksmuseum.nl/200100873", "https://id.rijksmuseum.nl/202100873")
RIJKS_DIGITAL = "https://id.rijksmuseum.nl/500658470110110757597"
RIJKS_INFO = "https://iiif.micr.io/NYkLJ/info.json"
SMITHSONIAN_RECORD = "https://api.si.edu/openaccess/api/v1.0/content/edanmdm:hmsg_83.96"
ARTIC_INFO = "https://www.artic.edu/iiif/2/2d484387-2509-5e8e-2c43-22f9981972eb/info.json"
CLEVELAND_RECORD = "https://openaccess-api.clevelandart.org/api/artworks/1922.1133"
VAM_RECORD = "https://api.vam.ac.uk/v2/object/O56227"
VAM_INFO = "https://framemark.vam.ac.uk/collections/2015HW5093/info.json"
NGA_FILES = tuple(f"{nga.DATA_URL}{name}" for name in ("published_images.csv", "objects.csv"))


@dataclass(frozen=True)
class Scenario:
    """One plugin's read, the answers its museum gave, and what the queue holds after it."""

    routes: Mapping[str, Callable[[], httpx.Response]]
    read: Callable[[SourceParts], object]
    #: The fetches told, as (`url_requested`, audience), in the order they were read.
    told: list[tuple[str, str]]
    registry: Callable[[], object] | None = None
    #: Text the plugin reads that its label must leave untold, with what it is.
    untold: Mapping[str, str] = field(default_factory=dict)
    #: Whether the plugin makes requests of its own; one asking only the registry makes none.
    asks: bool = True


SCENARIOS: Mapping[str, Scenario] = {
    "artic": Scenario(
        routes={
            "https://api.artic.edu/api/v1/artworks/27992": lambda: recorded("artic/object_27992_record.json"),
            # The image service's answer names sizes, not the object, so it is asked and not told.
            ARTIC_INFO: lambda: recorded("iiif/info_v2_artic.json"),
        },
        read=lambda parts: parts.reader.read("https://www.artic.edu/artworks/27992/a-sunday-on-la-grande-jatte-1884"),
        told=[("https://api.artic.edu/api/v1/artworks/27992", "world")],
    ),
    "commons": Scenario(
        routes={
            COMMONS_INFO.format(width=3840): lambda: recorded("commons/starry_night_3840.json"),
            COMMONS_INFO.format(width=960): lambda: recorded("commons/starry_night_960.json"),
            COMMONS_REPRODUCTIONS: lambda: recorded("commons/p6243_none.json"),
        },
        read=lambda parts: parts.finder.find_images(ImageQuery(title="The Starry Night", qid=ItemId("Q45585"))),
        told=[(COMMONS_INFO.format(width=3840), "world"), (COMMONS_INFO.format(width=960), "world")],
        registry=_commons_work,
    ),
    "wikidata": Scenario(
        routes={},
        read=lambda parts: parts.finder.find_images(ImageQuery(title="Irises", qid=ItemId("Q2282256"))),
        told=[],
        registry=lambda: FakeRegistry(
            pages={ItemId("Q2282256"): [WorkPage("https://www.getty.edu/art/collection/object/103JNH")]}
        ),
        asks=False,
    ),
    "met": Scenario(
        routes={MET_OBJECT: lambda: recorded("met/object_436535_wheat_field.json")},
        read=lambda parts: parts.reader.read(MET_OBJECT),
        told=[(MET_OBJECT, "world")],
    ),
    "smk": Scenario(
        routes={SMK_OBJECT: lambda: recorded("smk/object_KMS1_fall_of_the_titans.json")},
        read=lambda parts: parts.reader.read("https://open.smk.dk/artwork/image/KMS1"),
        told=[(SMK_OBJECT, "world")],
    ),
    "navigart": Scenario(
        routes={NAVIGART_RECORD: lambda: recorded("navigart/artwork_14_140000000027457_rythme_couleur_in_copyright.json")},
        read=lambda parts: parts.reader.read("https://www.navigart.fr/fnac/artwork/140000000027457"),
        told=[(NAVIGART_RECORD, "world")],
    ),
    "nga": Scenario(
        routes={
            url: functools.partial(recorded, f"nga/{url.rsplit('/', 1)[1]}", "text/plain; charset=utf-8") for url in NGA_FILES
        },
        read=lambda parts: parts.reader.read("https://www.nga.gov/collection/art-object-page.1185.html"),
        told=[],
        untold=dict.fromkeys(NGA_FILES, "the open data's CSV, until Heresay #47"),
    ),
    "yale": Scenario(
        routes={
            YALE_MANIFEST: lambda: recorded("yale/manifest_yuag_12507_night_cafe.json"),
            YALE_INFO: lambda: recorded("yale/info_yuag_night_cafe.json"),
        },
        read=lambda parts: parts.reader.read("https://artgallery.yale.edu/collections/objects/12507"),
        told=[(YALE_MANIFEST, "world")],
        untold={YALE_INFO: "an image service's description"},
    ),
    "getty": Scenario(
        routes={
            GETTY_SPARQL: lambda: recorded("getty/sparql_slugs.json", "application/sparql-results+json"),
            GETTY_RECORD: lambda: recorded("getty/record_irises.json", "application/ld+json"),
            GETTY_MANIFEST: lambda: recorded("getty/manifest_irises.json", "application/ld+json"),
            GETTY_INFO: lambda: recorded("getty/info_irises.json"),
        },
        read=lambda parts: parts.reader.read("https://www.getty.edu/art/collection/object/103JNH"),
        # The endpoint's URL carries the query this plugin wrote, so it is told as
        # Arrt's own; it is matched below by its address without the query.
        told=[(GETTY_SPARQL, "product"), (GETTY_RECORD, "world"), (GETTY_MANIFEST, "world")],
        untold={GETTY_INFO: "an image service's description"},
    ),
    "rijksmuseum": Scenario(
        routes={
            RIJKS_RECORDS[0]: lambda: recorded("rijksmuseum/record_elsken_in_copyright.json", "application/ld+json"),
            RIJKS_RECORDS[1]: lambda: recorded("rijksmuseum/visualitem_elsken_in_copyright.json", "application/ld+json"),
            RIJKS_DIGITAL: lambda: recorded("rijksmuseum/digital_elsken_in_copyright.json", "application/ld+json"),
            RIJKS_INFO: lambda: recorded("rijksmuseum/info_elsken_in_copyright.json"),
        },
        read=lambda parts: parts.reader.read(RIJKS_RECORDS[0]),
        told=[(RIJKS_RECORDS[0], "world"), (RIJKS_RECORDS[1], "world"), (RIJKS_DIGITAL, "world")],
        untold={RIJKS_INFO: "an image service's description"},
    ),
    "cleveland": Scenario(
        routes={CLEVELAND_RECORD: lambda: recorded("cleveland/record_1922.1133_bellows_stag_at_sharkeys.json")},
        read=lambda parts: parts.reader.read("https://www.clevelandart.org/art/1922.1133"),
        told=[(CLEVELAND_RECORD, "world")],
    ),
    "vam": Scenario(
        routes={
            VAM_RECORD: lambda: recorded("vam/record_O56227_constable_salisbury.json"),
            VAM_INFO: lambda: recorded("vam/info_2015HW5093_constable_salisbury.json", "application/ld+json"),
        },
        read=lambda parts: parts.reader.read("https://collections.vam.ac.uk/item/O56227/"),
        told=[(VAM_RECORD, "world")],
        untold={VAM_INFO: "an image service's description"},
    ),
    "smithsonian": Scenario(
        routes={SMITHSONIAN_RECORD: lambda: recorded("smithsonian/content_hmsg_83_96_wrestlers.json")},
        read=lambda parts: parts.reader.read("https://www.si.edu/object/hmsg_83.96"),
        told=[(SMITHSONIAN_RECORD, "world")],
    ),
}


def _without_query(url: str) -> str:
    return str(httpx.URL(url).copy_with(query=None))


def built_on_a_tap(name: str, outbox: Outbox, museum: Recorded, tmp_path: Path, monkeypatch) -> SourceParts:
    """The plugin `name` names, from its entry point and its own factory, on a tap over `museum`."""
    plugin = ENTRY_POINTS[name].load()
    assert isinstance(plugin, SourcePlugin)
    scenario = SCENARIOS[name]
    if name == "nga":
        # The copy of the open data is kept by a timer and dated by a clock; both are
        # held still, so the catalogue reads once and arms nothing.
        monkeypatch.setattr(
            nga, "NgaCatalogue", functools.partial(nga.NgaCatalogue, clock=lambda: 1.8e9, schedule=lambda d, c: None)
        )
    tap = TellingTransport(
        source=name,
        label=plugin.tells or (lambda request: None),
        outbox=outbox,
        inner=httpx.MockTransport(museum),
        now=lambda: INSTANT,
        monotonic=lambda: 100.0,
    )
    parts = plugin.create(
        SourceContext(
            environ=ENVIRON,
            user_agent=f"arrt-test ({MARKER})",
            preview_max_bytes=1 << 20,
            registry=scenario.registry() if scenario.registry else FakeRegistry(),
            data_dir=tmp_path / "sources" / name,
            transport=tap,
        )
    )
    assert isinstance(parts, SourceParts), parts
    return parts


def test_every_built_in_has_a_scenario_here():
    assert set(SCENARIOS) == set(ENTRY_POINTS)


@pytest.mark.parametrize("name", sorted(ENTRY_POINTS))
def test_a_read_through_each_built_in_tells_its_records_with_their_audience_and_nothing_else(name, outbox, tmp_path, monkeypatch):
    scenario = SCENARIOS[name]
    museum = Recorded(scenario.routes)
    plugin = ENTRY_POINTS[name].load()
    parts = built_on_a_tap(name, outbox, museum, tmp_path, monkeypatch)

    scenario.read(parts)

    assert plugin.api_major == API_VERSION[0]
    if scenario.asks:
        # Every request reached the museum through the tap: the plugin built its
        # clients on the host's transport.
        assert museum.received, f"{name} asked its museum nothing through the host's transport"
    else:
        assert museum.received == []
    items = queued(outbox)
    assert all(item.kind is Kind.FETCH for item in items)
    told = [(item.payload["url_requested"], item.payload["witness_audience"]) for item in items]
    assert [(_without_query(url) if audience == "product" else url, audience) for url, audience in told] == scenario.told
    for item in items:
        assert item.payload["reader"] == f"arrt-{name}"
        assert item.payload["outcome"] == "read"
        assert item.payload["url_requested"] in {str(r.url) for r in museum.received}
    asked = {str(request.url) for request in museum.received}
    for url, what in scenario.untold.items():
        assert url in asked, f"{name} never read {what}, so its being untold proves nothing"
    assert MARKER not in json.dumps([item.payload for item in items])
    # Whatever the tap's own rule that only text is told, no label marks an
    # image, a tile or a preview its plugin read.
    assert [url for url in museum.images if plugin.tells and plugin.tells(OutgoingRequest(method="GET", url=url))] == []


# -- each museum's search ----------------------------------------------------------


def search_routes() -> dict[str, Callable[[], httpx.Response]]:
    met = "https://collectionapi.metmuseum.org/public/collection/v1.1/search"
    return {
        f"{met}?title=true&hasImages=true&q=Cypresses&limit=500": lambda: recorded("met/search_title_cypresses.json"),
        f"{met}?artistOrCulture=true&hasImages=true&q=Vincent+van+Gogh&limit=500": lambda: recorded(
            "met/search_artist_van_gogh.json"
        ),
        "https://api.smk.dk/api/v1/art/search/": lambda: recorded("smk/search_interior_vilhelm_hammershoi.json"),
        "https://data.rijksmuseum.nl/search/collection": lambda: recorded(
            "rijksmuseum/search_milkmaid.json", "application/ld+json"
        ),
        # The records each search's results lead to, read after it.
        MET_OBJECT: lambda: recorded("met/object_436535_wheat_field.json"),
        "https://collectionapi.metmuseum.org/public/collection/v1/objects/437980": lambda: recorded(
            "met/object_437980_cypresses.json"
        ),
        "https://id.rijksmuseum.nl/200108369": lambda: recorded("rijksmuseum/record_milkmaid.json", "application/ld+json"),
        "https://id.rijksmuseum.nl/202108369": lambda: recorded("rijksmuseum/visualitem_milkmaid.json", "application/ld+json"),
        "https://id.rijksmuseum.nl/500118708085845066105": lambda: recorded(
            "rijksmuseum/digital_milkmaid.json", "application/ld+json"
        ),
        "https://iiif.micr.io/QkOGy/info.json": lambda: recorded("rijksmuseum/info_milkmaid.json"),
    }


@pytest.mark.parametrize(
    ("name", "query", "query_param", "results"),
    [
        # The Met answers with object ids alone, so every result is untitled.
        ("met", ImageQuery(title="Cypresses", artist="Vincent van Gogh"), "q", "untitled"),
        ("smk", ImageQuery(title="Interior", artist="Vilhelm Hammershøi"), "keys", "titled"),
        # So does the Rijksmuseum, with record addresses.
        ("rijksmuseum", ImageQuery(title="The Milkmaid", artist="Johannes Vermeer"), "title", "untitled"),
    ],
)
def test_each_museums_search_is_told_with_the_query_and_scope_its_request_carried(
    name, query, query_param, results, outbox, tmp_path, monkeypatch
):
    museum = Recorded(search_routes())
    parts = built_on_a_tap(name, outbox, museum, tmp_path, monkeypatch)

    parts.finder.find_images(query)

    label = ENTRY_POINTS[name].load().tells
    searches = [item for item in queued(outbox) if item.kind is Kind.SEARCH]
    sent = [r for r in museum.received if isinstance(label(OutgoingRequest(method="GET", url=str(r.url))), TellSearch)]
    assert len(searches) == len(sent) > 0
    for item, request in zip(searches, sent, strict=True):
        params = {key: request.url.params.get_list(key) for key in request.url.params}
        asked = params.pop(query_param)
        assert item.payload["query"] == asked[0]
        assert item.payload["scope"] == {key: values[0] if len(values) == 1 else values for key, values in params.items()}
        assert item.payload["provider"] == name
        assert item.payload["error"] is None
        if results == "untitled":
            left_out = item.payload["degradation"]["arrt_left_out"]
            assert item.payload["results"] == []
            assert left_out["untitled"] == left_out["returned"] > 0
        else:
            # Each result in the museum's own order, under its place, its page and its first title.
            answer = json.loads((FIXTURES / "smk" / "search_interior_vilhelm_hammershoi.json").read_text())
            expected = [(place, i["frontend_url"], i["titles"][0]["title"]) for place, i in enumerate(answer["items"])]
            assert [(r["rank"], r["url"], r["title"]) for r in item.payload["results"]] == expected
            assert expected
    assert MARKER not in json.dumps([item.payload for item in queued(outbox)])


def vam_records_after_its_search() -> dict[str, Callable[[], httpx.Response]]:
    """The records the V&A's search leads its finder to read: two recorded, the rest answering as one with no image."""
    recorded_records = {
        "O56227": "vam/record_O56227_constable_salisbury.json",
        "O117459": "vam/record_O117459_grant_homage.json",
    }
    no_image = json.loads((FIXTURES / "vam" / "record_O45648_after_constable_no_image.json").read_text())

    def as_number(number: str) -> httpx.Response:
        return httpx.Response(200, json={**no_image, "record": {**no_image["record"], "systemNumber": number}})

    hits = json.loads((FIXTURES / "vam" / "search_constable_salisbury.json").read_text())["records"]
    routes: dict[str, Callable[[], httpx.Response]] = {
        f"https://api.vam.ac.uk/v2/object/{hit['systemNumber']}": functools.partial(as_number, hit["systemNumber"])
        for hit in hits
    }
    for number, path in recorded_records.items():
        routes[f"https://api.vam.ac.uk/v2/object/{number}"] = functools.partial(recorded, path)
    for asset, path in (("2015HW5093", "constable_salisbury"), ("2009BX4005", "grant_homage")):
        routes[f"https://framemark.vam.ac.uk/collections/{asset}/info.json"] = functools.partial(
            recorded, f"vam/info_{asset}_{path}.json", "application/ld+json"
        )
    return routes


@pytest.mark.parametrize(
    ("name", "query", "query_param", "search", "answer", "records", "url_of"),
    [
        (
            "cleveland",
            ImageQuery(title="Stag at Sharkey's", artist="George Bellows"),
            "title",
            "https://openaccess-api.clevelandart.org/api/artworks/",
            "cleveland/search_bellows_stag_at_sharkeys.json",
            "data",
            lambda r: f"https://openaccess-api.clevelandart.org/api/artworks/{r['accession_number']}",
        ),
        (
            "vam",
            ImageQuery(title="Salisbury Cathedral from the Bishop's Grounds", artist="John Constable"),
            "q",
            "https://api.vam.ac.uk/v2/objects/search",
            "vam/search_constable_salisbury.json",
            "records",
            lambda r: f"https://api.vam.ac.uk/v2/object/{r['systemNumber']}",
        ),
    ],
)
def test_a_search_answering_whole_records_is_told_with_each_titled_result_under_its_record(
    name, query, query_param, search, answer, records, url_of, outbox, tmp_path, monkeypatch
):
    """Cleveland's and the V&A's searches answer records with titles, each told under the address the plugin reads it at."""
    routes: dict[str, Callable[[], httpx.Response]] = {search: lambda: recorded(answer)}
    if name == "vam":
        routes.update(vam_records_after_its_search())
    museum = Recorded(routes)
    parts = built_on_a_tap(name, outbox, museum, tmp_path, monkeypatch)

    parts.finder.find_images(query)

    (told,) = [item for item in queued(outbox) if item.kind is Kind.SEARCH]
    (sent,) = [r for r in museum.received if str(r.url.copy_with(query=None)) == search]
    params = {key: sent.url.params[key] for key in sent.url.params}
    assert told.payload["query"] == params.pop(query_param) == query.title
    assert told.payload["scope"] == params
    hits = json.loads((FIXTURES / answer).read_text())[records]
    title = "title" if name == "cleveland" else "_primaryTitle"
    expected = [(place, url_of(hit), hit[title]) for place, hit in enumerate(hits) if hit[title]]
    assert [(r["rank"], r["url"], r["title"]) for r in told.payload["results"]] == expected
    assert expected
    left_out = (told.payload["degradation"] or {}).get("arrt_left_out", {})
    assert left_out.get("untitled", 0) == len(hits) - len(expected)
    assert MARKER not in json.dumps([item.payload for item in queued(outbox)])


def test_the_smithsonians_search_is_told_with_its_rows_and_never_its_key(outbox, tmp_path, monkeypatch):
    """Its key travels in a header, so the search's address is told whole and carries none."""
    bucket = "https://smithsonian-open-access.s3-us-west-2.amazonaws.com/media/saam/SAAM-1977.107.1_2.jpg"
    museum = Recorded(
        {
            "https://api.si.edu/openaccess/api/v1.0/search": lambda: recorded(
                "smithsonian/search_saam_among_the_sierra_nevada.json"
            ),
            # The download route's redirect to the original, as recorded.
            "https://ids.si.edu/ids/download": lambda: httpx.Response(307, headers={"Location": bucket}),
        }
    )
    parts = built_on_a_tap("smithsonian", outbox, museum, tmp_path, monkeypatch)

    parts.finder.find_images(ImageQuery(title="Among the Sierra Nevada, California", artist="Albert Bierstadt"))

    [item] = [item for item in queued(outbox) if item.kind is Kind.SEARCH]
    [sent] = [r for r in museum.received if r.url.path.endswith("/search")]
    assert item.payload["query"] == sent.url.params["q"]
    assert item.payload["scope"] == {"rows": "10"}
    assert [(r["rank"], r["url"], r["title"]) for r in item.payload["results"]] == [
        (0, "https://www.si.edu/object/saam_1977.107.1", "Among the Sierra Nevada, California")
    ]
    assert sent.headers["X-Api-Key"] == ENVIRON["SMITHSONIAN_API_KEY"]
    assert MARKER not in json.dumps([item.payload for item in queued(outbox)])
    assert bucket in museum.images, "the original's head was read, so its being untold proves something"


# -- the registry -------------------------------------------------------------------


def test_the_registry_tells_what_commons_says_of_a_file_and_never_a_query_whose_text_is_in_its_body(outbox):
    image_size = (
        "https://commons.wikimedia.org/w/api.php?action=query&format=json&formatversion=2&prop=imageinfo"
        "&iiprop=size%7Cmime&titles=File%3AStarry.jpg"
    )
    museum = Recorded(
        {
            image_size: lambda: recorded("commons/starry_night_3840.json"),
            registry_wikidata.SPARQL_ENDPOINT: lambda: httpx.Response(
                200, json={"results": {"bindings": []}}, headers={"content-type": "application/sparql-results+json"}
            ),
        }
    )
    tap = TellingTransport(
        source="wikidata",
        label=registry_label.tells,
        outbox=outbox,
        inner=httpx.MockTransport(museum),
        now=lambda: INSTANT,
        monotonic=lambda: 100.0,
    )
    registry = registry_wikidata.WikidataRegistry(user_agent=f"arrt-test ({MARKER})", transport=tap)

    registry.image_size(CommonsFile("https://commons.wikimedia.org/wiki/Special:FilePath/Starry.jpg"))
    registry.creators_of(["Q45585"])

    assert [(r.method, str(r.url.copy_with(query=None))) for r in museum.received] == [
        ("GET", "https://commons.wikimedia.org/w/api.php"),
        ("POST", registry_wikidata.SPARQL_ENDPOINT),
    ]
    [item] = queued(outbox)
    assert (item.kind, item.payload["url_requested"], item.payload["witness_audience"]) == (Kind.FETCH, image_size, "world")
    assert item.payload["reader"] == "arrt-wikidata"


@pytest.mark.parametrize(
    ("method", "url", "told"),
    [
        ("GET", "https://commons.wikimedia.org/w/api.php?action=query&prop=imageinfo&titles=File%3AA.jpg", True),
        ("GET", "https://commons.wikimedia.org/w/api.php?action=query&prop=revisions&titles=File%3AA.jpg", False),
        ("POST", registry_wikidata.SPARQL_ENDPOINT, False),
        ("GET", f"{registry_wikidata.SPARQL_ENDPOINT}?query=SELECT", False),
        ("GET", "https://commons.wikimedia.org.example.org/w/api.php?action=query&prop=imageinfo&titles=x", False),
    ],
)
def test_the_registrys_label_marks_commons_imageinfo_alone(method, url, told):
    assert (registry_label.tells(OutgoingRequest(method=method, url=url)) is not None) is told


def test_the_national_gallerys_open_data_is_never_labelled():
    assert [nga.tells(OutgoingRequest(method="GET", url=url)) for url in NGA_FILES] == [None, None]


# -- what the tap refuses, whatever a label says -------------------------------------


def a_client(outbox: Outbox, label, museum) -> httpx.Client:
    return httpx.Client(
        transport=TellingTransport(
            source="artic",
            label=label,
            outbox=outbox,
            inner=httpx.MockTransport(museum),
            now=lambda: INSTANT,
            monotonic=lambda: 100.0,
        )
    )


def test_a_label_that_marks_a_post_as_a_fetch_tells_nothing_and_the_post_goes_on(outbox, caplog):
    museum = Recorded({"https://api.artic.edu/api/v1/artworks/27992": lambda: recorded("artic/object_27992_record.json")})
    client = a_client(outbox, lambda request: TellFetch(audience="world"), museum)

    with caplog.at_level("WARNING", logger="arrt.library.heresay.tap"):
        answered = client.post("https://api.artic.edu/api/v1/artworks/27992", json={"fields": "id"})

    assert answered.json()["data"]["id"] == 27992
    assert queued(outbox) == []
    assert [getattr(r, "event", None) for r in caplog.records] == ["heresay.label_failed"]


class Breaks(httpx.SyncByteStream):
    """A body that breaks part way, as a connection that drops or times out mid-answer does."""

    def __iter__(self):
        yield b'{"data": ['
        raise httpx.ReadTimeout("timed out reading the answer")


def test_a_search_whose_answer_breaks_while_it_arrives_is_told_with_the_failure_and_the_plugin_still_sees_it(outbox):
    def museum(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, stream=Breaks(), headers={"content-type": "application/json"})

    client = a_client(outbox, artic.tells, museum)

    with pytest.raises(httpx.ReadTimeout):
        client.get("https://api.artic.edu/api/v1/artworks/search?q=Seurat&limit=10")

    [item] = queued(outbox)
    assert (item.kind, item.payload["query"], item.payload["scope"]) == (Kind.SEARCH, "Seurat", {"limit": "10"})
    assert (item.payload["results"], item.payload["error"]) == ([], "ReadTimeout: timed out reading the answer")


def test_a_record_whose_body_breaks_while_it_arrives_is_not_told(outbox):
    def museum(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, stream=Breaks(), headers={"content-type": "application/json"})

    client = a_client(outbox, artic.tells, museum)

    with pytest.raises(httpx.ReadTimeout):
        client.get("https://api.artic.edu/api/v1/artworks/27992")

    assert queued(outbox) == []


@pytest.mark.parametrize(
    ("send", "reason"),
    [
        (
            lambda client: client.post("https://api.artic.edu/api/v1/artworks/search?limit=0", json={"q": "Seurat"}),
            "both a body and parameters",
        ),
        (
            lambda client: client.post("https://api.artic.edu/api/v1/artworks/search", content=iter([b'{"q": "Seurat"}'])),
            "body is a stream",
        ),
        (
            lambda client: client.post("https://api.artic.edu/api/v1/artworks/search", content=b"q=Seurat"),
            "not JSON",
        ),
        (
            lambda client: client.post("https://api.artic.edu/api/v1/artworks/search", json=["Seurat"]),
            "JSON list, not an object",
        ),
    ],
    ids=["body-and-parameters", "streamed-body", "body-not-json", "body-a-list"],
)
def test_a_search_whose_request_cannot_be_read_as_it_was_sent_is_not_told_and_goes_on(outbox, caplog, send, reason):
    museum = Recorded({"https://api.artic.edu/api/v1/artworks/search": lambda: httpx.Response(200, json={"data": []})})
    client = a_client(outbox, lambda request: TellSearch(results=artic._search_results), museum)

    with caplog.at_level("INFO", logger="arrt.library.heresay.tap"):
        answered = send(client)

    assert answered.json() == {"data": []}
    assert queued(outbox) == []
    [said] = [r for r in caplog.records if getattr(r, "event", "").startswith("heresay.")]
    assert said.event == "heresay.search_not_told"
    assert reason in said.reason


# -- the loader hands each plugin its tap ---------------------------------------------


class _Entry:
    """An entry point whose `load` returns a plugin built inside the test."""

    def __init__(self, name: str, plugin: object) -> None:
        self.name = name
        self._plugin = plugin

    def load(self) -> object:
        return self._plugin


def test_the_loader_hands_each_built_in_with_a_label_a_tap_of_its_own_built_from_its_name_and_label(tmp_path):
    from arrt.library.sources.loading import load_sources

    built: list[tuple[str, object, object]] = []

    def tap(source, label):
        transport = httpx.MockTransport(lambda request: httpx.Response(599))
        built.append((source, label, transport))
        return transport

    load_sources(
        SourceContext(environ=ENVIRON, user_agent="arrt-test", preview_max_bytes=1 << 20, registry=FakeRegistry()),
        data_root=tmp_path / "sources",
        tap=tap,
    )

    labelled = {name for name, entry in ENTRY_POINTS.items() if entry.load().tells is not None}
    assert {source for source, _, _ in built} == labelled
    assert len(built) == len(labelled), "each plugin was handed one tap, built once"
    assert all(label is ENTRY_POINTS[source].load().tells for source, label, _ in built)
    assert len({id(transport) for _, _, transport in built}) == len(built), "no two plugins share a transport"
    assert "wikidata" not in labelled, "the plugin that asks only the registry has no label, so no tap"


def test_a_plugin_with_a_label_is_built_on_the_transport_the_tap_made_for_it():
    from arrt.library.sources.loading import load_sources

    handed: list[object] = []
    made: list[object] = []

    def factory(context):
        handed.append(context.transport)
        return Declined("captured what it was handed")

    def tap(source, label):
        made.append(httpx.MockTransport(lambda request: httpx.Response(599)))
        return made[-1]

    labelled = SourcePlugin(api_major=1, create=factory, tells=lambda request: None)
    unlabelled = SourcePlugin(api_major=1, create=factory)

    load_sources(
        SourceContext(environ={}, user_agent="arrt-test", preview_max_bytes=1),
        entry_points=[_Entry("labelled", labelled), _Entry("unlabelled", unlabelled)],  # type: ignore[list-item]
        tap=tap,
    )

    assert len(made) == 1
    assert handed == [made[0], None], "the labelled plugin is handed its tap's transport, the other the context's own"


def test_the_servers_wiring_tells_the_deployments_queue_what_a_museum_plugin_reads(tmp_path, monkeypatch):
    """Through `_sources`, as `python -m arrt` builds its roster: a record the Art Institute's reader reads lands in the queue."""
    from types import SimpleNamespace

    from arrt.__main__ import _sources
    from arrt.defaults import DEFAULT_SOURCE_ORDER
    from arrt.library.heresay import tap as tap_module

    record = (FIXTURES / "artic" / "object_27992_record.json").read_bytes()
    info = (FIXTURES / "iiif" / "info_v2_artic.json").read_bytes()
    # The network under every tap the wiring builds: the museum, as recorded.
    monkeypatch.setattr(
        tap_module.httpx,
        "HTTPTransport",
        # The tap's own transport beneath, built with the proxy the environment names (none here).
        lambda proxy=None: httpx.MockTransport(
            lambda request: httpx.Response(
                200,
                content=info if str(request.url) == ARTIC_INFO else record,
                headers={"content-type": "application/json"},
            )
        ),
    )
    monkeypatch.setenv("ARTIC_USER_AGENT", "arrt-test (test@example.org)")
    settings = SimpleNamespace(
        acquisition_user_agent="arrt-test",
        preview_max_bytes=1 << 20,
        source_order=DEFAULT_SOURCE_ORDER,
        source_data_path=tmp_path / "sources",
    )
    outbox = Outbox.under(tmp_path / "art")
    page = "https://www.artic.edu/artworks/27992/a-sunday-on-la-grande-jatte-1884"

    roster = _sources(settings, None, outbox)
    roster.route(page).reader.read(page)

    [item] = queued(outbox)
    assert (item.kind, item.source, item.payload["url_requested"]) == (
        Kind.FETCH,
        "artic",
        "https://api.artic.edu/api/v1/artworks/27992",
    )
    outbox.close()


def test_a_plugin_whose_label_cannot_be_asked_is_refused_at_load_by_name_and_its_factory_never_runs():
    from arrt.library.sources.loading import load_sources

    def factory(context):
        raise AssertionError("a plugin refused at load had its factory called")

    plugin = SourcePlugin(api_major=1, create=factory, tells="every record")  # type: ignore[arg-type]

    roster = load_sources(
        SourceContext(environ={}, user_agent="arrt-test", preview_max_bytes=1),
        entry_points=[_Entry("labelled", plugin)],  # type: ignore[list-item]
        tap=lambda source, label: httpx.MockTransport(lambda request: httpx.Response(599)),
    )

    [reading] = roster.observe()
    assert (reading.state.value, reading.reason) == ("failed", "its tells label is a str, which cannot be asked of a request")


# -- `python -m arrt heresay` ------------------------------------------------------------


def test_python_m_arrt_heresay_reads_the_queue_of_the_deployment_its_art_root_names(tmp_path, monkeypatch, capsys):
    from arrt.__main__ import main

    art_root = tmp_path / "art"
    art_root.mkdir()
    monkeypatch.setenv("ART_ROOT", str(art_root))
    queue = Outbox.under(art_root)
    queue.put(Kind.FETCH, source="artic", payload={"marker": "the one item waiting"})
    queue.close()

    with pytest.raises(SystemExit) as ended:
        main(["heresay", "--show", "1"])

    assert ended.value.code == 0
    assert "the one item waiting" in capsys.readouterr().out
