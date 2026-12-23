"""The recorded dezoomify findings, as a test rather than as prose.

`dezoomify-cli-findings.md` is a snapshot of a live probe, and the wrapper is
written entirely against it: which flags exist, that exit codes classify nothing,
that the saved-file announcement goes to stderr, and that the output *extension*
decides the encoder. A document nobody re-runs quietly stops describing the tool.

**This suite exists because of a specific failure that no fake could catch.** The
stand-ins in `tests/unit/test_acquisition_dezoomify.py` are shell scripts that
write to their last argument whatever it is called, so they are blind to anything
the real binary decides from the filename. A staging path ending `.partial` passed
every one of them and fails outright against the real tool — every tiled fetch in
the deployment would have failed against a green suite. The lesson generalises:
where behaviour is the *binary's* rather than the wrapper's, only the binary can
be the witness.

**The binary's own behaviour is asked of a host that serves what it declares**
(SMK's, which lists PNG and serves it), so a probe here is red for the binary. The
Art Institute's host, which refuses PNG tiles and at times a whole network, has one
probe of its own: that the product's way round it still ends in an image.

**Deselected by default**, on its own marker beside `live_museum`, for the same
two reasons: it costs nothing — the museums' APIs are open and these fetches
are small — but it needs the network *and* the binary, and a suite whose job is to
be green cannot depend on either.

    uv run pytest -m live_binary
"""

import shutil

import httpx
import pytest

from arrt.library.acquisition.dezoomify import JPEG_TILES_NAME, TileOutcome, tile_fetch
from arrt.library.discovery.images import ImageSearchFailure
from arrt.library.sources import jpeg_tiles
from arrt.library.sources.artic import ArticReader

pytestmark = pytest.mark.live_binary

#: A work at SMK, whose service is level 2 and serves PNG, asked for at a low zoom
#: level so the probe costs a handful of tiles rather than a gigapixel walk.
INFO_JSON = "https://iip.smk.dk/iiif/jp2/9g54xm869_KMS1-cropped.tif.jp2/info.json"

#: Brancusi's *Golden Bird*, at the Art Institute.
ARTIC_OBJECT = "https://api.artic.edu/api/v1/artworks/91194"

USER_AGENT = "arrt (contract test)"


@pytest.fixture(autouse=True)
def _needs_the_binary():
    if shutil.which("dezoomify-rs") is None:
        pytest.skip("dezoomify-rs is not installed")


def _fetch(tmp_path, name="work.jpg", url=INFO_JSON, user_agent=USER_AGENT, **kwargs):
    return tile_fetch(
        url,
        destination=tmp_path / "raw" / name,
        tile_cache=tmp_path / "tiles",
        binary="dezoomify-rs",
        user_agent=user_agent,
        max_width=900,
        max_height=900,
        timeout_seconds=180,
        **kwargs,
    )


def _what_the_image_host_says() -> str:
    """The Art Institute's `info.json` for the probe's work, asked plainly: its status, content type and the start of its body.

    The reader reports a refusal by its status alone, which does not say whether the host refused this network outright or
    challenged the caller; the body does.
    """
    header = {"AIC-User-Agent": USER_AGENT}
    record = httpx.get(ARTIC_OBJECT, headers=header, timeout=20.0).json()
    service = f"{record['config']['iiif_url'].rstrip('/')}/{record['data']['image_id']}"
    asked = httpx.get(f"{service}/info.json", headers=header, timeout=20.0)
    return f"{service}/info.json answers HTTP {asked.status_code} ({asked.headers.get('content-type')}): {asked.text[:600]!r}"


def _cached_tiles(tmp_path):
    """The tiles the binary cached: whatever is in the directory but the document Arrt itself may write there."""
    return [path.name for path in (tmp_path / "tiles").iterdir() if path.name != JPEG_TILES_NAME]


def test_a_real_tiled_fetch_produces_a_readable_image(tmp_path):
    from arrt.library.services.imaging import measure

    result = _fetch(tmp_path)

    assert result.outcome is TileOutcome.COMPLETE
    assert result.byte_size > 0
    # The property the whole staging arrangement turns on: whatever the wrapper
    # names the staged file, the bytes the binary writes must be an image this
    # process can open and measure. A path whose extension the binary cannot
    # classify fails here and nowhere else.
    width, height = measure(result.path)
    assert width > 0
    assert height > 0


def test_the_staged_name_keeps_an_extension_the_binary_can_encode_to(tmp_path):
    # Asserts the shape of the name the wrapper chose, against the real tool.
    # `<stem>.partial<suffix>` keeps `.jpg` last; `<name>.partial` does not, and
    # the binary refuses it with "was not recognized as an image format".
    result = _fetch(tmp_path)

    assert result.path is not None
    assert result.path.suffix == ".jpg"
    assert ".partial" in result.path.name
    assert result.path.exists()


def test_the_tile_cache_is_populated_when_the_directory_exists(tmp_path):
    # The recorded behaviour the wrapper's mkdir defends: given a directory the
    # binary caches into it, and given none it warns per tile and caches nothing.
    _fetch(tmp_path)

    assert _cached_tiles(tmp_path)


def test_the_binary_still_asks_for_png_wherever_a_service_lists_it(tmp_path):
    # Why the Art Institute needs its tiles described to it. Red here means the
    # binary's choice changed, and the description may no longer be needed.
    assert _fetch(tmp_path).outcome is TileOutcome.COMPLETE

    cached = _cached_tiles(tmp_path)
    assert cached
    assert all("default.png" in name for name in cached)


def test_the_binary_asks_for_jpeg_when_it_is_handed_the_document_arrt_writes(tmp_path):
    # The same image as the probe above, whose tiles are PNG without the document.
    # Asked of a host that refuses nobody, so red here is the binary's alone.
    response = httpx.get(INFO_JSON, headers={"User-Agent": USER_AGENT}, timeout=20.0)
    response.raise_for_status()
    result = _fetch(tmp_path, url=INFO_JSON.removesuffix("/info.json"), jpeg=jpeg_tiles(response.json()))

    assert result.outcome is TileOutcome.COMPLETE, result.detail
    cached = _cached_tiles(tmp_path)
    assert cached
    assert all("default.jpg" in name for name in cached)


def test_the_art_institutes_tiles_are_fetched_as_jpeg_through_its_reader(tmp_path):
    # The product's whole path to a museum that refuses the PNG it lists: its
    # reader's answer, handed to the wrapper, ending in an image of every tile.
    try:
        locator = ArticReader(user_agent=USER_AGENT).read(ARTIC_OBJECT)
    except ImageSearchFailure as failure:
        pytest.fail(f"{failure}. Asked again, {_what_the_image_host_says()}")
    result = _fetch(
        tmp_path,
        url=locator.url,
        jpeg=locator.jpeg,
        headers=locator.headers,
        # Challenged by the host unless the museum's own header comes with it, as
        # a deployment's default User-Agent is: both name github.com.
        user_agent="probe (+https://github.com/example/probe)",
    )

    assert locator.jpeg is not None
    assert result.outcome is TileOutcome.COMPLETE, result.detail
    cached = _cached_tiles(tmp_path)
    assert cached
    assert all("default.jpg" in name for name in cached)
