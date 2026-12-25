"""The private note on a work: written and read by the person, and sent nowhere else.

Each privacy test reads the payload its builder actually produces, with a note
on the work, and asserts the words are not in it: the wall's feed, a label, the
Player's client document, the mat model's request, discovery's request, Ask's
prompt and tool answers, every MCP answer about the work, and Heresay's queue.
"""

import contextlib
import json
import logging
import threading
from datetime import UTC, datetime

import httpx
import pytest
from fakes import a_work_list
from heresay_museum import INSTANT, RECORD, answering, plugin_on
from scripted_model import ScriptedModel, calls, says

from arrt.library.acquisition.mat import MatEngine
from arrt.library.discovery.openrouter import OpenRouterClient
from arrt.library.heresay.backfill import Backfill, source_pages
from arrt.library.services.catalogue import MAX_NOTE_CHARS, NoteAsRead, NoteChanged
from arrt.library.sources.loading import Route
from arrt.mcp.server import dispatch
from arrt.persistence.discovery_records import InitiatedBy
from arrt.persistence.heresay_outbox import Outbox
from arrt.persistence.records import AcquisitionMethod, RightsStatus, SourceClass

#: Words no payload has any other reason to carry.
SECRET = "Quixotry-7731: saw this with my mother the week she was ill."
MARK = "Quixotry-7731"


@pytest.fixture
def http(server_url):
    with httpx.Client(base_url=server_url, timeout=30.0) as client:
        yield client


@pytest.fixture
def noted(services, ready_work):
    """A work a wall can show, with a private note on it."""
    work = ready_work()
    services.catalogue.set_note(work.id, SECRET)
    return work


def _detail(http, work_id):
    return http.get(f"/api/works/{work_id}").json()


def _put(http, work_id, note):
    return http.put(f"/api/works/{work_id}/note", json={"note": note})


# -- writing and reading ---------------------------------------------------------


def test_a_note_is_kept_with_its_line_breaks_and_answered_on_the_detail(http, ready_work, services):
    work = ready_work()
    before = _detail(http, work.id)

    written = _put(http, work.id, "  First line.\r\nSecond line.\n\nFourth.  ")

    assert before["note"] is None
    assert before["note_updated_at"] is None
    assert written.status_code == 200, written.text
    assert written.json()["note"] == "First line.\nSecond line.\n\nFourth."
    assert _detail(http, work.id)["note"] == written.json()["note"]
    assert _detail(http, work.id)["note_updated_at"] == written.json()["note_updated_at"] is not None


@pytest.mark.parametrize("blank", ["", "   \n\t "], ids=["empty", "blank"])
def test_an_empty_or_blank_note_clears_it(http, noted, blank):
    cleared = _put(http, noted.id, blank)

    assert cleared.status_code == 200
    assert cleared.json()["note"] is None
    assert cleared.json()["note_updated_at"] is None


def test_a_note_at_the_cap_is_taken_and_one_over_is_refused_by_name_leaving_the_old_one(http, noted):
    over = _put(http, noted.id, "a" * (MAX_NOTE_CHARS + 1))
    kept = _detail(http, noted.id)["note"]
    at = _put(http, noted.id, "a" * MAX_NOTE_CHARS)

    assert MAX_NOTE_CHARS == 4000
    assert over.status_code == 400
    assert "longer than the 4000" in over.json()["error"]
    assert kept == SECRET
    assert at.status_code == 200
    assert len(at.json()["note"]) == 4000


def test_a_note_on_no_work_is_not_found(http):
    assert _put(http, "nothing", "x").status_code == 404


def test_saving_the_work_again_keeps_its_note(noted, services):
    """Every other write of a work goes through the whole record, which holds no note."""
    services.catalogue.set_commentary(noted.id, "A label line.")
    services.catalogue.archive_artwork(noted.id)

    assert services.catalogue.work_note(noted.id).text == SECRET


def test_a_note_is_not_on_a_list_card_and_adds_no_history_line(http, noted):
    listing = http.get("/api/works").text
    history = http.get("/api/history").text

    assert noted.id in listing
    assert MARK not in listing
    assert MARK not in history


def test_the_words_of_a_note_are_never_logged(noted, services, caplog):
    with caplog.at_level(logging.DEBUG):
        services.catalogue.set_note(noted.id, SECRET + " again")

    assert any(getattr(record, "event", None) == "catalogue.note_set" for record in caplog.records)
    assert MARK not in "".join(f"{record.getMessage()} {record.__dict__}" for record in caplog.records)


# -- which note is replaced --------------------------------------------------------


def _replace(http, work_id, note, *, replaces):
    return http.put(f"/api/works/{work_id}/note", json={"note": note, "replaces": replaces})


def test_a_note_replaces_the_one_its_writer_read(http, ready_work):
    work = ready_work()

    first = _replace(http, work.id, "First.", replaces=None)
    second = _replace(http, work.id, "Second.", replaces=first.json()["note_updated_at"])
    cleared = _replace(http, work.id, "", replaces=second.json()["note_updated_at"])

    assert [answer.status_code for answer in (first, second, cleared)] == [200, 200, 200]
    assert second.json()["note"] == "Second."
    assert cleared.json()["note"] is None


@pytest.mark.parametrize("read", ["an older note", "no note"])
def test_a_note_nobody_read_is_not_replaced_and_is_answered_instead(http, ready_work, read):
    work = ready_work()
    older = _put(http, work.id, "What both screens read.").json()["note_updated_at"] if read == "an older note" else None
    there = _put(http, work.id, SECRET).json()

    refused = _replace(http, work.id, "From this screen.", replaces=older)

    assert refused.status_code == 409
    assert refused.json()["error"] == "The note was changed somewhere else since it was read here. Nothing was replaced."
    assert (refused.json()["note"], refused.json()["note_updated_at"]) == (SECRET, there["note_updated_at"])
    assert _detail(http, work.id)["note"] == SECRET
    # And what the refusal carried is what the next try replaces.
    assert _replace(http, work.id, "Mine.", replaces=refused.json()["note_updated_at"]).status_code == 200


def test_a_note_cleared_meanwhile_is_answered_as_no_note(http, noted):
    read = _detail(http, noted.id)["note_updated_at"]
    _put(http, noted.id, "")

    refused = _replace(http, noted.id, "More of it.", replaces=read)

    assert refused.status_code == 409
    assert (refused.json()["note"], refused.json()["note_updated_at"]) == (None, None)
    assert _detail(http, noted.id)["note"] is None


def test_the_same_words_sent_again_are_no_conflict(http, noted):
    """The first save landed and its answer was lost, so the page sends it again over the note from before it."""
    before = _detail(http, noted.id)["note_updated_at"]
    landed = _replace(http, noted.id, "Kept.", replaces=before).json()

    again = _replace(http, noted.id, "Kept. ", replaces=before)

    assert again.status_code == 200
    assert (again.json()["note"], again.json()["note_updated_at"]) == ("Kept.", landed["note_updated_at"])


def test_two_saves_at_once_over_one_note_replace_it_once(services, noted, store, monkeypatch):
    """Both read the note before either writes, unless reading and writing are one act."""
    read = services.catalogue.work_note(noted.id).updated_at
    both_have_read = threading.Barrier(2)
    answer = store.get_work_note

    def read_and_wait(artwork_id):
        note = answer(artwork_id)
        with contextlib.suppress(threading.BrokenBarrierError):
            both_have_read.wait(timeout=1.0)
        return note

    monkeypatch.setattr(store, "get_work_note", read_and_wait)
    refused = []

    def save(words):
        try:
            services.catalogue.set_note(noted.id, words, replacing=NoteAsRead(updated_at=read))
        except NoteChanged as changed:
            refused.append((words, changed.current.text))

    writers = [threading.Thread(target=save, args=(words,)) for words in ("One.", "Two.")]
    for writer in writers:
        writer.start()
    for writer in writers:
        writer.join(30.0)

    monkeypatch.undo()
    kept = services.catalogue.work_note(noted.id).text
    assert refused == [({"One.": "Two.", "Two.": "One."}[kept], kept)]


def test_a_refusal_never_logs_either_note(http, noted, caplog):
    with caplog.at_level(logging.DEBUG):
        assert _replace(http, noted.id, MARK + " too", replaces=None).status_code == 409

    assert MARK not in "".join(f"{record.getMessage()} {record.__dict__}" for record in caplog.records)


# -- never to a wall, a Player or a label ------------------------------------------


def test_no_wall_feed_client_document_or_label_carries_the_note(services, wall_id, noted):
    theme = services.display.add_theme(name="Late night")
    services.display.add_to_theme(theme_id=theme.id, artwork_id=noted.id)
    services.display.activate_theme(theme.id, wall_id=wall_id)
    client = services.clients.add_client(name="The Pi in the hall")
    services.access.issue(client.id)
    services.clients.assign_wall(wall_id, client_id=client.id, output="hdmi-a-1")
    label = services.clients.add_label(wall_id, client_id=client.id, output="epd-0").label
    services.display.record_heartbeat(wall_id, {"current_work_id": noted.id, "reported_at": datetime.now(UTC).isoformat()})

    feed = services.display.published_manifest_v2(wall_id).decode()
    captions = services.clients.label_document(label.id).decode()
    told = services.clients.client_document(client.id).decode()

    assert noted.id in feed, "the feed does not carry the work, so it proves nothing"
    assert "Nighthawks" in captions, "the label does not carry the work, so it proves nothing"
    assert MARK not in feed + captions + told


# -- never to a model ----------------------------------------------------------------


@pytest.fixture
def asked_of_the_mat_model():
    return []


@pytest.fixture
def mat_engine(asked_of_the_mat_model):
    def handle(request: httpx.Request) -> httpx.Response:
        asked_of_the_mat_model.append(request.content.decode())
        answer = {"hex_rgb": "#27285b", "lab_l": 18, "lab_a": 12, "lab_b": -28, "reason": "Indigo."}
        return httpx.Response(
            200,
            json={
                "model": "test/model",
                "choices": [{"finish_reason": "stop", "message": {"content": json.dumps(answer)}}],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1, "cost": 0.0001},
            },
        )

    client = OpenRouterClient(
        "test-key", model="test/model", max_output_tokens=2000, client=httpx.Client(transport=httpx.MockTransport(handle))
    )
    return MatEngine(client, image_max_edge=768)


def test_the_mat_model_is_not_shown_the_note(services, ready_work, settings, decodable_jpeg, asked_of_the_mat_model):
    work = ready_work(mat=False)
    decodable_jpeg(settings.art_root / f"raw/{work.id}.tif", width=600, height=400)
    services.catalogue.set_note(work.id, SECRET)

    services.preparation.choose_mat(work.id)

    assert len(asked_of_the_mat_model) == 1
    assert MARK not in asked_of_the_mat_model[0]


def test_discovery_is_not_told_the_note(services, runner, engine, noted):
    engine.result = a_work_list()

    runner.start(intent_text="more like the ones I have", initiated_by=InitiatedBy.WEB_UI)

    assert len(engine.requests) == 1
    assert MARK not in repr(engine.requests[0])


@pytest.fixture
def ask_model():
    return ScriptedModel(replies=[])


def test_ask_is_never_given_the_note_by_its_prompt_or_its_tools(server_url, ask_model, noted):
    ask_model.replies += [
        calls(("art_catalogue", {"action": "get", "artwork_id": noted.id})),
        calls(("art_catalogue", {"action": "list"})),
        says("Done."),
    ]
    thread_id = httpx.post(f"{server_url}/api/ask/threads").json()["thread_id"]

    reply = httpx.post(f"{server_url}/api/ask/threads/{thread_id}/replies", json={"words": "Tell me about it"}, timeout=30)

    shown = "\n".join(str(message.content) for turn in ask_model.seen for message in turn)
    assert noted.id in shown, "Ask never read the work, so this proves nothing"
    assert MARK not in shown + reply.text


def test_no_assistant_answer_about_the_work_carries_the_note(services, wall_id, noted):
    """MCP is how a connected assistant, a model, reads this server: it is given no twin of the note's read."""
    theme = services.display.add_theme(name="Late night")
    services.display.add_to_theme(theme_id=theme.id, artwork_id=noted.id)
    services.display.activate_theme(theme.id, wall_id=wall_id)
    asked = [
        ("art_catalogue", {"action": "get", "artwork_id": noted.id}),
        ("art_catalogue", {"action": "list"}),
        ("art_catalogue", {"action": "history"}),
        ("art_catalogue", {"action": "mat", "artwork_id": noted.id}),
        ("art_catalogue", {"action": "sources", "artwork_id": noted.id}),
        ("art_theme", {"action": "get", "theme_id": theme.id}),
        ("art_theme", {"action": "placements", "artwork_id": noted.id}),
        ("art_display", {"action": "walls"}),
        ("art_display", {"action": "preview", "theme_id": theme.id, "wall_id": wall_id}),
        ("art_catalogue", {"action": "set_commentary", "artwork_id": noted.id, "commentary": "A line."}),
        ("art_catalogue", {"action": "archive", "artwork_id": noted.id}),
    ]

    answers = [(arguments["action"], dispatch(services, tool, arguments)) for tool, arguments in asked]

    assert [action for action, answer in answers if answer.get("success") is not True] == []
    assert MARK not in json.dumps([answer for _, answer in answers], default=str)


# -- never to Heresay ----------------------------------------------------------------


def test_heresay_is_queued_nothing_of_the_note(services, store, tmp_path, noted):
    url = "https://www.artic.edu/artworks/1/a-work"
    services.catalogue.add_source(
        artwork_id=noted.id,
        url=url,
        provider="artic",
        source_class=SourceClass.INSTITUTIONAL,
        acquisition_method=AcquisitionMethod.DEZOOMIFY,
        rights_status=RightsStatus.UNKNOWN,
    )
    outbox = Outbox(tmp_path / "heresay" / "outbox.sqlite", now=lambda: INSTANT)
    record = json.loads(RECORD)
    record["data"]["id"] = 1
    reader = plugin_on(outbox, answering(json.dumps(record).encode())).reader
    try:
        Backfill(
            outbox,
            route=lambda _url, _provider: Route(plugin="artic", reader=reader) if _url == url else Route(),
            sleep=lambda _seconds: None,
            monotonic=lambda: 0.0,
        ).run(source_pages(store))
        queued = outbox.next_waiting(1000)
    finally:
        outbox.close()

    assert queued, "nothing was queued, so this proves nothing"
    assert MARK not in repr([(item.payload, item.key) for item in queued])
