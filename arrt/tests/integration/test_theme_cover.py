"""A theme's cover: a work in it, set where the theme is edited, and gone when the work is."""

import httpx
import pytest

from arrt.mcp.server import dispatch


@pytest.fixture
def http(server_url):
    with httpx.Client(base_url=server_url, timeout=30.0) as client:
        yield client


@pytest.fixture
def held(services, ready_work):
    """A theme of two works, the first its cover."""
    first, second = ready_work("First"), ready_work("Second")
    theme = services.display.add_theme(name="Diners")
    for work in (first, second):
        services.display.add_to_theme(theme_id=theme.id, artwork_id=work.id)
    services.display.update_theme(theme.id, cover_work_id=first.id)
    return theme, first, second


def _edit(http, theme_id, **body):
    return http.post(f"/api/themes/{theme_id}", json={"name": "Diners", **body})


def _cover(http, theme_id):
    detail = http.get(f"/api/themes/{theme_id}").json()["theme"]["cover_work_id"]
    listed = [p["theme"] for p in http.get("/api/themes").json()["themes"] if p["theme"]["theme_id"] == theme_id]
    assert [theme["cover_work_id"] for theme in listed] == [detail], "the list and the detail disagree"
    return detail


def test_a_cover_is_set_answered_on_detail_and_list_and_cleared(http, held):
    theme, _, second = held

    changed = _edit(http, theme.id, cover_work_id=second.id)
    after_set = _cover(http, theme.id)
    renamed = _edit(http, theme.id)
    cleared = _edit(http, theme.id, cover_work_id=None)

    assert changed.json()["cover_work_id"] == second.id
    assert after_set == second.id
    assert renamed.json()["cover_work_id"] == second.id, "a body without the key must leave the cover"
    assert cleared.json()["cover_work_id"] is None
    assert _cover(http, theme.id) is None


def test_a_work_not_in_the_theme_is_refused_and_nothing_changes(http, held, ready_work):
    theme, first, _ = held
    outsider = ready_work("Outsider")

    refused = http.post(f"/api/themes/{theme.id}", json={"name": "Renamed", "cover_work_id": outsider.id})

    assert refused.status_code == 400
    assert "cannot be its cover" in refused.json()["error"]
    after = http.get(f"/api/themes/{theme.id}").json()["theme"]
    assert (after["name"], after["cover_work_id"]) == ("Diners", first.id)


def test_an_archived_work_is_refused_as_a_cover(http, held, services):
    theme, _, second = held
    services.catalogue.archive_artwork(second.id)

    refused = _edit(http, theme.id, cover_work_id=second.id)

    assert refused.status_code == 400
    assert "archived" in refused.json()["error"]


@pytest.mark.parametrize("leaving", ["remove", "bulk_remove", "not_this_one_again", "archive", "bulk_archive"])
def test_the_cover_falls_back_to_none_when_its_work_leaves(http, held, services, wall_id, leaving):
    theme, first, second = held
    services.display.activate_theme(theme.id, wall_id=wall_id)

    if leaving == "remove":
        services.display.remove_from_theme(theme_id=theme.id, artwork_id=first.id)
    elif leaving == "bulk_remove":
        services.display.remove_works_from_theme(theme_id=theme.id, artwork_ids=[first.id])
    elif leaving == "not_this_one_again":
        answer = services.display.not_this_one_again(first.id, wall_id=wall_id, scope="theme")
        assert answer.left_theme.cover_work_id is None
    elif leaving == "archive":
        services.catalogue.archive_artwork(first.id)
    else:
        services.catalogue.archive_artworks([second.id, first.id])

    assert _cover(http, theme.id) is None


@pytest.mark.parametrize("leaving", ["remove", "archive"])
def test_another_work_leaving_keeps_the_cover(held, services, leaving):
    theme, first, second = held

    if leaving == "remove":
        services.display.remove_from_theme(theme_id=theme.id, artwork_id=second.id)
    else:
        services.catalogue.archive_artwork(second.id)

    assert services.display.get_theme(theme.id).cover_work_id == first.id


def test_a_start_clears_the_cover_of_a_work_archived_while_nothing_was_listening(held, services, store):
    """An announcement lost between the Library's commit and Programming's handler."""
    theme, first, _ = held
    from dataclasses import replace

    from arrt.persistence.records import ArtworkStatus

    store.update_artwork(replace(store.get_artwork(first.id), status=ArtworkStatus.ARCHIVED))
    assert services.display.get_theme(theme.id).cover_work_id == first.id

    services.reconcile()

    assert services.display.get_theme(theme.id).cover_work_id is None


def test_an_assistant_sets_reads_and_clears_the_cover_where_it_edits_a_theme(services, held):
    theme, _, second = held

    set_ = dispatch(services, "art_theme", {"action": "update", "theme_id": theme.id, "cover_work_id": second.id})
    renamed = dispatch(services, "art_theme", {"action": "update", "theme_id": theme.id, "name": "Late diners"})
    read = dispatch(services, "art_theme", {"action": "get", "theme_id": theme.id})
    listed = dispatch(services, "art_theme", {"action": "list"})
    cleared = dispatch(services, "art_theme", {"action": "update", "theme_id": theme.id, "cover_work_id": ""})

    assert set_["theme"]["cover_work_id"] == second.id
    assert renamed["theme"]["cover_work_id"] == second.id
    assert read["theme"]["cover_work_id"] == second.id
    assert [t["cover_work_id"] for t in listed["themes"]] == [second.id]
    assert cleared["theme"]["cover_work_id"] is None


#: A theme's introduction: two thousand characters and more, over several lines.
INTRODUCTION = "\n\n".join(["A paragraph of the wall text. " * 17] * 4).strip()


def test_a_theme_s_introduction_takes_two_thousand_characters_with_line_breaks_over_http(http):
    assert len(INTRODUCTION) >= 2000
    assert "\n\n" in INTRODUCTION

    created = http.post("/api/themes", json={"name": "Long", "description": INTRODUCTION}).json()
    edited = http.post(f"/api/themes/{created['theme_id']}", json={"name": "Long", "description": INTRODUCTION * 2}).json()

    assert created["description"] == INTRODUCTION
    assert edited["description"] == INTRODUCTION * 2


def test_a_theme_s_introduction_takes_two_thousand_characters_with_line_breaks_over_mcp(services):
    created = dispatch(services, "art_theme", {"action": "create", "name": "Long", "description": INTRODUCTION})
    theme_id = created["theme"]["theme_id"]
    edited = dispatch(services, "art_theme", {"action": "update", "theme_id": theme_id, "description": INTRODUCTION * 2})

    assert created["theme"]["description"] == INTRODUCTION
    assert edited["theme"]["description"] == INTRODUCTION * 2
