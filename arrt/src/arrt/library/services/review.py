"""What a curator sees when judging a proposed work — composed once, for both surfaces.

The counterpart to `survey.py`, on the other side of acceptance. That one composes
works already in the catalogue; this one composes works that are still proposals,
together with the image instances found for them. Both exist for the same reason:
a review surface does not want a row, it wants everything needed to judge one, and
composing it in the service layer is what stops an agent and a click disagreeing
about the same painting.

**A thumbnail cannot convey resolution, and that is why this module exists at
all.** A 900 px scan and a 6000 px scan look identical in a review grid, so a gate
that showed only pictures would not protect against hanging a postage stamp. Every
instance therefore travels with its size in pixels and its verdict against the
quality profile, beside the picture — the facts a curator can actually judge.

**Nothing is decided here that is decided elsewhere.** The fit verdict is
the quality profile's, the ordering of a work's instances is the store's — the same
order `selection.best` walks, so the instance leading a listing is the instance on
offer — and whether a preview can be shown is `previews`'. This gathers them, and
its only judgement of its own is `survey.py`'s: a missing answer is reported as a
stated reason rather than as an absent field, because a card showing no size
because nothing recorded the dimensions must not look like a card whose work is
small.

**A verdict comes through here too** (`ReviewService.set_verdict`), because only this
module knows which scan a card pictures, and a work is never accepted on another.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from arrt.library.registry import CommonsFile, RegistryWork
from arrt.library.services import selection
from arrt.library.services.catalogue import CatalogueService
from arrt.library.services.discovery import DiscoveryService, VerdictOutcome, WantedWork
from arrt.library.services.pictures import PictureStore
from arrt.library.services.previews import (
    BROWSER_MAX_EDGE_PX,
    ENLARGED_MAX_EDGE_PX,
    INLINE_MAX_EDGE_PX,
    InlinePreview,
    RenderedPreview,
    inline_preview,
    kept_preview,
)
from arrt.library.services.quality import Fit, QualityProfile
from arrt.library.services.registry_works import RegistryWorkService
from arrt.persistence.discovery_records import CandidateImage, CandidateWork, DiscoveryRun, NotKept, Verdict
from arrt.services.errors import ServiceError

#: The most one review listing will return, and **the bound is the pictures, not
#: the rows.** Every entry carries an image content block, which costs a client
#: about `width * height / 750` tokens — roughly 160 at the 400 px cap — so forty
#: entries is about 6,400 tokens of image before a word of text.
#:
#: 40 because `api-contract.md` § Token budget names that batch size as the design
#: target and sizes the 400 px cap from it. This is where it is imposed, and the
#: budget test is what stops the two drifting apart.
#:
#: Deliberately lower than the catalogue's 100. That ceiling bounds rows of short
#: text; this one bounds pictures, which cost two orders of magnitude more each.
#: One number serving both would be moved by whichever surface complained first.
MAX_REVIEW_LIMIT: Final[int] = 40

#: How many works a review listing returns when the caller does not say.
#:
#: **Lower than the ceiling, and the gap is the point.** The client has two
#: thresholds, not one: it refuses a result above 25,000 tokens and warns above
#: 10,000. Measured 2026-08-03, a full 40-work page costs about 10,200 tokens —
#: 6,400 of picture and 3,800 of text — which is far inside the limit that would
#: actually *lose* the images and barely past the one that merely complains. A
#: caller who asks for 40 has asked for it and gets it; a caller who asks for
#: nothing should not need to know a warning threshold exists, so the default
#: sits under it at about 7,700.
#:
#: The 2% overshoot at the ceiling could be closed by dropping a field from the
#: row, and deliberately is not: the candidates are `resolution_status` and
#: `instances_held`, and both carry a distinction a curator acts on — "nothing
#: was found" against "we could not look". Trading information a person needs for
#: a threshold a client merely warns at is the wrong way round.
#:
#: Both figures are measured rather than reasoned, and the budget tests assert
#: each against its own line, so a later change that pushes either across fails
#: rather than quietly costing a curator their images.
DEFAULT_REVIEW_LIMIT: Final[int] = 30

#: The most instances one work's image listing will carry, each with a picture.
#:
#: **Nothing else bounds this list.** A work's instances accumulate: phase 2
#: records what a museum offered, and every re-search adds whatever it finds that
#: the work does not already hold. Rejecting a scan does not remove it either —
#: it stays as the evidence of a judgement — so a work re-searched repeatedly
#: grows a longer card each time, and the growth is driven by a curator asking
#: for something better rather than by anything that stops.
#:
#: 12 because these rows are the wide shape, not the listing's. **Measured
#: 2026-08-03, not reasoned**: a full card costs about 3,600 tokens — 1,920 of
#: picture (160 each, as the published relation gives) and 1,700 of text, which
#: is about 142 per row rather than the 120 this comment first guessed. That
#: leaves a caller room to read several works in one conversation, and a work
#: with more than a dozen distinct scans on offer is not a review problem the
#: curator can solve by reading further down.
#:
#: The measurement is asserted by the truncation test rather than left here as
#: prose, for the reason the page cap exists to teach: the first version of that
#: cap was sized from its pictures alone and the rows came to nearly as much
#: again. A cap whose arithmetic nothing checks is the same mistake with a
#: smaller N.
#:
#: **There is deliberately no paging here**, and the notice does not offer any.
#: `_fill` gives the still-choosable instances first claim on the slots, so the
#: cut falls on scans already refused until those choosable ones alone outrun the
#: cap. The two states omit different things and the notice names which: refused
#: scans in the first, and in the second the *lower-ranked* choosable scans
#: together with every refused one. Only the first of those is ordered — a refused
#: scan is usually the highest-confidence one there is, since that is why it was
#: offered and turned down — so "what fell off ranks lowest" is true of a page and
#: is not true here. What holds instead is that nothing omitted is both choosable
#: and better than what is shown, which is what makes an offset not worth having,
#: unlike the listing case where what falls off a page is arbitrary and paging is
#: the remedy. Promising an offset that does not exist is the failure the withheld
#: action was withheld to avoid.
MAX_INSTANCES_LISTED: Final[int] = 12


def _fill(held: Sequence[CandidateImage]) -> Sequence[CandidateImage]:
    """Choose which of a work's instances a capped card carries.

    Selectable instances claim the slots first and rejected ones take what is
    left, so a card can never be all refused scans while the choosable ones fall
    off the end. Within that, the store's order is preserved rather than rebuilt —
    the chosen set is read back out of `held` — because a second ordering here is
    exactly how a curator's card and the automatic choice come to disagree about
    which scan is on offer.

    **Preserved, not established.** Where the work has a selection, that instance
    leads both this card and `selection.best`, since `is_selected` heads the
    store's order and a selected instance is never rejected. Where it has none —
    every instance below the quality minimum, or every one turned down, the two cases
    `CandidateView` documents — the card leads with whatever the store ranks
    first, which may be a refused scan. That is unchanged by this function and was
    equally true of the slice it replaced; `shown_is_on_offer` is what tells a
    caller which situation they are in, and it is why that field exists rather
    than being inferred from position.

    A rejected scan is not filler: it is the evidence of a judgement already made,
    and dropping it silently would leave a curator wondering why a re-search
    returned fewer instances than before. It simply yields to an instance that can
    still be chosen, which is the only claim on a slot that outranks it.
    """
    if len(held) <= MAX_INSTANCES_LISTED:
        return held
    surviving = [image for image in held if image.rejected_at is None]
    keep = {image.id for image in surviving[:MAX_INSTANCES_LISTED]}
    for image in held:
        if len(keep) >= MAX_INSTANCES_LISTED:
            break
        keep.add(image.id)
    return [image for image in held if image.id in keep]


@dataclass(frozen=True, slots=True)
class InstanceView:
    """One image instance as a curator judging it needs to see it.

    `fit` is None exactly when the instance's dimensions were never recorded, in
    which case `fit_note` says so. That is different from an instance known to be
    small, and the two must not read alike: one is a fact about the picture, the
    other is a fact about our record of it.

    `preview` is None whenever no picture travels with this instance — no
    picture was ever kept (or, before 2026-10-06, a decided work's was deleted),
    the file its record names is gone, or the file will not decode.
    `preview_note` says which, and they are kept apart because they send whoever
    asks to different places: phase 2's fetching, the disk, and a corrupt file. An instance without
    a picture is still listed, still carries its source-side URL, and is still
    selectable; losing a work over a missing thumbnail would be the tail wagging
    the dog.
    """

    image: CandidateImage
    fit: Fit | None
    fit_note: str | None
    preview: InlinePreview | None
    preview_note: str | None

    @property
    def preview_available(self) -> bool:
        """Whether a picture exists for this instance, however it travels.

        **Not `preview is not None`, because that is only true of a caller who
        asked for the bytes.** A surface that fetches pictures by URL asks with
        `pictures=False` and gets none inlined, and reading availability off the
        inline field would report every instance on a review grid as pictureless.

        Read instead off the invariant this module holds in both modes: a note is
        present exactly when there is no picture to show. So a picture is
        available when we are holding it, or when we have no complaint about it.
        """
        return self.preview is not None or self.preview_note is None

    @property
    def rejected(self) -> bool:
        """Whether the curator has turned this scan down.

        A rejected instance stays on the card, labelled. It is excluded from
        re-selection for this work and from nothing else — which is what keeps
        "this scan is not good enough" from becoming "this painting is not
        wanted".
        """
        return self.image.rejected_at is not None


@dataclass(frozen=True, slots=True)
class CandidateView:
    """One proposed work, with the one instance whose picture travels beside it.

    **`shown` is not the same question as "what would a verdict accept this
    on".** The selected instance answers that, and a work can legitimately have
    none — every instance below the quality minimum, or every instance turned
    down. Such a work still has to arrive with a picture: `api-contract.md`
    requires a small instance to be "shown, labelled, and selectable — never hidden",
    and a listing row that carried no image because nothing was auto-selected
    would hide it one level above where that rule is written. The curator would
    see a title with no picture and no way to know a picture exists.

    So `shown` falls back to the best surviving instance, and
    `shown_is_on_offer` says which case this is. It is None only when there is
    genuinely nothing to show — no instances at all, or every one of them
    rejected. `instances_held` and `instances_surviving` tell those two apart
    without a second read.
    """

    work: CandidateWork
    shown: InstanceView | None
    instances_held: int
    instances_surviving: int
    #: The catalogue artwork this work already is, when it is one
    #: (`DiscoveryService.held_artwork_id`). A card showing
    #: one says *Already in your collection* and leads with opening it; acquiring it
    #: again is still possible, quietly, since title and artist can collide.
    held_artwork_id: str | None = None
    #: When it was made and what it is made of, as a label says them, from
    #: whichever knows (`ReviewService._made`); None where nothing here does.
    date_created: str | None = None
    medium: str | None = None
    #: The picture the registry names for the work, which is the one a person who
    #: chose it was looking at, while its answer is kept. **Never a copy of the work
    #: anybody can accept**: it is what to show of a work no scan was found of.
    registry_image: CommonsFile | None = None
    #: Whether that picture may not be of the work itself, as every other page that shows
    #: it says beside it; None where that was to be looked into and could not be.
    registry_image_doubted: bool | None = False
    #: Whether a scan other than the pictured one is on offer, so that accepting is
    #: refused until somebody says which of them they mean (`ReviewService.set_verdict`).
    another_on_offer: bool = False

    @property
    def shown_is_on_offer(self) -> bool:
        """Whether the pictured instance is also the one a verdict would accept on."""
        return self.shown is not None and self.shown.image.is_selected


@dataclass(frozen=True, slots=True)
class CandidatePage:
    """One page of a run's proposed works, with enough context to describe itself."""

    run: DiscoveryRun
    entries: Sequence[CandidateView]
    total: int
    limit: int
    offset: int

    @property
    def truncated(self) -> bool:
        """True when the run holds works this page does not carry."""
        return self.offset + len(self.entries) < self.total


@dataclass(frozen=True, slots=True)
class WantedView:
    """A wanted work, with the picture its review card shows (`CandidateView.shown`).

    So Wanted and the card can never picture a work differently. It is None when
    nothing was found, or when every scan was turned down: a turned-down scan may
    be another painting, so it never stands for the work.
    """

    wanted: WantedWork
    shown: InstanceView | None


@dataclass(frozen=True, slots=True)
class InstanceListing:
    """A work's instances in the store's ranking, capped at what one card carries.

    Not "best first": the ranking is `is_selected`, then confidence, and a
    rejected scan keeps its place in it — usually near the top, since being the
    best on offer is why it was offered and turned down. Which rows are still
    choosable is a per-row fact, and `_fill` is what stops the cap from spending
    every slot on refused ones.

    Carries the work as well as the instances, because a caller that had to ask
    twice — once for the pictures and once for the title they belong to — is the
    composite read this layer exists to prevent.

    It does **not** carry the run. That was here, cost a `get_run` on every call,
    and reached the payload as a `run_id` nothing needed: a caller arrives at this
    action holding a work id they got from a run-scoped listing, so they already
    know the run. Removed rather than pinned by a test — a field whose only
    defence would be a test written to defend it is a field to delete.

    `held` is what the work actually has, against `len(instances)` for what this
    card shows. The two are reported separately so a truncated card cannot be read
    as a complete one — the failure a count omitted alongside a list always
    produces.

    `surviving_held` is the same distinction one level in: how many of the work's
    instances are still choosable, against how many of *those* fit. A card that
    dropped only refused scans and one that also dropped choosable ones are
    different things to tell a curator, and nothing else in the payload separates
    them — `held` counts both kinds together.
    """

    work: CandidateWork
    instances: Sequence[InstanceView]
    held: int
    surviving_held: int

    @property
    def truncated(self) -> bool:
        """True when the work holds instances this card does not show."""
        return len(self.instances) < self.held

    @property
    def shows_every_choosable_instance(self) -> bool:
        """Whether every instance still open to the curator is on this card.

        False only when the choosable instances alone outrun the cap, which is
        the one case where a truncated card withholds something actionable.
        """
        return sum(1 for instance in self.instances if not instance.rejected) == self.surviving_held


def _another_on_offer(shown: CandidateImage | None, images: Sequence[CandidateImage]) -> bool:
    """Whether some scan is on offer, and it is not the one pictured."""
    return shown is not None and not shown.is_selected and any(image.is_selected for image in images)


def _year(year: int | None) -> str | None:
    return None if year is None else str(year) if year > 0 else f"{-year} BCE"


class ReviewService:
    """Read proposed works the way a surface that shows them to a human needs them, and take their verdict on one."""

    def __init__(
        self,
        discovery: DiscoveryService,
        *,
        catalogue: CatalogueService,
        registry_works: RegistryWorkService,
        profile: QualityProfile,
        pictures: PictureStore,
    ) -> None:
        self._discovery = discovery
        #: Who else may know when a proposed work was made: the library, where it
        #: holds the same work, and what the registry last said of its item.
        self._catalogue = catalogue
        self._registry_works = registry_works
        #: The quality profile every instance is judged against. Required rather
        #: than optional: a review surface whose whole justification is showing
        #: whether a scan is big enough cannot be assembled without it, and a
        #: caller with none should fail at wiring rather than serve cards with
        #: every verdict missing.
        self._profile = profile
        #: Where every picture shown here is kept. A row's `preview_path` names
        #: the store's larger tier, and the store answers each ask from the
        #: smallest tier that covers it.
        self._pictures = pictures
        #: Every catalogue path is relative to it, a path the store did not hand
        #: out included.
        self._art_root = pictures.art_root

    def list_works(self, run_id: str, *, limit: int | None = None, offset: int = 0, pictures: bool = True) -> CandidatePage:
        """A page of the works a run is responsible for, each with a picture.

        Not "the image on offer": a work whose scans are all below the minimum or
        all turned down has no selection, and still arrives pictured — see
        `CandidateView`, which spells out why. `shown_is_on_offer` separates the
        two cases.

        Scoped to a run because that is the id a caller can actually obtain:
        `art_discovery(action='list_runs')` returns run ids, and nothing on any
        built surface enumerates candidate works across runs. An action whose
        argument has no reachable source is an action nobody can call.

        Paging is real here, which is what lets the truncation notice name a
        remedy. A run's own status view caps its work list at a hundred and can
        only say the rest are omitted — this is the paged listing it points at.
        """
        resolved_limit = DEFAULT_REVIEW_LIMIT if limit is None else limit
        if not 1 <= resolved_limit <= MAX_REVIEW_LIMIT:
            raise ServiceError(f"limit must be between 1 and {MAX_REVIEW_LIMIT}, got {resolved_limit}.")
        if offset < 0:
            raise ServiceError(f"offset cannot be negative, got {offset}.")

        # Read whole and sliced here rather than paged in the store, because the
        # relation differs by run kind — a discovery run's works are the ones it
        # proposed, a re-search's are the ones it covers — and that branch already
        # lives behind `run_results`. Bounded by phase 1's output, which one
        # model answer's reservation bounds.
        #
        # **The page order is resolved works, then unresolved, then pending**,
        # and within each group confirmed works, then unknown, then unconfirmed,
        # each in the store's title order. The groups fall out of `run_results`,
        # and they are the right way round for this surface: the works a curator
        # can actually judge lead, and the ones nothing was found for — which
        # they can do nothing about except re-search — sort behind them. Within
        # a group, a work no source confirms sorts after the ones a source does,
        # so the card that may be an invented title is never the first one
        # judged. A stable sort keeps the title order, so this is a total order
        # and a page boundary lands in the same place on every call.
        results = self._discovery.run_results(run_id)
        works = [
            work
            for group in (results.resolved, results.unresolved, results.pending)
            for work in sorted(group, key=lambda work: work.confirmation.rank)
        ]
        page = works[offset : offset + resolved_limit]
        return CandidatePage(
            run=results.run,
            entries=[self._view(work, pictures=pictures) for work in page],
            total=len(works),
            limit=resolved_limit,
            offset=offset,
        )

    def get_work(self, candidate_work_id: str, *, pictures: bool = True) -> CandidateView:
        """One proposed work with the instance standing for it.

        The alternates are `list_images`' answer, not this one's. Returning every
        instance here would make the two actions differ only in what a caller
        ignores, and would put a work's whole picture set inside a call a caller
        makes to read one title.

        Returns the view itself rather than a wrapper carrying the run beside it.
        The wrapper existed to supply a top-level `run_id`, which was the same
        value the work already carries as `discovery_run_id` — one fact under two
        names in one payload, and a `get_run` per call to produce the duplicate.
        """
        return self._view(self._discovery.get_candidate_work(candidate_work_id), pictures=pictures)

    def set_verdict(
        self, candidate_work_id: str, verdict: Verdict | str, *, reason: str | None = None, image_id: str | None = None
    ) -> VerdictOutcome:
        """The curator's verdict on a work as it is shown here (`DiscoveryService.set_verdict`).

        **A work is accepted on the scan that is pictured, or not at all.** Where the best
        copy is a small one, that is what every card pictures (`_shown`), though a search may
        have put a larger scan of something else on offer; an Accept that names no scan would
        take the one nobody was shown. It is refused, as it is where none is on offer, until a
        scan is chosen or named. Read and written in one act, so no search can put another
        scan on offer between the two.
        """
        with self._discovery.one_act():
            if verdict == Verdict.ACCEPTED and image_id is None:
                work = self._discovery.get_candidate_work(candidate_work_id)
                images = self._discovery.list_candidate_images(work.id)
                # A decided work is refused by the verdict itself, in its own words.
                if not work.verdict.is_terminal and _another_on_offer(self._shown(work, images), images):
                    raise ServiceError(
                        f"{work.proposed_title!r} was not accepted, because the scan on offer is not the one pictured. "
                        "The picture is the best copy found of it, which is small, and a search put another scan on "
                        "offer. Choose the scan you mean, then accept."
                    )
            return self._discovery.set_verdict(candidate_work_id, verdict, reason=reason, image_id=image_id)

    def list_wanted(self, *, pictures: bool = True) -> Sequence[WantedView]:
        """Every wanted work, in `DiscoveryService.list_wanted`'s order, each with its card's picture.

        A wanted work holds no scan the curator would accept, so the picture is
        usually one below the quality minimum: enough to recognise the work by,
        labelled with its size, as on the card.
        """
        views = []
        for entry in self._discovery.list_wanted():
            shown = self._shown(entry.work, self._discovery.list_candidate_images(entry.work.id))
            views.append(
                WantedView(wanted=entry, shown=None if shown is None else self._instance(shown, entry.work, pictures=pictures))
            )
        return views

    def list_images(self, candidate_work_id: str, *, pictures: bool = True) -> InstanceListing:
        """A work's instances in the order the review card offers them, capped.

        Not *every* instance: the card carries at most `MAX_INSTANCES_LISTED`, and
        `held` beside the rows is what says so.

        The order is the store's — selected first, then by confidence, then by id
        — which is the same order `selection.best` walks. Re-sorting here would be
        a second ordering of the same set, and the whole point of there being one
        is that a curator and the automatic choice cannot come to disagree about
        which instance leads.

        A rejected instance is included and labelled rather than dropped. It is
        the evidence of a judgement already made, and hiding it would leave a
        curator wondering why a re-search returned fewer instances than before.

        Capped at `MAX_INSTANCES_LISTED`, because nothing else bounds this list:
        a work accumulates instances across every re-search, rejected ones stay,
        and the growth is driven by a curator asking for something better.

        **The cut falls on the rejected scans before any selectable one**, which
        is what makes "no paging" honest rather than merely convenient. Slicing
        the store's order instead would drop the wrong end: rejections gather at
        the *top* of a confidence ranking, because the scan a curator turns down
        is the best one on offer and turning it down does not change how good the
        picture is, while each re-search appends its finds below. Past a cardful
        of rejections a sliced card would show only scans already refused, and the
        only instances still choosable would be the ones it omitted — with no
        second way to reach their ids, since this is the sole enumerator of a
        work's instances. `api-contract.md` states the requirement.
        """
        work = self._discovery.get_candidate_work(candidate_work_id)
        held = self._discovery.list_candidate_images(work.id)
        return InstanceListing(
            work=work,
            instances=[self._instance(image, work, pictures=pictures) for image in _fill(held)],
            held=len(held),
            surviving_held=sum(1 for image in held if image.rejected_at is None),
        )

    def preview_image(self, candidate_image_id: str, *, enlarged: bool = False) -> RenderedPreview:
        """The picture for one instance, as bytes a browser paints.

        **The one place this layer raises where its neighbours report absence.**
        Everywhere else a missing picture is a field on a card beside the work,
        its size and its URL, which is what keeps a museum's malformed JPEG from
        costing a curator the work. Here the picture *is* the whole response:
        there is no card to degrade, and a 200 carrying nothing would paint a
        blank box — the silent failure this product exists to refuse. The refusal
        carries the same sentence the listing would have shown, so whichever way
        a curator arrives at the absence they are told the same thing.

        A card knows before it asks: `list_works` and `list_images` both report
        whether a picture travels with each instance. Reaching this refusal means
        the row names no kept picture, or its file will not read.

        Answered from the picture store, never from a source: `enlarged` is the
        picture a card opens in place when clicked, the store's larger tier
        (`ENLARGED_MAX_EDGE_PX`), and the card's own is its smaller one.
        """
        image = self._discovery.get_candidate_image(candidate_image_id)
        work = self._discovery.get_candidate_work(image.candidate_work_id)
        kept = self._kept(image, max_edge=ENLARGED_MAX_EDGE_PX if enlarged else BROWSER_MAX_EDGE_PX)
        if kept is not None:
            rendered = kept_preview(kept)
            if rendered is not None:
                return rendered
        raise ServiceError(self._absent_preview_note(image, work))

    def _kept(self, image: CandidateImage, *, max_edge: int) -> Path | None:
        """The kept file that answers an ask of `max_edge` px for this instance, or `None`."""
        return None if image.preview_path is None else self._pictures.find(image.preview_path, max_edge=max_edge)

    def _view(self, work: CandidateWork, *, pictures: bool) -> CandidateView:
        images = self._discovery.list_candidate_images(work.id)
        chosen = self._shown(work, images)
        held_id = self._discovery.held_artwork_id(work)
        known = None if work.wikidata_qid is None else self._registry_works.kept(work.wikidata_qid)
        date, medium = self._made(chosen, known, held_id)
        return CandidateView(
            work=work,
            shown=None if chosen is None else self._instance(chosen, work, pictures=pictures),
            instances_held=len(images),
            instances_surviving=sum(1 for image in images if image.rejected_at is None),
            held_artwork_id=held_id,
            date_created=date,
            medium=medium,
            registry_image=None if known is None else known.image,
            registry_image_doubted=False if known is None else known.image_doubted,
            another_on_offer=_another_on_offer(chosen, images),
        )

    def _made(
        self, shown: CandidateImage | None, known: RegistryWork | None, held_id: str | None
    ) -> tuple[str | None, str | None]:
        """When the work was made and of what: the pictured scan's own record first, then the registry, then the held one.

        Read from what is here already: the record a search read with the scan,
        the registry's answer about the item while it is kept, and the library's
        own work where this is the same one. Nothing is asked, so a page of these
        waits on nobody, and a work nobody has described says nothing.
        """
        facts = None if shown is None else shown.facts
        date, medium = (None, None) if facts is None else (facts.date, facts.medium)
        if known is not None:
            words = ", ".join(known.media)
            date = date or _year(known.year)
            medium = medium or (words[:1].upper() + words[1:]) or None
        if held_id is not None and not (date and medium):
            held = self._catalogue.get_artwork(held_id).artwork
            date, medium = date or held.date_created, medium or held.medium
        return date, medium

    def _shown(self, work: CandidateWork, images: Sequence[CandidateImage]) -> CandidateImage | None:
        """The instance whose picture stands for a work: the selected one, else the best surviving one.

        **A work whose best copy is too small is shown by that copy** (`NotKept.BELOW_MINIMUM`),
        though a search may have put a larger scan of something else on offer: the card
        says that the best copy is small, and this is the one it speaks of.
        """
        # Asked of `is_selected` rather than taken from position zero: the store
        # sorts the selected instance first, but a work with no selection would
        # then be represented by whichever instance happened to sort next —
        # including one the curator had already rejected.
        chosen = next((image for image in images if image.is_selected), None)
        if work.not_kept_because is NotKept.BELOW_MINIMUM and not (chosen is not None and chosen.selected_by_person):
            chosen = self._discovery.small_copy(work, images) or chosen
        # Falling back through `selection.surviving` rather than a local sort, so
        # this picture is the one `best` would choose if the minimum were lifted. A
        # second ordering here is how a curator's card and the automatic choice
        # come to disagree about which scan is the best of a bad set.
        #
        # It is *not* a claim about which row leads `list_images`: that card is
        # capped and includes rejected instances, so its first row is whatever the
        # store ranks first among those kept, which in a selectionless state can
        # be a scan already turned down. The two answers coincide wherever a
        # selection exists and are different questions everywhere else.
        if chosen is None:
            chosen = next(iter(selection.surviving(images, precedence=self._discovery.precedence)), None)
        return chosen

    def _instance(self, image: CandidateImage, work: CandidateWork, *, pictures: bool) -> InstanceView:
        preview, preview_note = self._preview(image, work) if pictures else (None, self._unasked_preview_note(image, work))
        fit, fit_note = self._fit(image)
        return InstanceView(image=image, fit=fit, fit_note=fit_note, preview=preview, preview_note=preview_note)

    def _unasked_preview_note(self, image: CandidateImage, work: CandidateWork) -> str | None:
        """Whether a picture is missing, for a caller that is not taking the bytes.

        A browser fetches each picture by URL, so decoding one here to discover it
        exists costs a re-encode whose output is discarded — roughly doubling what
        a page of a review grid costs on the machine this runs on. What the card
        needs is whether to ask at all, and a `stat` answers that.

        The cost is that a file which is present but will not *decode* is reported
        here as available. That is not a lost diagnosis: the card asks, the picture
        route decodes, and the refusal carries the same sentence this would have.
        It is the honest answer besides — nothing has read the bytes yet, and
        claiming otherwise would be a verdict reached without looking.
        """
        if self._kept(image, max_edge=BROWSER_MAX_EDGE_PX) is not None:
            return None
        return self._absent_preview_note(image, work)

    def _fit(self, image: CandidateImage) -> tuple[Fit | None, str | None]:
        """Whether this instance meets the quality minimum, or why that is not knowable."""
        if image.estimated_width is None or image.estimated_height is None:
            return None, (
                "The provider did not report this image's dimensions, so whether it is big enough is "
                "unknown — which is not the same as knowing it is small."
            )
        return self._profile.judge(width=image.estimated_width, height=image.estimated_height), None

    def _preview(self, image: CandidateImage, work: CandidateWork) -> tuple[InlinePreview | None, str | None]:
        """The picture this instance travels with, or why it travels without one."""
        kept = self._kept(image, max_edge=INLINE_MAX_EDGE_PX)
        if kept is not None:
            rendered = inline_preview(kept)
            if rendered is not None:
                return rendered, None
        return None, self._absent_preview_note(image, work)

    def _absent_preview_note(self, image: CandidateImage, work: CandidateWork) -> str:
        """Which of the four reasons this instance has no picture to show.

        **Asked only after a read has already failed**, which is what makes it
        honest rather than merely usually-right, and it is why this is a separate
        method rather than a check the callers make first. A `preview_path` that
        exists is not a promise the bytes decode, and a file-existence check made
        *before* the read is not atomic with it. Asked afterwards, "the file is
        not there" is true at the moment it is stated however it came to be true,
        and the `stat` is spent only on the failing path.

        Shared by both readers, so a curator who reaches the absence through a
        card and one who reaches it through a refused picture request are told
        the same thing. Two hand-written versions of these four sentences would
        be four chances for the pair to disagree about the same file.
        """
        if image.preview_path is None:
            # Since 2026-10-06 nothing deletes a kept picture, so a row with no
            # path is one whose picture never arrived. A decided work has a
            # second, older reason: until that day a decided work's previews
            # were deleted and their rows cleared, and the row cannot say which
            # happened. The sentence names both rather than guessing, because the
            # never-cached one alone sends whoever asks to phase 2's fetching.
            if work.verdict.is_terminal:
                return (
                    f"No local copy of this image is kept, so it cannot be shown here. This work was "
                    f"{work.verdict}: either no picture arrived when it was found, or it was deleted when the "
                    "work was decided, as previews were until 2026-10-06. Its source URL is reported beside it."
                )
            return "No local copy of this image was kept, so it cannot be shown here. Its source URL is reported beside it."
        # **Absent and unreadable are different answers, and a row can name a
        # file that is simply gone** — lost from the disk, or an old `previews/`
        # file that was missing when the import looked. Reporting that as
        # unreadable would be the corruption message for a file that is not
        # there, which sends whoever asks looking for a bad download. A kept
        # picture, or a file at a path the store did not hand out (one the import
        # refused), is there and did not read; anything else is absent.
        if self._kept(image, max_edge=BROWSER_MAX_EDGE_PX) is None and not (self._art_root / image.preview_path).exists():
            return (
                "No local copy of this image is on disk, so it cannot be shown here: the file its record names "
                "is no longer there. Its source URL is reported beside it."
            )
        return (
            "The kept copy of this image could not be read, so it cannot be shown here. Its source " "URL is reported beside it."
        )
