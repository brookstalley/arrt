"""`GET /api/works/{id}/picture`: the presentation master, for the browser."""

import httpx
import pytest
from PIL import Image

from arrt.persistence.records import FetchStatus


@pytest.fixture
def http(server_url):
    with httpx.Client(base_url=server_url, timeout=30.0) as client:
        yield client


@pytest.fixture
def work(ready_work, settings, decodable_jpeg):
    """A work whose original is on disk, beside its master."""
    held = ready_work()
    decodable_jpeg(settings.art_root / f"raw/{held.id}.tif", width=600, height=400)
    return held


def test_the_picture_is_the_master_byte_for_byte_with_the_thumbnail_s_caching(http, work, settings):
    master = (settings.art_root / f"masters/{work.id}.jpg").read_bytes()

    answer = http.get(f"/api/works/{work.id}/picture")
    thumbnail = http.get(f"/api/works/{work.id}/thumbnail")
    again = http.get(f"/api/works/{work.id}/picture", headers={"If-None-Match": answer.headers["etag"]})

    assert answer.status_code == 200, answer.text
    assert answer.content == master
    assert answer.headers["content-type"] == "image/jpeg"
    assert answer.headers["cache-control"] == thumbnail.headers["cache-control"]
    assert again.status_code == 304
    assert again.content == b""
    assert again.headers["etag"] == answer.headers["etag"]


def test_the_picture_is_sent_from_disk_and_never_read_into_memory(http, work, monkeypatch):
    """A master runs to tens of megabytes: nothing may take it whole."""
    from pathlib import Path

    def refuse(self):
        raise AssertionError(f"{self} was read whole")

    monkeypatch.setattr(Path, "read_bytes", refuse)

    # A file response streams, and answers a range; a body built from bytes would not.
    part = http.get(f"/api/works/{work.id}/picture", headers={"Range": "bytes=0-9"})

    assert part.status_code == 206
    assert len(part.content) == 10


def _unmade(services, settings, work):
    (settings.art_root / f"masters/{work.id}.jpg").unlink()


def _stale(services, settings, work):
    original = services.catalogue.get_original(work.id)
    services.catalogue.record_original(
        artwork_id=work.id,
        source_id=original.source_id,
        path=original.relative_path,
        width=original.width,
        height=original.height,
        byte_size=original.byte_size,
        content_hash="a-replaced-image",
        fetch_status=FetchStatus.OK,
    )


@pytest.mark.parametrize("spoil", [_unmade, _stale], ids=["no file", "drawn from a replaced image"])
def test_a_work_with_no_current_master_answers_as_a_missing_thumbnail_does(http, work, services, settings, spoil):
    spoil(services, settings, work)

    refused = http.get(f"/api/works/{work.id}/picture")

    assert refused.status_code == _missing_thumbnail_status(http, services)
    assert "has not been made yet" in refused.json()["error"]


def _missing_thumbnail_status(http, services):
    bare = services.catalogue.add_artwork(title="No picture")
    missing = http.get(f"/api/works/{bare.id}/thumbnail")
    assert http.get(f"/api/works/{bare.id}/picture").json() == missing.json()
    return missing.status_code


def test_the_picture_of_no_work_is_not_found(http):
    assert http.get("/api/works/nothing/picture").status_code == 404


def test_a_master_made_from_a_cmyk_scan_is_one_a_browser_shows(services, ready_work, settings):
    """The one format served is what `make_master` writes: an RGB JPEG, whatever the source was."""
    from arrt.library.acquisition.master import make_master

    source = settings.art_root / "raw" / "cmyk.tif"
    source.parent.mkdir(parents=True, exist_ok=True)
    Image.new("CMYK", (400, 300), (10, 20, 30, 40)).save(source)
    made = make_master(source, destination=settings.art_root / "presentation" / "x.jpg")

    with Image.open(made.path) as image:
        assert (image.format, image.mode) == ("JPEG", "RGB")
