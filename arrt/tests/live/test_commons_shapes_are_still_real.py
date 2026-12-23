"""The Commons findings the image source leans on, as a test rather than as prose.

`wikidata-findings.md` § Commons records what the source was built against: the
widest rendering is 3840, a fixed-width request reports the size it serves, a
file too large to fetch whole has a rendering, Wikidata's item still names
that file, and the search for the files marked as a work's reproductions (P6243)
still finds them and answers a search matching nothing as it did. Commons can
change any of these, and the source would then report a size that is not the
size that arrives, or offer a work's image alone.

**Deselected by default** and free. Run deliberately, one process:

    uv run pytest -m live_museum -n0 tests/live/test_commons_shapes_are_still_real.py
"""

import httpx
import pytest

from arrt.library.discovery.images import ImageQuery
from arrt.library.registry import ItemId
from arrt.library.registry.wikidata import WikidataRegistry
from arrt.library.sources.commons import DOWNLOAD_WIDTH, CommonsFinder

pytestmark = pytest.mark.live_museum

USER_AGENT = "arrt test suite (+https://github.com/brookstalley/arrt) bot"

#: The Starry Night, read from the 2026-10-02 probe: its original is 44,567 px
#: wide and 696,195,208 bytes, past the acquisition ceiling.
STARRY_NIGHT = ItemId("Q45585")
STARRY_NIGHT_FILE = "Van_Gogh_-_Starry_Night_-_Google_Art_Project.jpg"


@pytest.fixture(scope="module")
def source():
    registry = WikidataRegistry(user_agent=USER_AGENT)
    yield CommonsFinder(registry=registry, user_agent=USER_AGENT)
    registry.close()


def test_a_file_too_large_to_fetch_is_offered_as_a_rendering_that_is_served(source):
    images = source.find_images(ImageQuery(title="The Starry Night", qid=STARRY_NIGHT))

    # The item's image comes first; the files marked as its reproductions follow it.
    assert images, "Commons no longer offers The Starry Night"
    image = images[0]
    assert STARRY_NIGHT_FILE in image.url, f"the item's image is no longer the file the probe read: {image.url}"
    assert image.estimated_width == DOWNLOAD_WIDTH
    with httpx.Client(headers={"User-Agent": USER_AGENT}, follow_redirects=False) as http:
        response = http.get(image.url, headers={"Range": "bytes=0-0"})
    assert response.status_code in (200, 206), f"the rendering the source offers is not served: {response.status_code}"


#: Still Life with a Parrot, read from the 2026-12-22 probe: two files are marked
#: as its digital representation (P6243), one of them its image (P18).
STILL_LIFE = ItemId("Q28065502")
#: L'Équipe de Cardiff (the Paris painting): its image, and no file marked as its reproduction.
CARDIFF = ItemId("Q3205427")


def test_the_files_marked_as_a_works_reproductions_are_still_found_by_the_statement(source):
    """If the search stops answering `haswbstatement`, or the answer's shape moves, Commons offers the image alone."""
    images = source.find_images(ImageQuery(title="Still Life with a Parrot", qid=STILL_LIFE))

    assert len(images) >= 2, f"expected the image and at least one more reproduction, got {len(images)}"
    assert len({image.url for image in images}) == len(images), "a file that is both is offered once"
    assert all(image.from_registry for image in images)


def test_a_search_that_matches_no_file_is_still_answered_with_nothing(source):
    """The bare `batchcomplete` answer, which the source reads as no reproductions, not as could not be asked.

    Should an editor mark a file as this work's, the test still passes and no
    longer reaches the bare answer: re-run the 2026-12-22 search to choose another.
    """
    images = source.find_images(ImageQuery(title="L'Équipe de Cardiff", qid=CARDIFF))

    assert images, "the work's image is no longer offered"


def test_a_rendering_wider_than_the_widest_is_still_refused():
    """If Commons starts serving wider renderings, `DOWNLOAD_WIDTH` can rise."""
    url = (
        "https://upload.wikimedia.org/wikipedia/commons/thumb/e/ea/Van_Gogh_-_Starry_Night_-_Google_Art_Project.jpg/"
        "5000px-Van_Gogh_-_Starry_Night_-_Google_Art_Project.jpg"
    )
    with httpx.Client(headers={"User-Agent": USER_AGENT}) as http:
        assert http.get(url, headers={"Range": "bytes=0-0"}).status_code == 400
