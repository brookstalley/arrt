"""What the pipeline before acceptance stores: its enumerations and its records.

The counterpart to `records.py`, split the same way the services are: a work that
has been accepted is a catalogue record, and everything it went through to get
there is one of these. They share a file and a transaction, never a table.

**A work is distinct from an image of it, at every stage.** `CandidateWork` is a
work discovery proposed; `CandidateImage` is one image instance found for it, of
which there are usually many. Collapsing them would present a curator with ten
copies of one painting and ask them to approve one — the product failing at the
thing it exists to do, with nothing erroring.

Costs are `Decimal`, never `float`. A tenth of a cent that cannot be represented
exactly is a rounding error in a running total that nobody will ever reconcile
against the provider's own figure.
"""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Final

from arrt.persistence.records import AcquisitionMethod, RecordFacts, RightsStatus, SourceClass, VocabularyKind


class RunKind(StrEnum):
    """Which phases a run performs, and where its works came from.

    A `RESOLVE` run is the re-search behind `resolve_images` — phase 2 on its
    own, over works some earlier run proposed. It is the same entity rather than
    a weaker handle beside it, which is what gives a paid, minutes-long operation
    a status to poll, a cancel, a cost of its own, and a guard against the same
    work being submitted to two of them at once.

    A `GET` run is phase 2 over works the curator chose from the registry, each
    by its Wikidata item. It has no phase 1 and spends nothing, and it is a run
    for the same reasons a re-search is.
    """

    DISCOVERY = "discovery"
    RESOLVE = "resolve"
    GET = "get"


class InitiatedBy(StrEnum):
    """Which surface started a run.

    Recorded because an agent can start one without the curator watching, so "why
    did forty Dalí candidates appear, and who asked for them" has to be
    answerable from the data — and because it makes agent spend attributable per
    surface rather than only per month.

    It is **not** an authorisation input. Every surface has identical authority;
    branching behaviour on this field would reintroduce the parity split the MCP
    requirement exists to prevent.
    """

    WEB_UI = "web_ui"
    WEB_UI_AGENT = "web_ui_agent"
    MCP_CLIENT = "mcp_client"
    #: Started by Arrt itself with nobody watching, behind the unattended
    #: settings (`library/services/unattended.py`). What it spends is summed
    #: against the month's unattended allowance, the one decision it feeds; the
    #: run views and the runner's log show it as they show every value.
    UNATTENDED = "unattended"


class RunStatus(StrEnum):
    """Where a run is, including the six ways it can end.

    **Each terminal state describes a different thing and none may absorb
    another.** `COMPLETED` finished, `FAILED` broke, `HALTED_BY_BUDGET` hit the
    provider's cap, `DECLINED` was priced and refused by the curator, `CANCELLED`
    was stopped on request mid-flight, and `INTERRUPTED` had its process stopped
    underneath it. Collapsing any of them makes a deliberate choice
    indistinguishable from a malfunction: an interrupted run is simply re-run,
    a failed one is investigated.
    """

    RESOLVING_WORKS = "resolving_works"
    #: Stopped for the curator's approval. Nothing enters it since 2026-10-07,
    #: when asking became the approval; a run stored here before still leaves
    #: by approve, decline or cancel.
    AWAITING_APPROVAL = "awaiting_approval"
    RESOLVING_IMAGES = "resolving_images"
    COMPLETED = "completed"
    FAILED = "failed"
    DECLINED = "declined"
    CANCELLED = "cancelled"
    HALTED_BY_BUDGET = "halted_by_budget"
    INTERRUPTED = "interrupted"

    @property
    def is_terminal(self) -> bool:
        """Whether the run is over, however it ended.

        This is what coverage of a work by a resolve run is keyed on, so a state
        wrongly counted as live would refuse those work ids forever.
        """
        return self not in _ACTIVE

    @property
    def is_process_held(self) -> bool:
        """Whether the run only advances while the process that owns it is alive.

        `AWAITING_APPROVAL` is deliberately excluded even though it is active.
        That state advances when the *curator* calls approve; it is durable,
        human-held state that is supposed to outlive a restart. Reconciling it
        would let a `systemctl restart` — the documented deploy step — destroy a
        pending decision along with the phase-1 spend already incurred to produce
        it. A rule justified by process liveness must apply only to the states
        process liveness actually governs.
        """
        return self in _PROCESS_HELD


#: The states a run can still leave under its own power.
_ACTIVE = frozenset({RunStatus.RESOLVING_WORKS, RunStatus.AWAITING_APPROVAL, RunStatus.RESOLVING_IMAGES})

#: The states that only advance while the owning process lives. See `is_process_held`.
_PROCESS_HELD = frozenset({RunStatus.RESOLVING_WORKS, RunStatus.RESOLVING_IMAGES})


class ResolutionStatus(StrEnum):
    """Whether the latest attempt to find an image for a work found one.

    Tracks the **latest** attempt, whether that was the original phase 2 or a
    later re-search — which is what gives a failed re-search a terminal
    representation without adding a verdict value for it.

    `UNRESOLVED` is a first-class outcome, not an absent row. Dropping such a work
    from the batch discards a real signal, and attaching a low-confidence
    near-match actively launders it. **What the signal says depends on which route
    reached it** — see `UnresolvedReason`, which is set on the same write. Only
    `NOT_HELD` is evidence that phase 1 may have invented the work; the others mean
    the collection has it and cannot offer it in a usable form, or that the curator
    has already turned down what it offered.
    """

    PENDING = "pending"
    RESOLVED = "resolved"
    UNRESOLVED = "unresolved"


class WorkProvenance(StrEnum):
    """Who put this work in front of the curator — the model, or the collection.

    **The distinction is a promise, not a label.** A `PROPOSED` work is one phase
    1 named and phase 2 tried to confirm; an `OFFERED` work is one a wired
    collection holds, drawn by filtering that collection and carrying its own
    title and attribution verbatim. Presenting the second as the first is exactly
    the confident near-match this product forbids — the curator would be shown a
    work the model never named, under a name it did — so the two are held apart
    at the record rather than at each surface that renders them.

    `PROPOSED` is the default everywhere it is absent, which is what lets rows
    written before the column existed read correctly: every one of them came from
    phase 1, because nothing else could write a candidate work then.
    """

    PROPOSED = "proposed"
    OFFERED = "offered"
    #: The curator chose this work from the registry, by its Wikidata item. Its
    #: title and maker are the registry's, and nothing proposed or offered it.
    CHOSEN = "chosen"


class Confirmation(StrEnum):
    """Whether anything outside the model confirms a proposed work exists, as the review card says it.

    A model asked for works will occasionally name a plausible one that does not
    exist, while the card's badges and Accept read as a match. This is what the
    card marks *Not confirmed*. **Never the model's word**, which it gives for
    nearly every work, found or not.
    """

    #: A source confirms it: a page phase 1's search returned names it by its
    #: artist, a gallery's own page lists it, a holder's record matches its title
    #: and artist, the curator chose it by its Wikidata item, or a wired
    #: collection offered it from its holdings.
    CONFIRMED = "confirmed"
    #: Phase 1 named it, and no source found so far does.
    UNCONFIRMED = "unconfirmed"
    #: Phase 1 named it with no search result to check it against: a run that
    #: did not search, and every work proposed before this was recorded.
    UNKNOWN = "unknown"

    @property
    def rank(self) -> int:
        """Where a review listing puts it: confirmed first, unknown next, unconfirmed last."""
        return _CONFIRMATION_ORDER.index(self)


_CONFIRMATION_ORDER: Final[tuple[Confirmation, ...]] = (
    Confirmation.CONFIRMED,
    Confirmation.UNKNOWN,
    Confirmation.UNCONFIRMED,
)


class UnresolvedReason(StrEnum):
    """Which kind of nothing an unresolved work came back with.

    A bare `UNRESOLVED` cannot distinguish a title nobody holds from a scan too
    small for the wall, and neither a curator nor anyone diagnosing a run
    afterwards can act without knowing which. The routes are not interchangeable:
    `NOT_HELD` is a fact about the collection, `IDENTITY_REFUSED` about two
    spellings of a name, `SIZE_UNKNOWN` and `BELOW_FLOOR` about the record, and
    `ALL_REJECTED` about the curator.

    **The value is derived, never asserted by a caller.** It records decisions the
    judgement already makes and would otherwise throw away, so it cannot disagree
    with what is actually stored — the same reason the status beside it is read
    from a work's instances rather than passed in.

    `depth` is how far a work got before it was refused, and it is what settles a
    work whose results were refused at several different gates: the deepest gate
    any of them reached is the most informative thing that is true. It is a
    property here rather than an ordering written at the derivation site because a
    sixth member added without a depth is then a failure at definition rather than
    a silent tie broken by whichever result the provider happened to return first.
    """

    NOT_HELD = "not_held"
    IDENTITY_REFUSED = "identity_refused"
    SIZE_UNKNOWN = "size_unknown"
    BELOW_FLOOR = "below_floor"
    ALL_REJECTED = "all_rejected"

    @property
    def depth(self) -> int:
        """How far the work got before this gate refused it. Higher is further."""
        return _REFUSAL_DEPTH[self]


#: Ordered shallowest to deepest, which is the precedence when several apply.
#:
#: **Only the first three are ever ranked**, and they are the three a search can
#: refuse a result at. `BELOW_FLOOR` and `ALL_REJECTED` are read from rows the work
#: already holds, which the derivation consults *before* it looks at any refusal at
#: all — so their entries here are never compared against anything. They are listed
#: for totality, so that `depth` is defined for every member and a sixth one cannot
#: be added without deciding where it sits; their equal value records that ranking
#: them against each other would be meaningless, since rejected instances are
#: filtered out before the floor applies and a work can only ever be one of them.
_REFUSAL_DEPTH: Final[dict[UnresolvedReason, int]] = {
    UnresolvedReason.NOT_HELD: 0,
    UnresolvedReason.IDENTITY_REFUSED: 1,
    UnresolvedReason.SIZE_UNKNOWN: 2,
    UnresolvedReason.BELOW_FLOOR: 3,
    UnresolvedReason.ALL_REJECTED: 3,
}


class NotKept(StrEnum):
    """Why a work the curator asked to keep on sight was left in New arrivals instead.

    A Get asked with `keep` accepts what it finds without a second act, and only
    what it is sure of: a confirmed match, at or above the quality minimum, that
    shows the picture the curator pressed. Each value here but the last is one way a
    search fell short of that, for a client to word.
    Written by the attempt that decided it (`DiscoveryService.record_resolution`),
    as `UnresolvedReason` is, and cleared when the work is accepted.
    """

    #: The best scan's record agrees on too little to be sure it is this work.
    DOUBTFUL_MATCH = "doubtful_match"
    #: The best scan that shows the picture the curator pressed is under the quality
    #: minimum. Said whatever else could not be asked: they can act on it today.
    BELOW_MINIMUM = "below_minimum"
    #: The work was found, and no record says how large its scan is.
    SIZE_UNKNOWN = "size_unknown"
    #: Every source that could be asked was, and none holds it.
    NOT_FOUND = "not_found"
    #: Nothing was found to show for it, and at least one source could not be asked, so
    #: nothing is known either way (`CandidateWork.not_asked_of`).
    NOT_ASKED = "not_asked"
    #: The curator has turned down a scan of it, so the next one is theirs to judge.
    TURNED_DOWN = "turned_down"
    #: The catalogue came to hold it by another way while this search ran.
    ALREADY_HELD = "already_held"
    #: No scan of it that is large enough shows the picture the curator pressed: each
    #: seems a detail of it, or something else (`CandidateImage.shows_picture`).
    ANOTHER_PICTURE = "another_picture"
    #: The scans could not be compared with that picture, or there is none to compare
    #: them with, so nothing says they show it.
    NOT_COMPARED = "not_compared"
    #: Nothing is wrong with the scan on offer. The work was waiting for the curator with
    #: a scan to judge when it was looked for again, so which one it is kept on is theirs.
    LOOKED_AGAIN = "looked_again"


class Verdict(StrEnum):
    """What the curator decided about a proposed work.

    `WANTED` is the verdict an accept/reject binary cannot express — "I want this
    work, and I do not hold a scan of it I would accept". It covers a work whose
    scan on offer the curator turned down and a work no scan was found for at
    all, because those are one wish: the difference is read from the work's
    instances (a wanted work with a turned-down instance was turned down), not
    stored. It is not terminal, and it must never write dedup-key suppression:
    modelling it as a rejection would silently lose a painting the curator
    explicitly asked to keep. It means exactly one thing, a statement of intent,
    and intent does not change when a re-search starts or finishes.

    The one way in is `DiscoveryService.want`; `set_verdict` refuses it.

    Stored rows once spelled this `awaiting_better_image`, which was false of a work
    that never had a scan. Stored rows are rewritten by
    `migrations.rename_awaiting_to_wanted`, and no surface accepts the old
    spelling (`api-contract.md` § Versioning).
    """

    PENDING = "pending"
    ACCEPTED = "accepted"
    REJECTED = "rejected"
    WANTED = "wanted"

    @property
    def is_terminal(self) -> bool:
        """Whether the curator has finished with this work.

        A resolve run completing must not write over one of these: only the
        curator's verdict is authoritative, and overwriting an acceptance would
        leave a work holding an `artwork_id` and a non-accepted verdict, which
        nothing else in this model can produce or repair.
        """
        return self in _DECIDED


#: The verdicts that are the curator's final word. See `Verdict.is_terminal`.
_DECIDED = frozenset({Verdict.ACCEPTED, Verdict.REJECTED})


class SpendCategory(StrEnum):
    """What a cost was incurred doing.

    `WEB_SEARCH` is separate because it is billed per search rather than per
    token, so a token-only breakdown would misattribute it. `IMAGE_RESEARCH` is
    re-search spend and attributes to the resolve run that incurred it, rolling
    up to the original intent through the run's parent.

    `CONVERSATION_TOKENS` is what the retired intent-forming conversation spent.
    Nothing writes it now, and it stays so those rows still read and still count
    in the month: the money was spent. `ASK_TOKENS` is what Ask's replies
    spend, one row per reply that was billed anything.
    """

    DISCOVERY_TOKENS = "discovery_tokens"
    WEB_SEARCH = "web_search"
    IMAGE_RESEARCH = "image_research"
    MAT_COLOR_VISION = "mat_color_vision"
    CONVERSATION_TOKENS = "conversation_tokens"
    ASK_TOKENS = "ask_tokens"


class CostStatus(StrEnum):
    """Whether a spend row's `cost_usd` is what the provider said the call cost.

    `UNKNOWN` is a call that was sent and ended without an answer that said
    what it cost: a read timeout, a dropped connection, a gateway's 5xx, an
    unreadable 2xx body, an Ask reply cancelled mid-call. The provider may have
    billed it (`openrouter-api-findings.md` § A call that fails after it was
    sent), so the row is written, with `cost_usd` 0, and every sum counts it
    apart: "at least $X, and N calls whose cost is unknown". Nothing ever
    settles one: the generation lookup that might answered 404 on every
    attempt, and a timed-out request carries no id to look up.

    `KNOWN` is the column's default, so every row written before the column
    existed, and every row an older release writes, reads as known: the figure
    those rows hold is the provider's own.
    """

    KNOWN = "known"
    UNKNOWN = "unknown"


@dataclass(frozen=True, slots=True)
class DiscoveryRun:
    """One invocation of the discovery flow, and what it cost.

    `intent_text` is the curator's words verbatim, and a resolve run has none of
    its own — it inherits the parent's, which is what keeps "what did asking for
    Dalí actually cost" answerable once spend is spread across a chain of runs.

    `approval_required` is false on every run started since 2026-10-07, when
    the approval gate was removed (asking is the approval). It is kept rather
    than dropped because a run that stopped for approval before then must still
    read as "this stopped for approval".

    There is no `target_candidate_count`: the phase-1 work list *is* the count,
    and it is a reviewable, trimmable list rather than a number guessed in
    advance.
    """

    id: str
    kind: RunKind
    initiated_by: InitiatedBy
    status: RunStatus
    approval_required: bool
    started_at: datetime
    parent_run_id: str | None = None
    intent_text: str | None = None
    strategy: str | None = None
    estimated_cost_usd: Decimal | None = None
    actual_cost_usd: Decimal | None = None
    unresolved_work_count: int | None = None
    completed_at: datetime | None = None
    #: The theme a Get's accepted works join instead of the default, by id, or
    #: None for the default. Programming's id, held here as an opaque reference
    #: that may fail to resolve (`architecture.md` seam rule 3): the Library
    #: records where the curator asked the works to go and never reads a theme.
    destination_theme_id: str | None = None
    #: Why the run's own worker ended it, in the words it composed: written by
    #: `failed` and `halted_by_budget`, the two endings nobody asked for, and
    #: null on every other. A curator reads a run long after the process that
    #: ended it is gone, and a reason held only in that process's log is one they
    #: cannot reach. Null too on any run that ended before the field existed.
    end_reason: str | None = None
    #: The Watch whose scheduled pass started this run, or None for a run a
    #: person or an agent started. Held without a foreign key, so a run outlives
    #: the Watch that started it: deleting a Watch never rewrites history.
    watch_id: str | None = None


@dataclass(frozen=True, slots=True)
class CandidateWork:
    """A work discovery proposed, and the curator's verdict on it.

    Distinct from Artwork because most candidate works never become one, and
    because a proposed title may be wrong or invented — a model asked for an
    artist's famous works will occasionally produce a plausible one that does not
    exist.

    `work_dedup_key` is the normalised work identity that stops discovery
    re-proposing declined works forever. How it is derived is a separate decision
    with its own evidence to gather; the column is here now because retrofitting
    suppression after rejections have accumulated makes the early ones
    unrecoverable.
    """

    id: str
    discovery_run_id: str
    proposed_title: str
    rationale: str
    work_dedup_key: str
    #: Whether the model named this work or a wired collection offered it. Not
    #: optional and not nullable in the record, because every work has one: a row
    #: whose provenance nobody set is a row phase 1 proposed, that being the only
    #: thing that could write one before collections were browsable. The *column*
    #: is nullable so the widening step can add it to files already on disk, and
    #: a null read back means `PROPOSED` for the same reason.
    provenance: WorkProvenance = WorkProvenance.PROPOSED
    resolution_status: ResolutionStatus = ResolutionStatus.PENDING
    verdict: Verdict = Verdict.PENDING
    artwork_id: str | None = None
    proposed_artist: str | None = None
    #: The browse query that produced an offered work, and how many works that
    #: query matched in the collection. `None` on a proposed work, which no query
    #: produced — and a set value on a proposed row is a bug.
    #:
    #: **Null does not mean proposed. `provenance` is the only thing that says
    #: which a work is.** An offered row written before these columns existed
    #: carries nulls too, so `offered_for_artist is not None` reads as "offered"
    #: for new rows and mislabels every older one. The reader below spells out the
    #: same thing from the other side; both are here because this is precisely the
    #: inference a reader makes on seeing two fields only one provenance ever
    #: sets.
    #:
    #: **Held as facts rather than folded into `rationale`.** The sentence they
    #: belong to is about the query, not the work: `product-brief.md` requires a
    #: curator to be able to tell being offered one work out of four hundred from
    #: one out of one, and asks that it be said once where the query's works are.
    #: Composing it per work put a per-group fact on a per-work field, which is
    #: how one run came to print the same thirty-word sentence twelve times.
    #:
    #: **`matched` is the collection's total and is never capped.** The per-run
    #: bound is applied after the browse, so a capped value would silently become
    #: the same number as the cards on screen and destroy the very comparison the
    #: requirement exists for.
    offered_for_artist: str | None = None
    offered_artist_matched: int | None = None
    #: The source that offered the work (its provider id). The scan an offer
    #: arrives with can be turned down and another museum's found, so which
    #: museum offered it is a fact about the work, not read off its scans.
    offered_by: str | None = None
    #: The Wikidata item the curator chose this work by. Set only on a `CHOSEN`
    #: work. Phase 2 hands it to the image sources, and acceptance stores it on
    #: the artwork, so the work is *Held* wherever the registry shows it.
    wikidata_qid: str | None = None
    #: Which kind of nothing, when `resolution_status` is `UNRESOLVED`; `None`
    #: otherwise. The two travel together on every write, so a work can never
    #: report that it found nothing without saying what kind of nothing it was.
    unresolved_reason: UnresolvedReason | None = None
    rejected_reason: str | None = None
    decided_at: datetime | None = None
    #: Whether a source names a work phase 1 proposed by its artist: true when a
    #: page its search returned does, a gallery's own page lists it, or a holder's
    #: record matches both; false when none has yet. `None` when there was nothing
    #: to check it against, and on every chosen or offered work, which no model
    #: named. A work proposed before sources were read for this carries the model's
    #: word instead, since the pages it was given were not kept to be read again.
    source_confirmed: bool | None = None
    #: The curator asked to keep this work when choosing it, so a search that
    #: finds a confirmed scan at or above the minimum accepts it. On the work
    #: rather than on its run, because pressing *keep* on one work of a Get
    #: already under way is about that work alone; and stored, so a restart
    #: between the asking and the finding does not lose it.
    keep: bool = False
    #: Why the last finished search left a work asked to be kept for review; `None` until
    #: one has, on a work never asked to be kept, and once it is accepted.
    not_kept_because: NotKept | None = None
    #: The sources, by id, that could not be asked in its last search, where that leaves
    #: it unsettled; empty once a search has settled it. Told of a work asked to be kept
    #: (`told_not_asked_of`), and there for one that may be yet.
    not_asked_of: tuple[str, ...] = ()
    #: When its next search by itself was set for. Read through `asked_again_at`, since
    #: an answer from its curator meanwhile ends it.
    search_due_at: datetime | None = None
    #: How many times the server has searched for it again by itself since a person last
    #: asked for it.
    times_asked_again: int = 0
    #: Until when a source that could not be asked in the last search asked to be left
    #: alone, the longest where several did; `None` where none did. No search the server
    #: makes by itself comes sooner, at a start either.
    left_alone_until: datetime | None = None

    @property
    def told_not_asked_of(self) -> tuple[str, ...]:
        """The sources a page names as not asked: none of a work nobody asked to keep, which was promised nothing."""
        return self.not_asked_of if self.keep else ()

    @property
    def asked_again_at(self) -> datetime | None:
        """When the server searches for it again by itself, or `None` where it does not.

        None while it is being searched for, once it has been as many times as it will
        be, and once somebody has answered it. **What a page promises is read from here,
        and the scheduler starts from here** (`KeepsJob`), so the two cannot differ.
        """
        return self.search_due_at if self.keep and self.verdict is Verdict.PENDING else None

    @property
    def confirmation(self) -> Confirmation:
        """Whether the card may present this work as confirmed (`Confirmation`).

        A chosen work is a Wikidata item and an offered one a collection's own
        holding, so each is confirmed by where it came from. A proposed work is
        confirmed only by a source that names it, and one nothing was checked
        against is `UNKNOWN`, never confirmed.
        """
        if self.provenance is not WorkProvenance.PROPOSED:
            return Confirmation.CONFIRMED
        if self.source_confirmed is None:
            return Confirmation.UNKNOWN
        return Confirmation.CONFIRMED if self.source_confirmed else Confirmation.UNCONFIRMED


def likeness_rank(*, shows_picture: bool | None) -> int:
    """Where a scan stands among its work's by what it shows: the picture first, then one not compared, then something else.

    The one order for it, read by whatever lists scans or chooses among them.
    """
    if shows_picture is None:
        return 1
    return 0 if shows_picture else 2


@dataclass(frozen=True, slots=True)
class CandidateImage:
    """One image instance found for a candidate work. Many per work, one selected.

    `confidence` and `quality_score` are separate because they conflict: a
    museum's own page is maximum confidence and may be lower resolution than a
    gigapixel scan elsewhere. Collapsing them into one number makes the trade
    invisible and the choice unexplainable, which is what `selection_rationale`
    exists to show a curator asking *why this one*.

    Losing instances are retained, never deleted. They are what makes an
    over-eager merge inspectable, they are the alternates the review card offers,
    and on acceptance they become the work's non-primary sources — which is what
    makes re-acquisition robust when an institution reorganises its site.

    **"The alternates the review card offers" is a claim about retention, and it
    is correct wherever it appears.** Recorded here, once, because the sentence is
    repeated in several layers and reads like the *ordering* claim that was
    retired across this surface — that a card leads with the choice, that what it
    omits ranks lowest, that its rows are the offerable ones. Those are false in
    states this model allows and were removed. This one only says a losing
    instance is kept and remains available to be chosen, which no cap or ordering
    changes. Whoever next audits that vocabulary can stop here rather than
    re-deriving the distinction.

    `preview_path` is the kept picture's path in the picture store (its larger
    tier), because review must not depend on a museum server being reachable.
    Kept for good since 2026-10-06 (`data-model.md` § Direction); the catalogue
    never depends on it, since an accepted work's imagery comes from acquisition
    rather than from a preview.

    `acquisition_method` is carried here rather than decided at acceptance
    because it is knowable only where the instance was found: the search reached
    it through a provider that either offers tiles, a direct file, or an API, and
    nothing downstream can recover which. Without it, promoting an instance into
    a source would have to guess the one field of a source that says how to fetch
    the bytes — and a wrong guess is a re-acquisition that fails at the moment
    every derived file has already been lost.
    """

    id: str
    candidate_work_id: str
    url: str
    provider: str
    source_class: SourceClass
    acquisition_method: AcquisitionMethod
    confidence: float
    is_selected: bool = False
    preview_url: str | None = None
    preview_path: str | None = None
    estimated_width: int | None = None
    estimated_height: int | None = None
    rights_status: RightsStatus | None = None
    quality_score: float | None = None
    selection_rationale: str | None = None
    rejected_at: datetime | None = None
    #: What the holder's own record says of the work and its maker, read with the
    #: instance and applied if this is the instance the work is accepted on.
    #: Null on a row written before it was kept, which is not a record that said
    #: nothing: that one is an empty `RecordFacts`.
    facts: RecordFacts | None = None
    #: Whether the scan shows the whole of the picture the work's page showed: true
    #: where it does, false where it seems a detail of it or something else, and null
    #: where the two were not compared, which every row written before this was kept
    #: is. **Null is never a yes** (`library/services/likeness.py`).
    shows_picture: bool | None = None
    #: Whether a person chose this scan, themselves or through an agent, where a search
    #: chose it otherwise. Read of the selected one alone, whose choosing it tells of:
    #: a Keep takes that scan and a later search leaves it on offer.
    selected_by_person: bool = False


@dataclass(frozen=True, slots=True)
class SpendRecord:
    """What was spent, on what, by which surface. Attribution and history.

    **This does not hold the ceiling and nothing consults it before spending.**
    The cap is a provider-side per-key credit limit that refuses calls once
    exhausted; a local sum that fails open is indistinguishable from one that
    works — no error, no alert, just a bill. What this is for is per-run and
    per-surface attribution, "what did this run cost", and monthly reporting,
    none of which is enforcement.
    """

    id: str
    category: SpendCategory
    cost_usd: Decimal
    occurred_at: datetime
    discovery_run_id: str | None = None
    artwork_id: str | None = None
    model_id: str | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    units: int | None = None
    #: Whether `cost_usd` is the provider's figure or a call whose cost nobody
    #: was told; an unknown row holds 0 (`CostStatus`).
    cost_status: CostStatus = CostStatus.KNOWN


class AffinitySentiment(StrEnum):
    """How warmly the curator holds a thing.

    Four values rather than a number, and **warmth is only half of a judgment** —
    `Affinity.open_to_more` carries the other half. "Meh on Magritte, but open to
    learning more" is two facts, and a single scalar renders it as a low value
    indistinguishable from "never show me this again".
    """

    LOVES = "loves"
    LIKES = "likes"
    COOL = "cool"
    DECLINES = "declines"


class AffinityDerivation(StrEnum):
    """Where a claim about the curator's taste came from.

    Deliberately *not* `FacetDerivation`, which is a different question with two
    answers about where a claim about a *work* came from. Only `VocabularyKind`
    is shared between the two sides; folding the derivations together would offer
    `observed` to a facet and `sourced` to a taste.

    **`OBSERVED` is a claim only the review path can honestly make**, and no
    caller may write it (review writes it, `taste.observe_artist`): it means the product read the judgment out of accept and
    reject behaviour, and a row asserting behaviour that never happened is
    indistinguishable afterwards from one the product earned.

    **`INFERRED` and `OBSERVED` both require a `rationale`.** Neither cites
    anything stored, so the rationale is the only evidence either has, and a
    judgment without one is one the product can neither explain nor revisit.
    """

    STATED = "stated"
    INFERRED = "inferred"
    OBSERVED = "observed"


@dataclass(frozen=True, slots=True)
class Affinity:
    """One standing judgment about a thing the curator has reacted to.

    Retained by design, and consulted when discovery proposes. Unique on
    (`kind`, `value`): one live judgment per thing, corrected in place rather
    than accumulating a history of contradictions the product would then have
    to arbitrate between.

    **`value` is a string and never a foreign key, and that is this record's
    central decision.** The product exists to surface artists the curator could
    not have named, so the overwhelmingly common case at the moment an affinity is
    written is an artist with no row in this catalogue at all. An FK would make
    the taste model unable to hold exactly the judgments it exists to hold, and
    would invert the flow: you could only love an artist you already owned.
    `artist_id` *follows* the name where a match happens to exist, and its absence
    means nothing.

    **An `inferred` row cites nothing.** It was read out of a conversation that
    the store no longer keeps, and its `rationale` is the evidence it has left.
    No new one can be written until saved threads give it something to cite
    (`library/services/taste.py`).
    """

    id: str
    kind: VocabularyKind
    value: str
    sentiment: AffinitySentiment
    #: Whether to keep offering this. **Independent of `sentiment`**, so a
    #: lukewarm reaction cannot silently blacklist an artist the curator
    #: explicitly asked to keep hearing about.
    open_to_more: bool
    derivation: AffinityDerivation
    created_at: datetime
    updated_at: datetime
    #: The account of the judgment in the curator's terms. Null is normal for
    #: `stated`, where the curator's own words are the account; required by the
    #: write path for the other two, where it is the only evidence there is.
    rationale: str | None = None
    #: Set only where `kind` is `artist` **and** the name resolves to a catalogue
    #: artist. Derived and re-derivable; never the identity.
    artist_id: str | None = None


@dataclass(frozen=True, slots=True)
class ResolveRunWork:
    """Which candidate works a resolve run covers. A join, nothing more.

    Deliberately not a `resolve_run_id` column on the work: a nullable column
    there would be a second copy of status living beside the run row, free to
    drift from it, and it would lose the history of earlier resolve attempts. A
    join records a fact about the run's *scope*, which does not change when the
    run's status does — so these rows are never deleted, and coverage is released
    by the run reaching a terminal state rather than by the row going away.
    """

    resolve_run_id: str
    candidate_work_id: str


@dataclass(frozen=True, slots=True)
class Sighting:
    """A page about a work that no installed plugin reads: a holder seen, and not yet reachable.

    Keyed by the work's Wikidata item, the only key the finder that offers pages
    has, and never by the page: two items can name one page, and one item many.
    It stores what its three questions read (`source-plugins.md` § Sightings) and
    nothing else: the host, for which reader to build next, comes from the URL,
    and so does whether a reader installed since now claims it.
    """

    wikidata_qid: str
    url: str


@dataclass(frozen=True, slots=True)
class SourceYield:
    """What one source has given this library: an observation, never a ranking.

    Counted from the records rather than kept as a tally, so it cannot drift from
    them and survives a restart. Keyed by the provider id a found image records,
    which is the source plugin's own name.
    """

    provider: str
    #: Distinct images, by address, this source has offered: to a search, or as
    #: one of a held work's sources. An image offered again by a later search is
    #: one image, and one the curator turned down still counts as offered.
    offered: int
    #: Works in the library whose chosen image (their primary source) is from it.
    chosen: int
    #: Of those, the works no other source offered any image for.
    only_here: int
    #: The median long edge, in pixels, of the offered images whose size is
    #: known; `None` when no offered image's size is known.
    median_long_edge: int | None


class SearchOutcome(StrEnum):
    """What one source said the last time phase 2 asked it about one work (`SourceSearch`).

    The pool's four answers (`library/discovery/pool.py`, `AskOutcome`), and one
    more that only the record has: `OWED`, a source asked that had not answered
    when the run stopped waiting for it. Its answer, when it comes, replaces it.
    """

    #: It answered, with whatever it holds, nothing included.
    ANSWERED = "answered"
    #: It cannot look a work like this one up.
    DECLINED = "declined"
    #: It could not be asked: nothing is known about what it holds.
    UNREACHABLE = "unreachable"
    #: It answered that every page the work's item links at it is gone (1.6).
    LINK_GONE = "link_gone"
    #: Asked, and not answered within the run's window; its answer is still owed.
    OWED = "owed"


@dataclass(frozen=True, slots=True)
class SourceSearch:
    """The newest search of one work at one source: when it was asked, and what it said.

    **Keyed by the work's id and the source's name, never by a URL**
    (`data-model.md` § Direction): the record answers four questions, and none
    of them needs an address. Status, after a restart: has this plugin answered
    anything in the searches it was asked (`SearchTally`). Phase 2: is any
    source still owed an answer for this work, so that its next pass waits for
    that source rather than for the window (`OWED`, `late`). Sources' yields:
    what each source contributed (`images`). Retention: one row per work and
    source, the newest, so the table grows with the works searched and never
    with the passes.

    A search the pass did not make (a plugin held back for the rest of a pass,
    `library/sources/loading.py` `one_pass`) writes no row: nothing was asked.
    """

    #: The candidate work searched for (`candidate_works.id`).
    candidate_work_id: str
    #: The source's name, the plugin's own (`FoundImage.provider`).
    provider: str
    #: When the run asked it.
    asked_at: datetime
    outcome: SearchOutcome
    #: When its answer arrived; None while it is owed.
    answered_at: datetime | None = None
    #: How many images it handed over with that answer.
    images: int = 0
    #: Whether the answer arrived after the run had stopped waiting for it, so
    #: the run settled the work without it.
    late: bool = False


#: How many of a source's newest searches Status counts: its last hundred works,
#: which says whether it is answering now, and bounds the read Status makes on
#: every page by the sources rather than by every work ever searched (23 ms over
#: 87,600 searches unbounded, measured 2026-11-20).
SEARCHES_COUNTED: Final[int] = 100


@dataclass(frozen=True, slots=True)
class SearchTally:
    """What one source's newest searches came to, counted from the record (`SourceSearch`), so it survives a restart.

    Counted over the newest search of each work, which is the only one kept, and
    over the `SEARCHES_COUNTED` works it was asked about most recently: `searched`
    is how many those are, and the rest divide them by what it said.

    **Status's three columns are read from it**: *Searches* is `searched`; *Hit
    rate* is `with_images` over `answered`; *Median latency* is
    `median_latency_seconds`. Both of the last two are over the works it
    answered, any of the three answers, so a source that says "cannot look this
    up" about most works has a low hit rate: it seldom hands over a picture.
    Each work's newest search only, never its history, so they say how the
    source does now; an answer that arrived after the run stopped waiting
    counts its true latency.
    """

    provider: str
    #: Works whose newest search asked this source, at most `SEARCHES_COUNTED`.
    searched: int
    #: Of those, the ones it answered: something, nothing, "cannot look this up", or "gone".
    answered: int
    #: Of those, the ones it could not be asked about.
    unasked: int
    #: Of those, the ones whose answer is still owed.
    owed: int
    #: When its newest answer of any kind arrived, or None when it has answered none.
    last_answered_at: datetime | None = None
    #: When it was last asked, or None when it has not been.
    last_asked_at: datetime | None = None
    #: Of those it answered, the ones it answered with at least one image (`SourceSearch.images` above 0).
    with_images: int = 0
    #: The median, in seconds, of `answered_at` less `asked_at` over those it
    #: answered (the mean of the middle two for an even count); None when it
    #: answered none.
    median_latency_seconds: float | None = None


@dataclass(frozen=True, slots=True)
class StoredSetting:
    """A setting's value as the household last chose it, and who chose it.

    The value is text in the setting's own spelling (`library/services/settings.py`
    reads and writes it), so a new setting needs no column. Only a chosen value is
    stored: a setting nobody has changed has no row and reads as its default.
    """

    key: str
    value: str
    updated_at: datetime
    updated_by: InitiatedBy


@dataclass(frozen=True, slots=True)
class Watch:
    """A household's standing request in words, which Arrt re-runs on a cadence with nobody watching.

    Its one policy is to leave what it finds in New arrivals: auto-accept is not
    offered (`security-model.md` § The unattended trigger fired). `cadence` and
    `last_refusal` are held as their text; `library/services/watches.py` owns
    their meaning, as the settings service owns a setting's spelling.

    What a Watch has spent is never stored here. It is read from `SpendRecord`
    through the runs whose `watch_id` names it, so the two cannot disagree.
    """

    id: str
    intent_text: str
    enabled: bool
    created_at: datetime
    created_by: InitiatedBy
    updated_at: datetime
    updated_by: InitiatedBy
    #: `hourly`, `daily` or `weekly`; None follows the `unattended_cadence` setting.
    cadence: str | None = None
    #: What its runs may spend in a UTC month; None leaves only the allowance.
    monthly_cap_usd: Decimal | None = None
    #: The last pass that judged it due, whether it started a run or was refused.
    last_attempt_at: datetime | None = None
    #: Its last started run; that run's status is the outcome, never copied here.
    last_run_id: str | None = None
    #: Why the last attempt did not start, or None when it did.
    last_refusal: str | None = None
