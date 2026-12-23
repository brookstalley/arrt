"""`python -m arrt heresay backfill`, through the entry point's own dispatch, with the plugins loaded as the server loads them.

Only a dry run, so no reader is called and nothing is asked of a museum; a transport that refuses every request is
installed to say so if one ever were. The pieces that read a museum are in `tests/unit/test_heresay_backfill.py`.
"""

from datetime import UTC, datetime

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
    assert "artic        would read 1; already read 0; not readable here 0" in printed
    assert "(no plugin)  would read 0; already read 0; not readable here 1" in printed
    assert "Dry run: no museum was asked and nothing was marked." in printed
    assert not Outbox.under(art_root).backfilled(ARTIC_PAGE)


def test_a_plugin_that_declined_here_has_its_pages_counted_as_not_readable(tmp_path, monkeypatch, capsys):
    art_root = tmp_path / "art"
    _stub_settings(monkeypatch, art_root)
    monkeypatch.delenv("ARTIC_USER_AGENT", raising=False)
    hold(art_root, ARTIC_PAGE)

    assert entry._heresay(["backfill", "--dry-run"]) == 0

    assert "artic        would read 0; already read 0; not readable here 1" in capsys.readouterr().out


def test_without_a_catalogue_it_says_so_and_fails(tmp_path, monkeypatch, capsys):
    _stub_settings(monkeypatch, tmp_path / "art")

    assert entry._heresay(["backfill", "--dry-run"]) == 1

    assert "There is no catalogue at" in capsys.readouterr().out


def test_the_command_without_an_action_still_reads_the_queue(tmp_path, monkeypatch, capsys):
    art_root = tmp_path / "art"
    _stub_settings(monkeypatch, art_root)

    assert entry._heresay([]) == 0

    assert "does not exist yet" in capsys.readouterr().out
