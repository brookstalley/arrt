"""The Cleveland Museum of Art findings the image source leans on, as a test rather than as prose.

`cleveland-api-findings.md` records what the source was built against: the search
answering whole records, the print JPEG and the size the record states for it,
the empty images of an in-copyright record, the 404 for an unknown accession,
and an item's page naming the museum's accession. Cleveland can change any of
them. The last was inferred, not measured, when the plugin was written: this is
where it is first measured.

**Deselected by default** and free. Run deliberately, one process:

    uv run pytest -m live_museum -n0 tests/live/test_cleveland_shapes_are_still_real.py
"""

import httpx
import pytest

from arrt.library.discovery.images import ImageQuery
from arrt.library.registry import ItemId
from arrt.library.registry.wikidata import WikidataRegistry
from arrt.library.sources import LocatorKind, read_image_size
from arrt.library.sources.cleveland import ClevelandFinder, ClevelandReader, accession_of, record_url

pytestmark = pytest.mark.live_museum

USER_AGENT = "arrt test suite (+https://github.com/brookstalley/arrt) bot"

#: George Bellows' *Stag at Sharkey's*: CC0, a 3400 x 2542 print (2026-12-22).
STAG = "1922.1133"
STAG_ITEM = ItemId("Q3425144")
#: Picasso's *La Vie*: in copyright, so no image in the API.
LA_VIE = "1945.24"


def test_a_search_still_finds_by_title_and_maker_and_the_stated_print_size_is_the_files():
    finder = ClevelandFinder(user_agent=USER_AGENT)

    found = finder.find_images(ImageQuery(title="Stag at Sharkey's", artist="George Bellows"))

    (image,) = [image for image in found if image.url == record_url(STAG)]
    assert image.artist == "George Bellows"
    assert max(image.estimated_width, image.estimated_height) >= 3000, "the print is no longer the large JPEG"
    print_url = ClevelandReader(user_agent=USER_AGENT).read(record_url(STAG)).url
    with httpx.Client(follow_redirects=False, timeout=30) as client:
        size = read_image_size(client, print_url, allowed=lambda url: True, headers={"User-Agent": USER_AGENT})
    assert size == (image.estimated_width, image.estimated_height), "the record's stated size is not the print's"


def test_the_reader_still_reads_an_accession_to_its_print_and_an_in_copyright_or_unknown_one_to_none():
    reader = ClevelandReader(user_agent=USER_AGENT)

    printed = reader.read(record_url(STAG))
    assert printed.kind is LocatorKind.DIRECT
    assert printed.url.startswith("https://openaccess-cdn.clevelandart.org/")
    assert reader.read(record_url(LA_VIE)).kind is LocatorKind.NONE
    assert reader.read(record_url("1922.99999")).kind is LocatorKind.NONE


def test_wikidata_still_names_a_cleveland_page_for_the_item_and_the_finder_reads_it():
    registry = WikidataRegistry(user_agent=USER_AGENT)
    try:
        pages = registry.pages_about(STAG_ITEM)
        found = ClevelandFinder(user_agent=USER_AGENT, registry=registry).find_images(
            ImageQuery(title="Stag at Sharkey's", qid=STAG_ITEM)
        )
    finally:
        registry.close()

    cleveland = [page for page in pages if accession_of(page) == STAG]
    assert cleveland, f"Wikidata names no Cleveland page this plugin reads for {STAG_ITEM}: {list(pages)}"
    assert [image.url for image in found] == cleveland[:1]
