"""The V&A findings the image source leans on, as a test rather than as prose.

`vam-api-findings.md` records what the source was built against: the search's
order and its `images_exist` filter, the record's image service and makers'
notes, the image server's 2,500 px cap and its `full/full` answer, the empty
record of an object with no image, the 404 for an unknown object, and Wikidata's
item naming the V&A's page. The V&A can change any of them. The last, and a
search answering nothing, were inferred, not measured, when the plugin was
written: this is where they are first measured.

**Deselected by default** and free. Run deliberately, one process:

    uv run pytest -m live_museum -n0 tests/live/test_vam_shapes_are_still_real.py
"""

import httpx
import pytest

from arrt.library.discovery.images import ImageQuery
from arrt.library.registry import ItemId
from arrt.library.registry.wikidata import WikidataRegistry
from arrt.library.sources import LocatorKind, read_image_size
from arrt.library.sources.vam import VamFinder, VamReader, number_of, record_url

pytestmark = pytest.mark.live_museum

USER_AGENT = "arrt test suite (+https://github.com/brookstalley/arrt) bot"

#: Constable's *Salisbury Cathedral from the Bishop's Ground*: 2500 x 1942, served whole (2026-12-22).
SALISBURY = "O56227"
#: A print after Constable, with no image.
RAINBOW = "O45648"
#: Wikidata's V&A item ID, as recalled when the plugin was written (no request went to Wikidata).
VA_ITEM_ID = "P3929"


def test_a_search_still_finds_the_work_first_among_imaged_hits_and_reads_its_makers():
    found = VamFinder(user_agent=USER_AGENT).find_images(
        ImageQuery(title="Salisbury Cathedral from the Bishop's Ground", artist="John Constable")
    )

    assert found, "the search found nothing it reads"
    assert found[0].url == record_url(SALISBURY), "the work asked for is no longer the first hit"
    assert found[0].artist == "John Constable"
    assert max(found[0].estimated_width, found[0].estimated_height) >= 2500


def test_a_search_for_nothing_still_answers_an_empty_page():
    assert VamFinder(user_agent=USER_AGENT).find_images(ImageQuery(title="Zqxjv Wkpfz", artist="Qqzx Vvjk")) == []


def test_the_reader_still_reads_an_object_to_one_request_the_server_answers_at_the_size_it_declares():
    reader = VamReader(user_agent=USER_AGENT)

    locator = reader.read(record_url(SALISBURY))
    assert locator.kind is LocatorKind.DIRECT
    assert locator.url.startswith("https://framemark.vam.ac.uk/collections/")
    info_url = locator.url.removesuffix("/full/full/0/default.jpg") + "/info.json"
    with httpx.Client(follow_redirects=False, timeout=60, headers={"User-Agent": USER_AGENT}) as client:
        info = client.get(info_url).json()
        size = read_image_size(client, locator.url, allowed=lambda url: True)
    assert size == (info["width"], info["height"]), "full/full is not served at the size info.json declares"
    assert reader.read(record_url(RAINBOW)).kind is LocatorKind.NONE
    assert reader.read(record_url("O999999999")).kind is LocatorKind.NONE


def test_a_print_after_constable_is_still_noted_as_after_him():
    with httpx.Client(follow_redirects=False, timeout=30) as client:
        answer = client.get(record_url(RAINBOW), headers={"User-Agent": USER_AGENT, "Accept": "application/json"}).json()
    notes = {maker["name"]["text"]: maker["note"] for maker in answer["record"]["artistMakerPerson"]}
    assert notes.get("Constable, John (RA)") == "After"


def test_wikidata_still_names_a_va_page_for_the_item_and_the_finder_reads_it():
    """The item is found by its V&A ID, the property this plugin's by-item path depends on."""
    query = f'SELECT ?item WHERE {{ ?item wdt:{VA_ITEM_ID} "{SALISBURY}" }} LIMIT 2'
    with httpx.Client(timeout=60, headers={"User-Agent": USER_AGENT}) as client:
        rows = client.get("https://query.wikidata.org/sparql", params={"query": query, "format": "json"}).json()["results"][
            "bindings"
        ]
    assert rows, f"no Wikidata item states {VA_ITEM_ID} = {SALISBURY}: the property recalled for the V&A's ID is not it"
    item = ItemId(rows[0]["item"]["value"].rsplit("/", 1)[1])
    registry = WikidataRegistry(user_agent=USER_AGENT)
    try:
        pages = registry.pages_about(item)
        found = VamFinder(user_agent=USER_AGENT, registry=registry).find_images(
            ImageQuery(title="Salisbury Cathedral from the Bishop's Ground", qid=item)
        )
    finally:
        registry.close()

    va = [page for page in pages if number_of(page) == SALISBURY]
    assert va, f"Wikidata names no V&A page this plugin reads for {item}: {list(pages)}"
    assert [image.url for image in found] == va[:1]
