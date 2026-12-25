"""The Smithsonian Open Access findings the image source leans on, as a test rather than as prose.

`smithsonian-api-findings.md` records what the source was built against: the key
in `X-Api-Key`, the search's query grammar and its rows, the record by its
`edanmdm:` form and the 404 for one it does not hold, the High-resolution JPEG
redirecting to the open-access bucket and the original's size read from its head
there, and the object page Wikidata gives naming a record. The Smithsonian can
change any of them.

**Deselected by default** and free. It uses api.data.gov's public `DEMO_KEY`,
which is published for trying the API and is no secret, so the weekly drift job
runs it rather than skipping it; that key allows about ten API requests an hour,
and this file makes four. Run deliberately, one process:

    uv run pytest -m live_museum -n0 tests/live/test_smithsonian_shapes_are_still_real.py
"""

import httpx
import pytest

from arrt.library.discovery.images import ImageQuery
from arrt.library.registry import ItemId
from arrt.library.registry.wikidata import SPARQL_ENDPOINT, WikidataRegistry
from arrt.library.sources import LocatorKind
from arrt.library.sources.smithsonian import SmithsonianFinder, SmithsonianReader, claims, page_url

pytestmark = pytest.mark.live_museum

USER_AGENT = "arrt test suite (+https://github.com/brookstalley/arrt) bot"
DEMO_KEY = "DEMO_KEY"

#: *Among the Sierra Nevada, California*: CC0 at SAAM, its High-resolution JPEG 3000 x 1799 (2026-12-23).
SIERRA = "saam_1977.107.1"


def test_a_search_still_finds_a_named_work_by_title_and_maker_sized_from_its_original():
    finder = SmithsonianFinder(key=DEMO_KEY, user_agent=USER_AGENT)

    found = finder.find_images(ImageQuery(title="Among the Sierra Nevada, California", artist="Albert Bierstadt"))

    (image,) = [image for image in found if image.url == page_url(SIERRA)]
    assert image.artist == "Albert Bierstadt"
    assert image.estimated_width is not None, "the original's head, read in the bucket, no longer carries its size"
    assert max(image.estimated_width, image.estimated_height) >= 2_900


def test_the_reader_still_reads_a_page_to_the_download_that_redirects_to_the_bucket():
    reader = SmithsonianReader(key=DEMO_KEY, user_agent=USER_AGENT)

    locator = reader.read(page_url(SIERRA))

    assert locator.kind is LocatorKind.DIRECT
    with (
        httpx.Client(headers={"User-Agent": USER_AGENT}, follow_redirects=False, timeout=30) as client,
        client.stream("GET", locator.url) as answer,
    ):
        assert answer.status_code in (301, 302, 303, 307, 308), "the download no longer redirects"
        assert answer.headers["location"].startswith("https://smithsonian-open-access.s3-us-west-2.amazonaws.com/media/")
    assert reader.read(page_url("saam_0000.0.0")).kind is LocatorKind.NONE, "a record it does not hold is no longer a 404"


def test_wikidata_still_names_a_record_on_the_page_the_reader_claims():
    """The page Wikidata's Smithsonian ID gives is one this plugin claims, and the record it names is read.

    Asked of a work whose record is open: Wikidata names Smithsonian works the open
    collection holds no record of, and one picked at random is as likely to be one.
    """
    with httpx.Client(headers={"User-Agent": USER_AGENT, "Accept": "application/sparql-results+json"}, timeout=60) as client:
        answer = client.get(
            SPARQL_ENDPOINT,
            params={"query": f'SELECT ?item WHERE {{ ?item wdt:P7851 "{SIERRA}" }} LIMIT 1'},
        )
    answer.raise_for_status()
    (row,) = answer.json()["results"]["bindings"]
    item = ItemId(row["item"]["value"].rsplit("/", 1)[1])
    registry = WikidataRegistry(user_agent=USER_AGENT)
    try:
        claimed = [page for page in registry.pages_about(item) if claims(page)]
        found = SmithsonianFinder(key=DEMO_KEY, user_agent=USER_AGENT, registry=registry).find_images(
            ImageQuery(title="x", qid=item)
        )
    finally:
        registry.close()

    assert claimed, f"{item}'s Smithsonian page is not one the reader claims"
    assert found, f"{item}'s record gave no image"
    assert {image.url for image in found} <= set(claimed)
