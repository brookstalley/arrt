"""Status's Heresay panel in a real browser: what waits, and whether sending is on, read at desktop and phone width.

The JSON tests (`tests/integration/test_heresay_status.py`) hold the counts the
route serves; this holds that the page puts them in front of a reader, and that
the panel fits a phone without the page scrolling sideways.
"""

from datetime import UTC, datetime

import pytest

pytest.importorskip(
    "playwright.sync_api",
    reason="the browser suite needs its own dependency group: uv sync --group browser",
)

from playwright.sync_api import expect

from arrt.persistence.heresay_outbox import Kind, Outbox

SEARCH = {
    "reader": "arrt-artic",
    "audience": "product",
    "provider": "artic",
    "query": "Seurat",
    "scope": {"limit": "10"},
    "retrieved_at": "2026-11-29T11:59:58Z",
    "duration_ms": 412,
    "result_count": 0,
    "error": None,
    "degradation": None,
    "results": [],
}


@pytest.fixture
def heresay_outbox(tmp_path):
    box = Outbox(tmp_path / "heresay" / "outbox.sqlite", now=lambda: datetime(2026, 11, 29, 12, 0, tzinfo=UTC), release="0.11.0")
    for number in range(3):
        box.put(Kind.SEARCH, source="artic", payload={**SEARCH, "query": f"Seurat {number}"})
    yield box
    box.close()


def heresay_panel(ui):
    ui.open("#health")
    panel = ui.page.locator("#view .panel.heresay-reading")
    expect(panel.get_by_role("heading", name="Heresay")).to_be_visible()
    return panel


def test_with_sending_off_status_says_what_waits_and_that_nothing_leaves(ui):
    panel = heresay_panel(ui)

    expect(panel.locator(".reading-sentence")).to_contain_text("3 items (")
    expect(panel.locator(".reading-sentence")).to_contain_text("Sending is off, so nothing leaves the machine.")
    expect(panel).to_contain_text("Off: nothing leaves the machine")
    expect(panel).to_contain_text("Never")
    # Nothing refused, so the fact is left out rather than stating a zero.
    expect(panel).not_to_contain_text("Refused")


def test_the_panel_fits_a_phone(ui):
    ui.page.set_viewport_size({"width": 390, "height": 844})
    panel = heresay_panel(ui)

    expect(panel.locator(".reading-sentence")).to_be_visible()
    box = panel.bounding_box()  # one-shot: the panel is drawn (its sentence was waited for above), and nothing moves after
    assert box is not None
    assert box["x"] >= 0
    assert box["x"] + box["width"] <= 390
    assert ui.page.evaluate("() => document.documentElement.scrollWidth") <= 390  # one-shot: read once, as the box above
