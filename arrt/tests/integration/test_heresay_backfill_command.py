"""`python -m arrt heresay backfill`, through the entry point's own dispatch, with the plugins loaded as the server loads them.

No request leaves the process: a transport that refuses every request is installed, and the one run here that is not
a dry one answers with what two museums were recorded answering. What each way a page can end does to the runs after it
is in `tests/unit/test_heresay_backfill.py`.
"""

from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest
from test_startup import _stub_settings

from arrt import __main__ as entry
from arrt.persistence.file import open_catalogue_file
from arrt.persistence.heresay_outbox import Outbox
from arrt.persistence.records import AcquisitionMethod, Artwork, RightsStatus, Source, SourceClass
from arrt.persistence.sqlite import SqliteCatalogue

ARTIC_PAGE = "https://www.artic.edu/artworks/27992/a-sunday-on-la-grande-jatte-1884"
ELSEWHERE = "https://www.example.org/works/1"
FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
#: A Rijksmuseum page is the first of the three records its reader asks for.
RIJKS_PAGE = "https://id.rijksmuseum.nl/200100873"
RIJKS_LINKED = "https://id.rijksmuseum.nl/202100873"
#: A Yale page is not the address of its record.
YALE_PAGE = "https://artgallery.yale.edu/collections/objects/12507"
YALE_RECORD = "https://manifests.collections.yale.edu/yuag/obj/12507"
YALE_IMAGE = "https://images.collections.yale.edu/iiif/2/yuag:3b072179-2fc7-42bc-87cc-9ee4d782b270/info.json"
#: What each museum was recorded answering, by address.
RECORDED = {
    RIJKS_PAGE: "rijksmuseum/record_elsken_in_copyright.json",
    RIJKS_LINKED: "rijksmuseum/visualitem_elsken_in_copyright.json",
    "https://id.rijksmuseum.nl/500658470110110757597": "rijksmuseum/digital_elsken_in_copyright.json",
    "https://iiif.micr.io/NYkLJ/info.json": "rijksmuseum/info_elsken_in_copyright.json",
    YALE_RECORD: "yale/manifest_yuag_12507_night_cafe.json",
    YALE_IMAGE: "yale/info_yuag_night_cafe.json",
}


@pytest.fixture(autouse=True)
def no_museum(monkeypatch):
    """Any request through httpx's own transport fails the test that made it."""

    def refuse(self, request):
        raise AssertionError(f"a backfill dry run asked {request.url.host}")

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", refuse)


def hold(art_root, *urls):
    """A catalogue file with one work per address, the way a server that held them left it."""
    catalogue_file = open_catalogue_file(art_root / "catalogue.sqlite")
    catalogue = SqliteCatalogue(catalogue_file)
    moment = datetime(2026, 12, 22, tzinfo=UTC)
    for number, url in enumerate(urls):
        catalogue.add_artwork(Artwork(id=f"w{number}", title=f"Work {number}", created_at=moment))
        catalogue.add_source(
            Source(
                id=f"s{number}",
                artwork_id=f"w{number}",
                url=url,
                provider="artic",
                source_class=SourceClass.INSTITUTIONAL,
                acquisition_method=AcquisitionMethod.DEZOOMIFY,
                rights_status=RightsStatus.UNKNOWN,
            )
        )
    catalogue_file.close()


def test_a_dry_run_counts_the_pages_a_run_would_read_and_asks_no_museum(tmp_path, monkeypatch, capsys):
    art_root = tmp_path / "art"
    _stub_settings(monkeypatch, art_root)
    monkeypatch.setenv("ARTIC_USER_AGENT", "arrt-tests/0")
    hold(art_root, ARTIC_PAGE, ELSEWHERE)

    code = entry._heresay(["backfill", "--dry-run", "--limit", "5", "--pace", "0.25"])

    printed = capsys.readouterr().out
    assert code == 0
    assert "artic        would read 1; set aside after 3 tries 0; already read 0; not readable here 0" in printed
    assert "(no plugin)  would read 0; set aside after 3 tries 0; already read 0; not readable here 1" in printed
    assert "Dry run: no museum was asked and nothing was marked." in printed
    assert not Outbox.under(art_root).backfilled(ARTIC_PAGE)


def test_runs_after_one_that_failed_ask_again_only_for_the_record_a_museum_did_not_give(tmp_path, monkeypatch, capsys):
    """Through the plugins as the server loads them, whose readers run on threads of the host's.

    The Rijksmuseum answers for the object and not for the record it links to; Yale answers for the object and says its
    image is not there. The first page is asked again though its own address is queued, and the second is not.
    """
    art_root = tmp_path / "art"
    _stub_settings(monkeypatch, art_root)
    hold(art_root, RIJKS_PAGE, YALE_PAGE)
    asked: list[str] = []
    refused = {RIJKS_LINKED: 503, YALE_IMAGE: 404}

    def museums(transport, request):
        url = str(request.url)
        asked.append(url)
        if url in refused:
            return httpx.Response(refused[url])
        return httpx.Response(200, content=(FIXTURES / RECORDED[url]).read_bytes(), headers={"content-type": "application/json"})

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", museums)

    def run() -> list[str]:
        asked.clear()
        assert entry._heresay(["backfill", "--pace", "0"]) == 0
        return capsys.readouterr().out.splitlines()

    assert run() == [
        (
            "rijksmuseum  read 0; told 0; not told 0; gone 0; failed 1; set aside after 3 tries 0; "
            "already read 0; not readable here 0"
        ),
        (
            "yale         read 1; told 1; not told 0; gone 0; failed 0; set aside after 3 tries 0; "
            "already read 0; not readable here 0"
        ),
    ]
    del refused[RIJKS_LINKED]
    assert run() == [
        (
            "rijksmuseum  read 1; told 1; not told 0; gone 0; failed 0; set aside after 3 tries 0; "
            "already read 0; not readable here 0"
        ),
        (
            "yale         read 0; told 0; not told 0; gone 0; failed 0; set aside after 3 tries 0; "
            "already read 1; not readable here 0"
        ),
    ]
    assert asked[0] == RIJKS_PAGE
    assert not any("yale.edu" in url for url in asked)
    run()
    assert asked == []


def test_a_sound_record_naming_an_image_its_reader_will_not_take_is_set_aside_by_the_third_run(tmp_path, monkeypatch, capsys):
    """Yale's manifest as recorded, but for the host its image is on, which its reader refuses with nothing more asked."""
    art_root = tmp_path / "art"
    _stub_settings(monkeypatch, art_root)
    hold(art_root, YALE_PAGE)
    manifest = (FIXTURES / RECORDED[YALE_RECORD]).read_bytes()
    elsewhere = manifest.replace(b"images.collections.yale.edu", b"images.elsewhere.test")
    assert elsewhere != manifest
    asked: list[str] = []

    def museum(transport, request):
        asked.append(str(request.url))
        return httpx.Response(200, content=elsewhere, headers={"content-type": "application/json"})

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", museum)
    ends = []
    for _run in range(4):
        assert entry._heresay(["backfill", "--pace", "0"]) == 0
        (line,) = (line for line in capsys.readouterr().out.splitlines() if line.startswith("yale"))
        ends.append(line.partition("gone 0; ")[2].partition("; already")[0])

    assert ends == [
        "failed 1; set aside after 3 tries 0",
        "failed 1; set aside after 3 tries 0",
        "failed 0; set aside after 3 tries 1",
        "failed 0; set aside after 3 tries 1",
    ]
    assert asked == [YALE_RECORD] * 3


def test_a_plugin_that_declined_here_has_its_pages_counted_as_not_readable(tmp_path, monkeypatch, capsys):
    art_root = tmp_path / "art"
    _stub_settings(monkeypatch, art_root)
    monkeypatch.delenv("ARTIC_USER_AGENT", raising=False)
    hold(art_root, ARTIC_PAGE)

    assert entry._heresay(["backfill", "--dry-run"]) == 0

    assert "artic        would read 0; set aside after 3 tries 0; already read 0; not readable here 1" in capsys.readouterr().out


def test_without_a_catalogue_it_says_so_and_fails(tmp_path, monkeypatch, capsys):
    _stub_settings(monkeypatch, tmp_path / "art")

    assert entry._heresay(["backfill", "--dry-run"]) == 1

    assert "There is no catalogue at" in capsys.readouterr().out


def test_the_command_without_an_action_still_reads_the_queue(tmp_path, monkeypatch, capsys):
    art_root = tmp_path / "art"
    _stub_settings(monkeypatch, art_root)

    assert entry._heresay([]) == 0

    assert "does not exist yet" in capsys.readouterr().out
