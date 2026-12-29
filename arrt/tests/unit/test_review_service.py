"""Composing a proposed work the way a curator judging it needs to see it.

The gate this surface implements is the product's only protection for the people
who never opted in and see whatever is on the wall, and its whole content is that
the reviewing surface shows the image. So these tests are mostly about what
travels *beside* the picture — because a thumbnail alone is precisely the failure
mode: a 900-pixel scan and a 6000-pixel one are indistinguishable in a grid and
are not the same thing on a wall.
"""

from dataclasses import replace
from datetime import timedelta
from io import BytesIO
from types import SimpleNamespace

import pytest
from fakes import FakeRegistry
from PIL import Image
from registry_scenes import a_proposal

from arrt.http.routes.shapes import candidate_card_out
from arrt.library.discovery.phase_two import UNATTRIBUTED_RECORD
from arrt.library.registry import CommonsFile, RegistryWork
from arrt.library.services.previews import INLINE_MAX_EDGE_PX, inline_preview
from arrt.library.services.review import MAX_REVIEW_LIMIT
from arrt.persistence.discovery_records import RunKind, Verdict
from arrt.persistence.records import RecordFacts
from arrt.services.errors import ServiceError

A_LAKE = CommonsFile("https://commons.wikimedia.org/wiki/Special:FilePath/A%20Lake.jpg")


def a_picture(width=800, height=600, *, color=(90, 70, 140), fmt="JPEG", mode="RGB") -> bytes:
    buffer = BytesIO()
    Image.new(mode, (width, height), color).save(buffer, format=fmt)
    return buffer.getvalue()


@pytest.fixture
def preview(services):
    """Keep a decodable picture in the picture store and return the path a row records.

    Paths in a record are relative to `ART_ROOT`; the file has to be where the
    store resolves that path, which is the pairing every test here depends on
    and nothing else would catch if it broke. Each name is its own instance.
    """

    def _write(name="a.jpg", *, width=800, height=600, color=(90, 70, 140)):
        kept = services.pictures.put("artic", f"https://museum.example/{name}", a_picture(width, height, color=color))
        return services.pictures.relative(kept)

    return _write


# -- what a thumbnail cannot convey -------------------------------------------


def test_an_instance_reports_its_verdict_against_the_quality_minimum(services, resolved_work, add_image):
    # 900x700 is `api-contract.md`'s own worked example, so this pins the
    # surface against the verdict the artifact promises a curator.
    work = resolved_work()
    add_image(work, url="https://museum.example/small", estimated_width=900, estimated_height=700)

    listing = services.review.list_images(work.id)
    small = next(view for view in listing.instances if view.image.url.endswith("/small"))

    assert str(small.fit) == "below_minimum"
    assert (small.image.estimated_width, small.image.estimated_height) == (900, 700)


def test_an_instance_below_the_minimum_is_offered_rather_than_withheld(services, propose, add_image):
    # Shown, labelled, and selectable — never hidden. The curator may take it
    # anyway, and that judgement is the product. What it is excluded from is
    # being chosen *for* them, which is why nothing is on offer here.
    work = propose()
    add_image(work, estimated_width=600, estimated_height=450)

    listing = services.review.list_images(work.id)
    view = services.review.get_work(work.id)

    assert [str(instance.fit) for instance in listing.instances] == ["below_minimum"]
    assert view.shown_is_on_offer is False, "an instance below the minimum is never selected automatically"
    # But it is still pictured. A row that carried no image because nothing was
    # auto-selected would hide it one level above where "never hidden" is written.
    assert view.shown is not None
    assert view.instances_held == 1


def test_an_instance_whose_dimensions_were_never_recorded_says_so_rather_than_reporting_a_size(services, propose, add_image):
    # "We do not know how big it is" and "we know it is too small" lead to
    # opposite decisions. A card that reported no size because nothing measured
    # the image must not read like a card whose work is small.
    work = propose()
    add_image(work, estimated_width=None, estimated_height=None)

    only = services.review.list_images(work.id).instances[0]

    assert only.fit is None
    assert only.fit_note is not None
    assert "not the same as knowing it is small" in only.fit_note


# -- the picture itself --------------------------------------------------------


def test_a_cached_preview_travels_with_the_instance_inside_the_size_cap(services, propose, add_image, preview):
    work = propose()
    add_image(work, preview_path=preview(width=2400, height=1800), estimated_width=2400, estimated_height=1800)

    only = services.review.list_images(work.id).instances[0]

    assert only.preview is not None
    assert only.preview_note is None
    assert max(only.preview.width, only.preview.height) == INLINE_MAX_EDGE_PX
    assert only.preview.media_type == "image/jpeg"


def test_an_instance_with_no_cached_copy_is_still_listed_and_says_why(services, propose, add_image):
    work = propose()
    add_image(work, preview_path=None)

    only = services.review.list_images(work.id).instances[0]

    assert only.preview is None
    assert "No local copy" in only.preview_note
    # The instance is real and still carries the address a curator can look at
    # themselves; losing the work over a missing thumbnail is the tail wagging
    # the dog.
    assert only.image.url


def test_a_preview_that_will_not_decode_costs_its_picture_and_nothing_else(services, propose, add_image, preview):
    # The store re-encodes everything it keeps, so a kept file that will not
    # decode is a disk's doing; it is damaged here after the store wrote it.
    work = propose()
    relative = preview("corrupt.jpg")
    for tier in (400, 2048):
        services.pictures.find(relative, max_edge=tier).write_bytes(b"this is not an image")
    add_image(work, preview_path=relative, estimated_width=3000, estimated_height=2000)

    only = services.review.list_images(work.id).instances[0]

    assert only.preview is None
    assert "could not be read" in only.preview_note
    # Everything a curator judges resolution by survives the unreadable file.
    assert str(only.fit) == "meets_minimum"


def test_a_preview_that_is_not_a_jpeg_is_re_encoded_as_one(services, propose, add_image):
    # Museums serve PNG and the occasional TIFF alongside JPEG. Everything is
    # re-encoded as the store keeps it, so a caller's cost per image tracks the
    # picture rather than the institution's choice of format — and so a client
    # never has to handle a media type this surface did not promise.
    work = propose()
    png = a_picture(500, 400, color=(10, 20, 30, 128), fmt="PNG", mode="RGBA")
    relative = services.pictures.relative(services.pictures.put("artic", "https://museum.example/alpha", png))
    add_image(work, preview_path=relative)

    only = services.review.list_images(work.id).instances[0]

    assert only.preview is not None
    assert only.preview.media_type == "image/jpeg"


def test_inline_preview_reports_absence_for_a_file_that_is_not_there(tmp_path):
    assert inline_preview(tmp_path / "nothing.jpg") is None


def test_a_row_naming_a_path_the_store_did_not_hand_out_is_told_apart_from_a_missing_one(services, propose, add_image, settings):
    """After the import, such a row names an old preview that was missing or would not decode.

    Neither is shown, because nothing outside the store is; the two are still
    different answers, and a file that is there is not reported as absent.
    """
    work = propose()
    kept_out = settings.art_root / "previews/refused.jpg"
    kept_out.parent.mkdir(parents=True, exist_ok=True)
    kept_out.write_bytes(a_picture())
    there = add_image(work, url="https://museum.example/there", preview_path="previews/refused.jpg")
    gone = add_image(work, url="https://museum.example/gone", preview_path="previews/gone.jpg")

    notes = {view.image.id: view for view in services.review.list_images(work.id).instances}

    assert notes[there.id].preview is None
    assert "could not be read" in notes[there.id].preview_note
    assert notes[gone.id].preview is None
    assert "No local copy of this image is on disk" in notes[gone.id].preview_note


def test_a_decided_work_with_no_kept_picture_names_both_reasons_and_its_verdict(services, discovery, propose, add_image):
    """Carried from the retired sweep's tests: a decided work's card outlives its picture.

    A row with no path on a decided work is a picture that never arrived, or one
    the old sweep deleted before 2026-10-06, and the row cannot say which. The
    note names both and the verdict, because the never-kept sentence alone sends
    whoever asks to phase 2's fetching, and claims a history nobody recorded.
    """
    work = propose("The Persistence of Memory")
    add_image(work, preview_path=None)
    discovery.set_verdict(work.id, Verdict.ACCEPTED)

    note = services.review.list_images(work.id).instances[0].preview_note

    assert "accepted" in note
    assert "deleted when the work was decided" in note
    assert "until 2026-10-06" in note, "nothing deletes a kept picture now; the note must not say it still happens"
    assert "no picture arrived" in note
    # And the refusal a card's picture request gets says the same.
    image = services.review.list_images(work.id).instances[0].image
    with pytest.raises(ServiceError) as refused:
        services.review.preview_image(image.id)
    assert str(refused.value) == note


def test_a_live_work_with_no_kept_picture_says_only_that_none_was_kept(services, propose, add_image):
    """The other branch, which the decided one must not have swallowed (absence asserted, not only presence)."""
    work = propose("The Persistence of Memory")
    add_image(work, preview_path=None)

    note = services.review.list_images(work.id).instances[0].preview_note

    assert "No local copy of this image was kept" in note
    assert "deleted" not in note


def test_a_kept_picture_whose_files_are_gone_reads_as_absent_not_corrupt(services, propose, add_image, preview):
    """Carried from the retired sweep's tests: a row naming files that are not there is absence.

    The corruption message for a file that is simply gone would send whoever
    asks looking for a bad download.
    """
    work = propose("The Persistence of Memory")
    relative = preview("memory.jpg")
    for tier in (480, 2048):
        services.pictures.find(relative, max_edge=tier).unlink()
    add_image(work, preview_path=relative)

    note = services.review.list_images(work.id).instances[0].preview_note

    assert "No local copy of this image is on disk" in note
    assert "could not be read" not in note


def test_the_card_is_answered_from_the_smaller_tier_and_the_enlarged_view_from_the_larger(services, propose, add_image, preview):
    """The bytes a browser gets are the kept files', unrendered: one decode at write, none per request."""
    work = propose()
    relative = preview("wide.jpg", width=3000, height=2000)
    image = add_image(work, preview_path=relative)

    card = services.review.preview_image(image.id)
    enlarged = services.review.preview_image(image.id, enlarged=True)

    assert card.data == services.pictures.find(relative, max_edge=480).read_bytes()
    assert enlarged.data == services.pictures.find(relative, max_edge=2048).read_bytes()
    assert max(Image.open(BytesIO(card.data)).size) == 480
    assert max(Image.open(BytesIO(enlarged.data)).size) == 2048


# -- what stands for the work --------------------------------------------------


def test_a_work_with_a_selection_shows_that_instance_and_says_it_is_on_offer(services, propose, add_image, preview):
    work = propose()
    add_image(
        work,
        url="https://museum.example/best",
        preview_path=preview("best.jpg"),
        confidence=0.95,
        estimated_width=4000,
        estimated_height=3000,
    )
    add_image(
        work,
        url="https://museum.example/other",
        preview_path=preview("other.jpg"),
        confidence=0.4,
        estimated_width=4000,
        estimated_height=3000,
    )

    view = services.review.get_work(work.id)

    assert view.shown.image.url == "https://museum.example/best"
    assert view.shown_is_on_offer is True


def test_a_work_nothing_could_be_selected_for_is_still_pictured(services, propose, add_image, preview):
    # Every instance is below the floor, so none may be chosen automatically —
    # and the work must still arrive with a picture. `api-contract.md` requires a
    # below-floor instance to be shown, labelled and selectable, never hidden;
    # a row that carried no image because nothing was auto-selected would defeat
    # that one level above where the rule is written, and the curator would see a
    # title with no way to know a picture exists at all.
    work = propose()
    for index in range(3):
        add_image(
            work,
            url=f"https://museum.example/{index}",
            preview_path=preview(f"{index}.jpg"),
            confidence=0.5 + index / 10,
            estimated_width=600,
            estimated_height=450,
        )

    view = services.review.get_work(work.id)

    assert view.instances_held == 3
    assert view.shown is not None, "a work with instances is never shown picture-less"
    assert view.shown_is_on_offer is False
    # The best of the set by the one ranking there is, not whichever sorted
    # first: a second ordering here is how the card and the automatic choice come
    # to disagree about which scan is best.
    assert view.shown.image.url == "https://museum.example/2"


def test_a_work_whose_every_instance_was_rejected_shows_nothing(services, discovery, propose, add_image, preview):
    # The one case where a picture-less row is correct. A rejected scan is
    # excluded from re-selection, so there is genuinely nothing left to offer —
    # and `instances_held` against `instances_surviving` is what tells this apart
    # from a work nothing was ever found for.
    work = propose()
    only = add_image(work, preview_path=preview())
    discovery.reject_image(only.id)

    view = services.review.get_work(work.id)

    assert view.shown is None
    assert (view.instances_held, view.instances_surviving) == (1, 0)


def test_a_rejected_instance_stays_on_the_card_labelled(services, discovery, propose, add_image):
    work = propose()
    first = add_image(work, url="https://museum.example/first", confidence=0.9)
    add_image(work, url="https://museum.example/second", confidence=0.5)
    discovery.reject_image(first.id)

    listing = services.review.list_images(work.id)
    by_url = {view.image.url: view for view in listing.instances}

    # Kept rather than dropped: it is the evidence of a judgement already made,
    # and a re-search returning fewer instances than before with no explanation
    # is how a curator concludes the surface lost something.
    assert by_url["https://museum.example/first"].rejected is True
    assert by_url["https://museum.example/second"].rejected is False
    assert services.review.get_work(work.id).instances_surviving == 1


class TestWhenAWaitingWorkWasMadeAndOfWhat:
    """From what is here already, the pictured scan's own record first."""

    @pytest.fixture
    def registry(self):
        media = ("oil paint", "canvas")
        lake = RegistryWork(qid="Q7", title="A Lake", sitelinks=3, year=1938, media=media, image=A_LAKE)
        return FakeRegistry(works={"Q7": lake})

    @pytest.fixture
    def moving(self):
        return SimpleNamespace(now=1_750_000_000.0)

    @pytest.fixture
    def kept_clock(self, moving):
        return lambda: moving.now

    def test_the_scan_s_own_record_says(self, services, propose, add_image):
        work = propose("A Lake")
        add_image(work, confidence=0.99, facts=RecordFacts(date="c. 1938", medium="Oil on panel"))

        card = services.review.get_work(work.id)

        assert (card.date_created, card.medium) == ("c. 1938", "Oil on panel")

    def test_then_what_the_registry_last_said_and_nothing_is_asked(self, services, discovery_store, run, add_image, registry):
        work = a_proposal(discovery_store, run, "A Lake", "Salvador Dalí", qid="Q7", verdict=Verdict.PENDING)
        unasked = services.review.get_work(work.id)
        assert (unasked.date_created, unasked.medium) == (None, None)

        services.registry_works.known("Q7")
        registry.failing = True
        # A record that says only the medium keeps its word on that.
        add_image(work, facts=RecordFacts(medium="Oil on panel"))

        card = services.review.get_work(work.id)
        assert (card.date_created, card.medium) == ("1938", "Oil on panel")

    def test_then_the_same_work_held(self, services, resolved_work):
        dali = services.catalogue.add_artist(name="Salvador Dalí")
        services.catalogue.add_artwork(title="A Lake", artist_id=dali.id, date_created="1934", medium="Oil on canvas")

        card = services.review.get_work(resolved_work("A Lake", proposed_artist="Salvador Dalí").id)

        assert (card.date_created, card.medium) == ("1934", "Oil on canvas")

    def test_the_registry_s_words_are_a_label_s(self, services, discovery_store, run):
        services.registry_works.known("Q7")

        work = a_proposal(discovery_store, run, "A Lake", "Dalí", qid="Q7", verdict=Verdict.PENDING)

        assert services.review.get_work(work.id).medium == "Oil paint, canvas"

    def test_what_nobody_says_is_left_out(self, services, resolved_work):
        card = services.review.get_work(resolved_work("A Lake").id)

        assert (card.date_created, card.medium) == (None, None)

    def test_the_picture_the_registry_names_is_there_for_a_work_with_no_scan(self, services, discovery_store, run, registry):
        """It is what somebody pressed *Keep* on, and all there is to show of it. Nothing is asked for it."""
        work = a_proposal(discovery_store, run, "A Lake", "Dalí", qid="Q7", verdict=Verdict.PENDING)
        assert services.review.get_work(work.id).registry_image is None
        services.registry_works.known("Q7")
        registry.failing = True

        card = services.review.get_work(work.id)

        assert (card.shown, card.registry_image) == (None, A_LAKE)
        assert candidate_card_out(card).registry_image == A_LAKE

    @pytest.mark.parametrize("doubted", [True, None, False])
    def test_and_whether_it_may_not_be_a_picture_of_the_work(self, services, discovery_store, run, registry, doubted):
        """Every other page that shows it says so beside it, and says nothing where it was not looked into."""
        work = a_proposal(discovery_store, run, "A Lake", "Dalí", qid="Q7", verdict=Verdict.PENDING)
        registry.works["Q7"] = replace(registry.works["Q7"], image_doubted=doubted)
        assert candidate_card_out(services.review.get_work(work.id)).registry_image_doubted is False, "no picture, no doubt"

        services.registry_works.known("Q7")

        assert candidate_card_out(services.review.get_work(work.id)).registry_image_doubted is doubted

    def test_a_picture_nobody_could_look_into_is_on_the_card_as_long_as_any(
        self, services, discovery_store, run, registry, moving
    ):
        """A page that shows the work asks again two minutes later. The card asks nobody, so it goes by the last answer."""
        work = a_proposal(discovery_store, run, "A Lake", "Dalí", qid="Q7", verdict=Verdict.PENDING)
        registry.works["Q7"] = replace(registry.works["Q7"], image_doubted=None)
        services.registry_works.known("Q7")

        moving.now += timedelta(days=6).total_seconds()

        card = candidate_card_out(services.review.get_work(work.id))
        assert (card.registry_image, card.registry_image_doubted) == (A_LAKE, None)
        assert (card.date_created, card.medium) == ("1938", "Oil paint, canvas")


def test_a_card_for_a_work_already_acquired_names_the_artwork_it_became(services, discovery, resolved_work):
    """The card, not only the lookup: a later proposal of an accepted work says
    which artwork it already is, and a fresh proposal on the same page says nothing."""
    first = resolved_work("Nighthawks")
    discovery.set_verdict(first.id, Verdict.ACCEPTED)
    artwork_id = discovery.get_candidate_work(first.id).artwork_id

    again = resolved_work("Nighthawks")
    fresh = resolved_work("Automat")

    assert services.review.get_work(again.id).held_artwork_id == artwork_id
    assert services.review.get_work(fresh.id).held_artwork_id is None


# -- paging, and the bound on the pictures --------------------------------------


def test_a_page_names_its_place_and_what_it_left_behind(services, run, propose, add_image):
    for index in range(5):
        add_image(propose(f"Work {index}"))

    page = services.review.list_works(run.id, limit=2, offset=2)

    assert [view.work.proposed_title for view in page.entries] == ["Work 2", "Work 3"]
    assert (page.total, page.limit, page.offset, page.truncated) == (5, 2, 2, True)


def test_the_last_page_is_not_reported_as_truncated(services, run, propose, add_image):
    for index in range(3):
        add_image(propose(f"Work {index}"))

    page = services.review.list_works(run.id, limit=2, offset=2)

    assert len(page.entries) == 1
    assert page.truncated is False


def test_a_limit_past_the_picture_budget_is_refused_with_the_bound(services, run):
    # The cap exists because every row carries an image, and images dominate the
    # result. Refusing names the number rather than silently clamping, so a
    # caller asking for 200 works learns the surface will not do it.
    with pytest.raises(ServiceError, match=f"between 1 and {MAX_REVIEW_LIMIT}"):
        services.review.list_works(run.id, limit=MAX_REVIEW_LIMIT + 1)


def test_a_negative_offset_is_refused(services, run):
    with pytest.raises(ServiceError, match="offset cannot be negative"):
        services.review.list_works(run.id, offset=-1)


def test_works_with_an_image_lead_the_page(services, run, propose, add_image, discovery):
    # A curator can act on a resolved work and can do nothing about an
    # unresolved one but re-search it, so the judgeable ones come first. The
    # order is a total one, which is what makes a page boundary reproducible.
    found = propose("Alpha")
    add_image(found)
    discovery.record_resolution(found.id)
    missing = propose("Beta")
    discovery.record_resolution(missing.id)

    titles = [view.work.proposed_title for view in services.review.list_works(run.id).entries]

    assert titles == ["Alpha", "Beta"]
    assert titles == [view.work.proposed_title for view in services.review.list_works(run.id).entries]


def test_within_each_group_a_work_no_source_confirms_sorts_after_the_ones_a_source_does(
    services, run, propose, add_image, discovery
):
    """The card that may be an invented title is never the first one judged.

    Titled against the order wanted, so the title order alone would fail it; the
    unresolved work is confirmed, so an order by confirmation alone would fail it too.
    Each scan's record names no artist: one that did would confirm its work itself.
    """
    for title, said in (("Alpha", False), ("Beta", None), ("Gamma", True)):
        found = propose(title, proposed_artist="Agnes Martin", source_confirmed=said)
        add_image(found, confidence=UNATTRIBUTED_RECORD)
        discovery.record_resolution(found.id)
    missing = propose("Aardvark", source_confirmed=True)
    discovery.record_resolution(missing.id)

    page = services.review.list_works(run.id).entries

    assert [(view.work.proposed_title, str(view.work.confirmation)) for view in page] == [
        ("Gamma", "confirmed"),
        ("Beta", "unknown"),
        ("Alpha", "unconfirmed"),
        ("Aardvark", "confirmed"),
    ]


def test_an_unknown_run_is_refused_rather_than_answered_with_an_empty_page(services):
    with pytest.raises(ServiceError, match="does-not-exist"):
        services.review.list_works("does-not-exist")


def test_a_resolve_run_lists_the_works_it_covers(services, discovery, propose, add_image, run):
    # A re-search holds its works by coverage rather than by provenance, so a
    # listing that read `discovery_run_id` would report a resolve run as empty —
    # and the curator watching one would see nothing to review.
    work = propose()
    add_image(work)
    discovery.record_resolution(work.id)
    discovery.reject_image(services.review.list_images(work.id).instances[0].image.id)
    resolve = discovery.start_resolve_run(candidate_work_ids=[work.id], initiated_by="mcp_client")

    page = services.review.list_works(resolve.id)

    assert page.run.kind is RunKind.RESOLVE
    assert [view.work.id for view in page.entries] == [work.id]


# -- Wanted, pictured as its card is -------------------------------------------


def _wanted_view(services, work_id):
    return next(view for view in services.review.list_wanted() if view.wanted.work.id == work_id)


def test_a_wanted_work_is_pictured_by_its_selection_even_where_a_better_scan_stands(services, discovery, propose, add_image):
    # The curator chose the weaker scan, then wanted the work without turning it
    # down. The card pictures the selection, not the best survivor, so Wanted must.
    work = propose()
    add_image(work, url="https://museum.example/best", confidence=0.95, estimated_width=6000, estimated_height=4500)
    chosen = add_image(work, url="https://museum.example/chosen", confidence=0.6, estimated_width=5000, estimated_height=4000)
    discovery.select_image(chosen.id)
    discovery.want(work.id)

    view = _wanted_view(services, work.id)

    assert view.shown.image.id == chosen.id
    assert view.shown.image.id == services.review.get_work(work.id).shown.image.id


def test_a_wanted_work_whose_only_scan_is_below_the_minimum_is_pictured_by_it(services, discovery, propose, add_image):
    work = propose()
    small = add_image(work, estimated_width=600, estimated_height=450)
    discovery.want(work.id)

    view = _wanted_view(services, work.id)

    assert view.shown.image.id == small.id == services.review.get_work(work.id).shown.image.id
    assert str(view.shown.fit) == "below_minimum"
    assert view.wanted.scans_turned_down == 0


def test_a_wanted_work_whose_every_scan_was_turned_down_is_not_pictured(services, discovery, propose, add_image):
    # A turned-down scan may be another painting, so it never stands for the work.
    work = propose()
    scan = add_image(work)
    discovery.want(work.id, turning_down=scan.id)

    view = _wanted_view(services, work.id)

    assert view.shown is None
    assert view.wanted.scans_turned_down == 1


def test_a_wanted_work_nothing_was_found_for_is_not_pictured(services, discovery, propose):
    work = propose()
    discovery.record_resolution(work.id)
    discovery.want(work.id)

    view = _wanted_view(services, work.id)

    assert view.shown is None
    assert view.wanted.scans_turned_down == 0


def test_a_kept_file_that_cannot_be_read_is_a_warning_under_its_own_event(services, propose, add_image, preview, caplog):
    """Every file a card reads is one the store wrote, so one that will not read is this machine's disk.

    `observability-strategy.md` names it `picture.unreadable` at WARNING; at INFO
    under another name, a store that stopped working reads like a quiet one.
    """
    import logging

    work = propose()
    relative = preview("locked.jpg")
    image = add_image(work, preview_path=relative)
    locked = services.pictures.find(relative, max_edge=480)
    locked.chmod(0)
    try:
        with caplog.at_level(logging.INFO), pytest.raises(ServiceError):
            services.review.preview_image(image.id)
    finally:
        locked.chmod(0o644)

    (line,) = [record for record in caplog.records if getattr(record, "event", None) == "picture.unreadable"]
    assert line.levelno == logging.WARNING


def test_the_store_reading_says_when_the_disk_refused_part_of_the_walk():
    """An unreadable store must never read as an empty one: the sentence names the refusal, not "no pictures yet"."""
    from arrt.services.health import PicturesReading

    refused = PicturesReading(pictures_bytes=0, pictures_files=0, age_seconds=5.0, unreadable=2).describe()
    empty = PicturesReading(pictures_bytes=0, pictures_files=0, age_seconds=5.0).describe()

    assert "could not be read" in refused
    assert "2 entries" in refused
    assert "no pictures yet" not in refused
    assert "no pictures yet" in empty
    assert "could not be read" not in empty
