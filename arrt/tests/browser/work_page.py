"""A work's page with every answer it asks for chosen by the test.

The page is drawn from the dossier and the placements, and then asks for the work's life
with the household, what is like it here and what it leads to elsewhere, and the units
sizes are said in. `serve_a_work` answers all of them, so a test about one says nothing
of the rest and none reaches a registry.
"""

from page_ui import Ui
from payloads import a_catalogue_work

from arrt.http.models import BetterScanOut, BetterScansOut, EarlierImageOut, MatColorOut, WorkDetailOut

LIFE = {
    "added_at": "2026-05-02T09:00:00Z",
    "first_hung_at": None,
    "last_hung_at": None,
    "times_hung": 0,
    "walls": [],
    "counted_since": None,
}


def a_work_detail(work: dict, **overrides) -> dict:
    """`GET /api/works/{id}` for `work`, held to the server's own model, with its mat current."""
    mat = work.get("mat")
    colours = [MatColorOut(hex_rgb=mat, method="manual", is_current=True, reason=None, chosen_at=LIFE["added_at"])] if mat else []
    fields = {"work": a_catalogue_work(), "original": None, "sources": [], "renditions": [], "mat_colors": colours, "get": None}
    detail = WorkDetailOut(**{**fields, **overrides}).model_dump(mode="json")
    # The work itself as given: it carries what the shared pieces read, its picture's
    # size and its mat, beside the model's own fields.
    return {**detail, "work": work}


def an_offer(qid: str, title: str, *, reasons=(("artist", "Edward Hopper"),), **overrides) -> dict:
    """A work not held, as a `…/beyond` route offers one, with a Commons picture."""
    return {
        "qid": qid,
        "title": title,
        "artist": "Edward Hopper",
        "artist_qid": "Q203401",
        "year": 1927,
        "image": f"https://commons.wikimedia.org/wiki/Special:FilePath/{qid}.jpg",
        "state": "image_found",
        "in_review": None,
        "reasons": [{"kind": kind, "value": value} for kind, value in reasons],
        **overrides,
    }


def beyond(*offers: dict, state: str = "ready", reason: str | None = None, complete: bool = True) -> dict:
    return {"beyond": list(offers), "state": state, "reason": reason, "complete": complete}


def a_better_scan(key: str = "a" * 64, **overrides) -> dict:
    """A bigger scan of a held work, a museum's own of the same picture, which one press takes."""
    fields = {
        "key": key,
        "provider": "smk",
        "url": f"https://smk.example/{key[:6]}.jpg",
        "title": "Swans",
        "artist": "Ejler Bille",
        "width": 9000,
        "height": 6750,
        "same_picture": True,
        "needs_comparing": False,
        "progress": "offered",
        "detail": None,
    }
    return BetterScanOut(**{**fields, **overrides}).model_dump(mode="json")


#: How long the page waits before it asks again, in milliseconds: `ASK_AGAIN` in `core/better.js`.
ASKS_AGAIN_AFTER = 2000


def ask_again(ui: Ui) -> None:
    """Let the page's wait between askings pass, its clock being the test's (`clock.install`)."""
    ui.page.clock.run_for(ASKS_AGAIN_AFTER)


def better_scans(work: dict, *scans: dict, state: str = "looked", earlier=None, **overrides) -> dict:
    """`GET /api/works/{id}/better-scans`; `earlier` is the `(width, height)` of the picture it can go back to.

    The picture held is told from another by its size here, unless `content_hash` says which it is.
    """
    size = work.get("picture") or {}
    before = None if earlier is None else EarlierImageOut(width=earlier[0], height=earlier[1], replaced_at=LIFE["added_at"])
    fields = {
        "artwork_id": work["artwork_id"],
        "title": work["title"],
        "state": state,
        "note": None,
        "width": size.get("width"),
        "height": size.get("height"),
        "scans": list(scans),
        "left_out": 0,
        "silent": [],
        "looked_at": None if state == "not_looked" else LIFE["added_at"],
        "earlier": before,
    }
    fields["content_hash"] = f"{overrides.get('width', fields['width'])}x{overrides.get('height', fields['height'])}"
    return BetterScansOut(**{**fields, **overrides}).model_dump(mode="json")


def serve_a_work(ui: Ui, work: dict, *, detail=None, life=None, related=(), leads_to=None, units: str = "metric") -> str:
    """Answer everything the page of `work` asks for, but its picture; its path under `/api`.

    `related` is `(work, reasons)` pairs, and `leads_to` one `beyond` answer or several,
    each given in turn.
    """
    path = f"**/api/works/{work['artwork_id']}"
    ui.serve(path, a_work_detail(work, **(detail or {})))
    ui.serve(f"{path}/placements", {"themes": [], "excluded_at": None})
    ui.serve(f"{path}/life", {**LIFE, **(life or {})})
    ui.serve(f"{path}/related", {"related": [{"work": one, "reasons": reasons} for one, reasons in related]})
    ui.serve(f"{path}/beyond", leads_to or beyond())
    ui.serve(f"{path}/better-scans", better_scans(work, state="not_looked"))
    ui.serve("**/api/settings", {"settings": [{"key": "label_units", "value": units}]})
    ui.serve_image("**/Special:FilePath/**")
    return path
