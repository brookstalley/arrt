"""The works the server carries for an empty library, asked of Wikidata and Commons again.

`library/services/first_edition.py` names each work's item, maker, year and file,
which were checked by hand on 2026-12-24. Both sites are edited by anyone: an
item is merged, a file is renamed or deleted, and a first page would then show a
gap. This asks each site once for the whole list.

**Deselected by default**, and free: marked `live_museum` with its siblings
because it needs the network. Whether the picture shows the work is a question
for eyes; this holds everything else. Run it when the list changes:

    uv run pytest -m live_museum -n0 tests/live/test_the_first_edition_is_still_real.py
"""

from urllib.parse import unquote

import httpx
import pytest

from arrt.library.registry import RASTER_TYPES
from arrt.library.services.first_edition import FIRST_EDITION, pixels_of

pytestmark = pytest.mark.live_museum

USER_AGENT = "arrt test suite (+https://github.com/brookstalley/arrt) bot"

#: The least a file may measure on its long side, in pixels: sharp at arm's length on a 4K wall's half.
_LEAST_PX = 1500


@pytest.fixture(scope="module")
def http():
    with httpx.Client(headers={"User-Agent": USER_AGENT}, timeout=60.0) as client:
        yield client


def file_of(work) -> str:
    return unquote(work.image.rsplit("/", 1)[-1])


def test_each_item_is_that_work_by_that_maker_with_that_file(http):
    answer = http.get(
        "https://www.wikidata.org/w/api.php",
        params={
            "action": "wbgetentities",
            "ids": "|".join(work.qid for work in FIRST_EDITION),
            "props": "labels|claims",
            "languages": "en",
            "format": "json",
        },
    )
    items = answer.raise_for_status().json()["entities"]

    for work in FIRST_EDITION:
        item = items[work.qid]
        assert item["labels"]["en"]["value"] == work.title
        assert work.artist_qid in {value["id"] for value in _values(item, "P170")}, work.title
        assert work.year in {int(value["time"][:5]) for value in _values(item, "P571")}, work.title
        assert file_of(work) in _values(item, "P18"), work.title


def test_each_file_is_a_free_picture_of_a_size_to_hang(http):
    answer = http.post(
        "https://commons.wikimedia.org/w/api.php",
        data={
            "action": "query",
            "titles": "|".join(f"File:{file_of(work)}" for work in FIRST_EDITION),
            "prop": "imageinfo",
            "iiprop": "size|mime|extmetadata",
            "iiextmetadatafilter": "LicenseShortName",
            "format": "json",
            "formatversion": "2",
        },
    )
    query = answer.raise_for_status().json()["query"]
    pages = query["pages"]
    asked = {each["to"]: each["from"] for each in query.get("normalized", [])}
    sizes = {f"File:{file_of(work)}": pixels_of(work) for work in FIRST_EDITION}

    assert len(pages) == len(FIRST_EDITION)
    for page in pages:
        [info] = page["imageinfo"]
        assert info["mime"] in RASTER_TYPES, page["title"]
        assert max(info["width"], info["height"]) >= _LEAST_PX, page["title"]
        assert (info["width"], info["height"]) == sizes[asked.get(page["title"], page["title"])], page["title"]
        assert info["extmetadata"]["LicenseShortName"]["value"] == "Public domain", page["title"]


def _values(item: dict, prop: str) -> list:
    return [
        claim["mainsnak"]["datavalue"]["value"]
        for claim in item["claims"].get(prop, [])
        if claim["rank"] != "deprecated" and "datavalue" in claim["mainsnak"]
    ]
