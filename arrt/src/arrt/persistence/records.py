"""What the catalogue stores: its enumerations and its records.

The records are plain frozen dataclasses. They carry no persistence behaviour —
no `save()`, no lazy relationship loading — so that a service holding one cannot
accidentally reach the database through it. Reads that need more go back through
the store, whose contract is `catalogue.py`.

**Only stored facts live here.** A value the catalogue derives rather than keeps
belongs with the function that derives it — the quality verdict is the worked
example and it is deliberately in `library/services/quality.py`, because whether
an image is big enough depends on the deployment's quality minimum. Storing it
would make the row a claim about one configuration that goes silently wrong the
day the minimum changes.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Any

from arrt import observations


class ArtworkStatus(StrEnum):
    """The only two states a catalogued work can be in.

    An artwork exists only once it has been accepted; everything before that
    is a candidate, which is a different entity with its own lifecycle.
    """

    ACCEPTED = "accepted"
    ARCHIVED = "archived"


class WorkOrder(StrEnum):
    """The orders the store can list works in: the toolbar's Sort (`ordering.WorkSort`), less what no column holds.

    Kept apart from `WorkQuery` deliberately. A query says *which* works, and its
    one object is what keeps a page, its total and its facet counts describing
    the same set; an order says only how that set is shown, and must move none
    of those numbers.
    """

    TITLE = "title"
    #: By the artist's name, unattributed works last: a work with no artist is
    #: ordinary, and leading with them would bury every named one.
    ARTIST = "artist"
    #: Most recently added first, by when the work entered the catalogue.
    NEWEST = "newest"


class IdentitySetBy(StrEnum):
    """Who set a registry identity (`wikidata_qid`), and so whether a matcher may fill it.

    `CURATOR` with no QID is the curator saying there is none, which is why the
    matcher reads this rather than the QID's absence to decide what it may fill.
    """

    MATCHED = "matched"
    CURATOR = "curator"


class SourceClass(StrEnum):
    """Which kind of place a work was obtained from.

    Load-bearing rather than descriptive: the two classes share almost nothing
    operationally. An institutional source offers gigapixel tiles, structured
    metadata, published rate limits and usually public-domain rights; a
    contemporary-web source offers one web JPEG, scraped or absent metadata,
    unknown per-site limits and usually copyright. Keeping the distinction in a
    column lets the pipeline branch once instead of scattering the difference
    through the acquisition code as conditionals on a provider string.
    """

    INSTITUTIONAL = "institutional"
    CONTEMPORARY_WEB = "contemporary_web"


class AcquisitionMethod(StrEnum):
    """How the bytes are fetched from a source."""

    DEZOOMIFY = "dezoomify"
    DIRECT_HTTP = "direct_http"
    API = "api"


class RightsStatus(StrEnum):
    """What is known about a source's rights.

    Recorded for every source, `UNKNOWN` included, because "we did not check"
    and "we checked and could not tell" are different facts and only the second
    is honest as `unknown`. The value gates nothing — it is shown in the review
    grid as a provenance and source-quality signal, since a holding
    institution's own public-domain scan is usually the authoritative file while
    unknown-rights images are more often downstream reproductions.
    """

    PUBLIC_DOMAIN = "public_domain"
    IN_COPYRIGHT = "in_copyright"
    UNKNOWN = "unknown"


class FetchStatus(StrEnum):
    """How the last fetch from a source went.

    `PARTIAL_TILES` is a normal dezoomify outcome and not an error: a tile
    server that drops a few tiles still yields a usable master image.
    """

    OK = "ok"
    PARTIAL_TILES = "partial_tiles"
    FAILED = "failed"


class FetchOutcome(StrEnum):
    """What the last fetch from a source said, finer than `FetchStatus`: kept beside it, never in its place.

    **Its own column, beside the coarse status, which keeps its three values.**
    An older release reads `last_fetch_status` as `FetchStatus(value)` and would
    fail on any new word there, which the catalogue's shape generation cannot see
    (`persistence/file.py`). So every outcome has one coarse status
    (`fetch_status`), the coarse column is written from it, and an older release
    reads every non-success as `failed`, as it always has. The two columns are
    one fact; `fetch_status` is the only rule joining them.

    **What each tells a curator, and what the queue does** (`queue.RETRY_RULES`):

    - `OK`, `PARTIAL_TILES`: the image is held. Not a failure.
    - `NONE_HELD`: the reader read the page and it shows no image. Settled until
      the work's Wikidata item changes.
    - `LINK_GONE`: the holder says the page is gone (source interface 1.6).
      Settled until the work's Wikidata item changes.
    - `UNASKED`: the holder could not be asked, or its plugin did not answer in
      time. Nothing is known about the image; tried again on the queue's next pass.
    - `FAULTED`: the plugin answered outside its interface. Tried again once
      Arrt next loads its plugins.
    - `FAILED`: anything else, and every failure recorded before outcomes were
      (a row whose outcome is null). On the queue's schedule
      (`queue.RETRY_AFTER`), then given up.
    """

    OK = "ok"
    PARTIAL_TILES = "partial_tiles"
    NONE_HELD = "none_held"
    UNASKED = "unasked"
    FAULTED = "faulted"
    LINK_GONE = "link_gone"
    FAILED = "failed"

    @property
    def fetch_status(self) -> FetchStatus:
        """The coarse status written beside this outcome, which is all an older release reads."""
        return _COARSE_STATUS[self]

    @classmethod
    def read(cls, value: object) -> FetchOutcome | None:
        """A stored outcome, or `None` for one this release does not know.

        **The one lenient read, and why.** This column is the one built to grow:
        the next release may add a word to it, and a rollback to this one would
        then meet it. Reading that as unclassified is what the coarse status
        beside it already says (`failed`), where refusing it would break the
        rollback this column exists to keep. A value that is not text at all is
        not a word from any release, and is refused.
        """
        if value is None:
            return None
        if not isinstance(value, str):
            raise TypeError(f"A stored fetch outcome is text, not {value!r}.")
        try:
            return cls(value)
        except ValueError:
            return None


class FailureKind(StrEnum):
    """What kind of failure a fetch or a preparation met, beside the words it gave: what Activity › Queue groups by.

    **Display grouping only.** It never decides when a work is tried again: every
    failure that carries one is on the queue's schedule (`FetchOutcome.FAILED`, or
    a failure that was no fetch's), and `queue.RETRY_RULES` reads the outcome
    alone. So a kind can be added, merged or reworded without a retry rule, and a
    work's own sentence (`detail`) still says what happened to it. It exists
    because that sentence carries per-work detail (an address, a size, an
    exception's words), so grouping by it gave one group per work.

    - `UNREACHABLE`: the source could not be reached, or the download stalled
      or was cut off.
    - `HTTP_REFUSED`, `HTTP_MISSING`, `HTTP_SERVER`: the holder answered with an
      HTTP error: a refusal (a 4xx other than the two below), nothing there (404,
      410), or a failure of its own (5xx).
    - `TOO_LARGE`: more bytes than the byte ceiling, an image over the pixel
      ceiling that cannot be reduced to it, or more pixels than the server decodes.
    - `EMPTY`: the answer had no bytes.
    - `UNREADABLE`: bytes arrived and are no image this server reads.
    - `URL_REFUSED`: the fetch policy refused the address before it was fetched.
    - `REDIRECT_REFUSED`: the source redirected in a way the transport does not
      follow: too many hops in a row, or to no address.
    - `NOT_WRITTEN`: the bytes could not be written to this server's own
      folder (a permission, an I/O error); a full or read-only disk pauses the
      queue instead and is no work's failure.
    - `TILES_FAILED`, `TIMED_OUT`: a tiled fetch wrote no image, or did not end
      in the time allowed.
    - `NO_FETCH_PATH`: the source names a way of fetching that nothing builds.
    - `NO_SOURCE`, `NO_PRIMARY`: no source to fetch from (or the one named is not
      the work's), or several and none primary.
    - `NOT_PREPARED`: the image was fetched and its preparation refused.
    - `UNEXPECTED`: an error nothing anticipated, counted against the work: a
      fault of this server's own, or of its wiring, and anything a fetch raised
      that no kind above names.
    """

    UNREACHABLE = "unreachable"
    HTTP_REFUSED = "http_refused"
    HTTP_MISSING = "http_missing"
    HTTP_SERVER = "http_server"
    TOO_LARGE = "too_large"
    EMPTY = "empty"
    UNREADABLE = "unreadable"
    URL_REFUSED = "url_refused"
    REDIRECT_REFUSED = "redirect_refused"
    NOT_WRITTEN = "not_written"
    TILES_FAILED = "tiles_failed"
    TIMED_OUT = "timed_out"
    NO_FETCH_PATH = "no_fetch_path"
    NO_SOURCE = "no_source"
    NO_PRIMARY = "no_primary"
    NOT_PREPARED = "not_prepared"
    UNEXPECTED = "unexpected"

    @classmethod
    def read(cls, value: object) -> FailureKind | None:
        """A stored kind, or `None` for one this release does not know, which groups by its words as before.

        Lenient for `FetchOutcome.read`'s reason: a later release may add a kind,
        and a rollback to this one then meets it. A value that is not text is
        refused.
        """
        if value is None:
            return None
        if not isinstance(value, str):
            raise TypeError(f"A stored failure kind is text, not {value!r}.")
        try:
            return cls(value)
        except ValueError:
            return None


#: Every outcome's coarse status. Built whole and checked at import: an outcome
#: added without one fails here, by name, rather than reading as a default.
_COARSE_STATUS: dict[FetchOutcome, FetchStatus] = {
    FetchOutcome.OK: FetchStatus.OK,
    FetchOutcome.PARTIAL_TILES: FetchStatus.PARTIAL_TILES,
    FetchOutcome.NONE_HELD: FetchStatus.FAILED,
    FetchOutcome.UNASKED: FetchStatus.FAILED,
    FetchOutcome.FAULTED: FetchStatus.FAILED,
    FetchOutcome.LINK_GONE: FetchStatus.FAILED,
    FetchOutcome.FAILED: FetchStatus.FAILED,
}
if _missing := set(FetchOutcome) - set(_COARSE_STATUS):
    raise RuntimeError(f"Fetch outcomes with no coarse status: {', '.join(sorted(_missing))}.")


class RenditionKind(StrEnum):
    """What a derived image is for.

    There is no `label` kind. A label is rendered by the Player from the
    text fields the theme manifest carries, because its geometry is the e-paper
    panel's — a device the server does not own and must not hold facts about.
    Every kind here is device-independent: a `THUMBNAIL` is the work itself,
    small, for a library tile; and a `WALL_PREVIEW` is the work at a size a
    browser column shows sharply, for the Work page. Both are drawn from the
    original. No kind is composed for a screen: the Player that owns a screen
    draws its mat.

    A `PRESENTATION_MASTER` is the Original, upright and unmatted, capped at
    7,680 px on its long edge: the device-independent image a Player composes
    its own wall from. Its target size is the cap,
    not the size it came out at.
    """

    THUMBNAIL = "thumbnail"
    WALL_PREVIEW = "wall_preview"
    PRESENTATION_MASTER = "presentation_master"


class MatMethod(StrEnum):
    """How a mat colour was arrived at.

    Recorded because the fallback is invisible otherwise: the 2024 pipeline
    silently substituted a darkened dominant colour whenever the vision model
    failed, so a hand-quality choice and a mechanical one were indistinguishable
    in the data.
    """

    VISION_MODEL = "vision_model"
    #: The dominant-colour derivation, taken because the model was asked and
    #: gave no usable answer (or none is configured). The state the 2024
    #: pipeline entered silently, so it says so.
    DOMINANT_COLOR_FALLBACK = "dominant_color_fallback"
    #: A colour a person set, by hand or with a one-press preset.
    MANUAL = "manual"
    #: The same dominant-colour derivation, asked for by a person: a curator's
    #: *Re-derive*. Not the fallback, because no model was asked and none
    #: failed; not manual, because the colour was computed rather than picked.
    DERIVED = "derived"


class VocabularyKind(StrEnum):
    """The one typed vocabulary, used from both sides.

    **This enum is deliberately shared rather than duplicated, and the sharing is
    the reason `WorkFacet` exists at all.** One set of terms then serves three
    purposes: what a work *is* (`WorkFacet.kind`), what the curator *likes*
    (`Affinity.kind`), and what discovery weights when it proposes. Two
    vocabularies for one idea is the drift being avoided — "Post-Impressionism"
    as a taste and "post impressionist" as a catalogue value cannot be matched,
    and nothing would report the mismatch.

    **`Affinity` binds to this type rather than declaring its own**, which is
    what makes the agreement structural. Widening one without the other would
    silently break the join that makes taste useful, and the only way to stop
    that being a promise is for there to be one enum to widen. `Affinity` itself
    lives in `discovery_records.py`, with the rest of what the curator's
    asking produces.

    Closed on purpose. A free-text kind turns a typo into a new dimension, and
    nothing downstream can tell `subject` from `subjcet`; a seventh kind is a
    schema change, which is the point.
    """

    ARTIST = "artist"
    MOVEMENT = "movement"
    ERA = "era"
    SUBJECT = "subject"
    MEDIUM = "medium"
    PALETTE = "palette"


class FacetDerivation(StrEnum):
    """Where a facet's claim about a work came from.

    Never absent — an unlabelled facet is a guess wearing a citation.

    **The expected steady state is that most facets are `INFERRED`**, and that is
    a fact about the providers rather than a defect: `library/discovery/browse.py` records
    that for the Art Institute "style, classification and period were measured
    missing on ordinary spellings", and that collection publishes no style field
    at all. Which is exactly why every row has to say which it is — a facet the
    museum published and a facet a model guessed carry different authority, and a
    curator correcting the catalogue needs to know which one they are arguing
    with.

    Deliberately *not* `Affinity.derivation`, which is a different question with
    three answers (`stated`, `inferred`, `observed`) about where a *taste* came
    from. Only `kind` is the shared vocabulary.
    """

    SOURCED = "sourced"
    INFERRED = "inferred"


@dataclass(frozen=True, slots=True)
class TextCredit:
    """Whose words a text is, where they are published, and under what licence.

    All three or none: a text shown without its source is a text nobody can
    check, and most licences that let it be shown ask for its author's name.
    """

    #: The author as a page credits them: "Art Institute of Chicago", "Wikipedia".
    source: str
    #: The page the words stand on, an `https` address.
    url: str
    #: The licence's short name, as its text is commonly cited: "CC BY 4.0", "CC0".
    licence: str


@dataclass(frozen=True, slots=True)
class RecordFacts:
    """What one source says of a work and of the one person who made it.

    A plugin sets the fields its holder's record states, in the record's own
    words, and leaves the rest `None`: nothing here is derived, rounded or
    translated. `Arrt` fills only fields the catalogue has empty, so a wrong
    value outlives a right one that comes later, and an unsure one is left out.
    """

    #: When the work was made, as the record prints it: "1889", "c. 1665", "1884–86".
    date: str | None = None
    medium: str | None = None
    #: The work's own size, never its frame's or its mount's.
    dimensions: str | None = None
    #: The holder's paragraph about this work, as HTML (plain text is escaped by
    #: whoever reads it). Kept only with its `credit`.
    description: str | None = None
    credit: TextCredit | None = None
    #: The maker's, and only where the record names one person as the maker: a
    #: workshop's, a follower's or two people's are left out.
    nationality: str | None = None
    born: int | None = None
    died: int | None = None


@dataclass(frozen=True, slots=True)
class FactLookup:
    """What was last asked, on behalf of one work or one artist, to fill its empty facts.

    Kept so that what no source knows is not asked every day, and so that a fact
    a person took out stays out: `had` names the fields known to have held a
    value, and one of them found empty was emptied by someone.
    """

    #: The artwork's id or the artist's. Both are minted ids, so neither can be the other's.
    subject_id: str
    looked_at: datetime
    #: The Wikidata item the registry last answered about, and the addresses of the
    #: sources whose museum's record was read; another one is a new question.
    wikidata_qid: str | None = None
    sources: frozenset[str] = frozenset()
    had: frozenset[str] = frozenset()
    #: What was learned through the item, by field, as it was written: Wikidata's
    #: facts, and the words of an article or a museum's page the item records. A
    #: field that still reads the same is the item's word and nobody else's, so it
    #: goes when a person says the item was the wrong one.
    from_item: Mapping[str, str | int] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class Artist:
    """A person a work is attributed to.

    Separate from the work so the physical label can render nationality and
    lifespan without re-parsing a blob, and so two works by the same artist
    agree about them.

    **`name` is what a source called the artist; the two name parts are what a
    label sets them as, and neither is derived from the other.** The e-paper
    label leads with the family name and sets it apart, which needs to know which
    part of the name that is — and no rule over `name` can say. "Titian (Tiziano
    Vecellio)", "van Gogh" and "Frank Lloyd Wright" each break a different
    last-word heuristic, and the heuristic in `library/sources/artic.py` documents its
    own unreliability. So the parts are stored facts, supplied by whoever knows,
    and an artist who has neither is set unstyled under `name` rather than split
    by a guess. Both parts are optional because the corpus holds records that are
    not people at all — a culture, a workshop, an anonymous master.
    """

    id: str
    name: str
    nationality: str | None = None
    born: int | None = None
    died: int | None = None
    lifespan_text: str | None = None
    biography: str | None = None
    family_name: str | None = None
    given_name: str | None = None
    #: The short form of `nationality` the e-paper label sets, when the recorded
    #: one is too long or too discursive for a wall label. Null means the label
    #: uses `nationality` unchanged. A *display* form and not a correction: the
    #: recorded string is the provenance and stays whatever the institution
    #: printed.
    display_nationality: str | None = None
    #: The Wikidata item for this person, as the bare QID (`Q160149`), and who set
    #: it (`data-model.md` § Artwork, Registry identity).
    wikidata_qid: str | None = None
    wikidata_qid_set_by: IdentitySetBy | None = None


@dataclass(frozen=True, slots=True)
class Artwork:
    """The canonical record of a work.

    `id` is a stable internal identity and is never derived from a source URL:
    a museum reorganising its site must not break a work's identity, and the
    same painting held by two institutions must not become two records.

    `date_created` is free text on purpose. Sources give "1931", "c. 1650",
    and "1888-89"; normalising those to a date type would destroy the
    distinction between a known year and an estimated one.

    **`description` and `commentary` are different texts and neither substitutes
    for the other.** `description` is the holding institution's own paragraph,
    arriving with the record at whatever length it was written; `commentary` is a
    line meant to be read on a wall label at standing distance. Rendering the
    first where the second belongs would put several hundred words on a 6-inch
    panel, so a label that wanted a sentence had to have one written for it.
    """

    id: str
    title: str
    created_at: datetime
    status: ArtworkStatus = ArtworkStatus.ACCEPTED
    artist_id: str | None = None
    date_created: str | None = None
    medium: str | None = None
    dimensions: str | None = None
    description: str | None = None
    rights: str | None = None
    accepted_at: datetime | None = None
    commentary: str | None = None
    #: The Wikidata item for this work, as the bare QID, and who set it. Matched
    #: only through the holding museum's own identifier, never a title
    #: (`data-model.md` § Artwork, Registry identity).
    wikidata_qid: str | None = None
    wikidata_qid_set_by: IdentitySetBy | None = None
    #: Whose words `description` is. Null for one recorded before it was kept,
    #: and for one a person typed.
    description_credit: TextCredit | None = None


@dataclass(frozen=True, slots=True)
class WorkFacet:
    """What a work *is*, in the same typed vocabulary the curator's taste is expressed in.

    Many per work, unique on (`artwork_id`, `kind`, `value`): a work is Baroque
    once. The uniqueness is not decoration — the facet counts a curator reads off
    the collection are a plain `COUNT(*)` per value, and a second Baroque row on
    one work would inflate every one of them.

    **The `artist` facet is not stored.** It is read from the work's artist
    (`sqlite.py` `_FACETS`): one per attributed work, `sourced`, from the
    catalogue, so it cannot drift from `Artwork.artist_id`. Writes refuse it.

    **`era` sits BESIDE `Artwork.date_created`, never over it.** `date_created` is
    free text — "1931", "c. 1650", "1888-89" — because normalising would destroy
    the distinction between a known year and an estimated one, and that decision
    stands. An era facet is an additional, coarser, *lossy* reading of the same
    fact, kept here where its derivation is recorded: the free text stays the
    evidence and the facet is only the index. A surface showing "Late 19th c."
    must still be able to show "1888-89".
    """

    id: str
    artwork_id: str
    kind: VocabularyKind
    value: str
    derivation: FacetDerivation
    created_at: datetime
    #: For `SOURCED`, which field of which provider — e.g. `artic:classification_title`.
    #: For `INFERRED`, the model id. Null where nobody recorded it, which is
    #: honest rather than tidy.
    source_note: str | None = None
    #: The Wikidata item the value names, where one does: the Topic page this
    #: value opens. Null for a value nobody tied to an item, which an inferred
    #: facet usually is. The label beside it is `value`, as the registry wrote it
    #: when the row was recorded.
    value_qid: str | None = None


@dataclass(frozen=True, slots=True)
class Source:
    """A place a work can be obtained from.

    Many per work, deliberately. A work held by several institutions keeps
    working when one of them reorganises its site, which is what makes
    re-acquisition from scratch a real promise rather than a hope. The URL is an
    attribute of the attempt and never an identity.
    """

    id: str
    artwork_id: str
    url: str
    provider: str
    source_class: SourceClass
    acquisition_method: AcquisitionMethod
    rights_status: RightsStatus
    is_primary: bool = False
    confidence: float | None = None
    selection_rationale: str | None = None
    last_fetch_status: FetchStatus | None = None
    last_fetched_at: datetime | None = None
    #: What that fetch said, finer than `last_fetch_status` (`FetchOutcome`).
    #: Null for a fetch recorded before outcomes were, and for one whose outcome
    #: this release does not know: both read as the coarse status alone.
    last_fetch_outcome: FetchOutcome | None = None


@dataclass(frozen=True, slots=True)
class Original:
    """The acquired master image — one per work.

    Upstream and expensive: this is the half of the art tree that a sync carries
    and that nothing regenerates. `content_hash` identifies the bytes, which is
    what lets a rendition tell whether the image it was made from is still the
    image the work has.
    """

    id: str
    artwork_id: str
    source_id: str
    relative_path: str
    width: int
    height: int
    byte_size: int
    content_hash: str
    #: How the fetch that produced *these bytes* ended — `OK` or `PARTIAL_TILES`.
    #: A fact about a past event, not a verdict about a deployment, which is why
    #: it is stored where the quality verdict deliberately is not.
    #:
    #: It cannot be read off `Source.last_fetch_status` instead: that column holds
    #: the source's *most recent* attempt, and one failed re-fetch overwrites it to
    #: `FAILED` while the held original — protected by staging — is still the
    #: complete image from before. A caller comparing against it would read "held
    #: quality: failed", conclude anything is an improvement, and let a partial
    #: overwrite a complete master.
    #:
    #: `None` means the row was written before this field existed. Callers
    #: comparing quality must treat that as complete: the rows cannot be told
    #: apart, and the permissive reading loses images for exactly the oldest ones.
    #: `FAILED` is unreachable here — a failed fetch produces no bytes to record.
    fetch_status: FetchStatus | None = None


@dataclass(frozen=True, slots=True)
class ReplacedOriginal:
    """The image a work held before the one it holds now: one a work, kept so a replacement can be undone.

    Only a complete image is kept; one with missing tiles is replaced for good.
    The next replacement drops this one, row and file, and keeps its own. Going
    back exchanges the two (`CatalogueService.exchange_original`), so what was
    gone back from is kept in turn. The columns are `Original`'s, about the
    bytes at `relative_path`, which is never the held Original's path.
    """

    artwork_id: str
    source_id: str
    relative_path: str
    width: int
    height: int
    byte_size: int
    content_hash: str
    fetch_status: FetchStatus | None
    replaced_at: datetime


@dataclass(frozen=True, slots=True)
class QueuedAcquisition:
    """The acquisition queue's memory of one work it has started on and not finished.

    A row exists from the queue's first attempt at a work, or a Retry of it, until
    the work is fetched and prepared; then it is deleted. So a work holding no
    original and no row is simply waiting its first turn, and a work holding an
    original *and* a row was fetched and still owes a preparation — which is what
    lets a preparation that failed, or a process that died between the fetch and
    the preparation, be finished without fetching again.

    What is in flight, and why the queue is paused, are deliberately not here:
    both are facts about this process, and a restart re-derives them by trying.
    """

    artwork_id: str
    #: Attempts that failed in a row since the last success or Retry, under the
    #: retry rule of the last one: a failure under another rule than the one
    #: before starts it again at one (`AcquisitionQueue._record_failure`). The
    #: retry schedule and "gave up" are read from it, so neither is a second
    #: field that could disagree with it.
    failures: int = 0
    #: When the work may next be tried. None means now (no failure yet, or a
    #: Retry) or never (the queue gave up); `failures` says which.
    next_try_at: datetime | None = None
    #: Why the last attempt failed, in the words acquisition or preparation gave.
    detail: str | None = None
    #: The source the next fetch must use, when someone named one. Cleared once a
    #: fetch from it has been made.
    source_id: str | None = None
    #: What the last failed fetch said (`FetchOutcome`), which decides when the
    #: work is tried again (`queue.RETRY_RULES`). Null for a failure that was no
    #: fetch's (no source, a preparation that refused, an unexpected error), for
    #: one recorded before outcomes were, and for one this release does not know:
    #: each is tried on the schedule, as every failure was before.
    outcome: FetchOutcome | None = None
    #: The source plugin that answered it, by its name, when one did: with
    #: `outcome`, what Activity › Queue groups the work's failure under.
    plugin: str | None = None
    #: The work's Wikidata item when an outcome settled it (`none_held`,
    #: `link_gone`); the work is tried again once its item is another. Null for
    #: a work with no item, which stays settled until Retry.
    settled_qid: str | None = None
    #: When the last failure was recorded, the one the queue gave up on
    #: included. Null for a work that has not failed since its last Retry, and
    #: for a failure recorded before this was (not recorded, never guessed).
    failed_at: datetime | None = None
    #: What kind of failure the last one was (`FailureKind`), when it was one
    #: the schedule retries: what Activity › Queue groups it under, beside its
    #: plugin. Null for a failure whose outcome is classified (its outcome
    #: groups it), and for one recorded before kinds were, which groups by its
    #: own words. Never read by a retry rule.
    failure_kind: FailureKind | None = None
    #: Whether the fetch from `source_id` may replace the held image only with a
    #: whole and bigger one: it was asked for as a better scan. Cleared with
    #: `source_id`, once that fetch has been made.
    better_only: bool = False


@dataclass(frozen=True, slots=True)
class Rendition:
    """A derived output, regenerated rather than transported.

    Target geometry is columns rather than a filename suffix. The 2024 design
    encoded it as `_w648_h480` in the name, which is why the recovered catalogue
    points at a panel that no longer exists — and a suffix cannot be queried, so
    "which renditions exist for this geometry" had no answer at all.
    """

    id: str
    artwork_id: str
    kind: RenditionKind
    target_width: int
    target_height: int
    relative_path: str
    source_content_hash: str
    generated_at: datetime
    #: The SHA-256 of the file's bytes, which is the render's identity once it is
    #: served: a Player fetches `/media/sha256-<hex>` and checks what arrives
    #: against it. None for a render recorded before this was, until it is next
    #: needed and hashed then.
    content_sha256: str | None = None
    #: The file's size, recorded with the hash so a manifest can state it.
    byte_size: int | None = None
    #: The rule a presentation master was made by (`master.MASTER_RULE`). A
    #: master made by another rule is made again. None for a thumbnail.
    layout: str | None = None


def is_current(rendition: Rendition, original: Original | None) -> bool:
    """Whether a derived output still stands for the image the work holds.

    **The one place this question is answered.** It decides what a review card
    badges, what a thumbnail is made from, and whether a work reaches the wall
    or is excluded as `STALE_RENDITION` — three surfaces that must not be able
    to disagree. They did: the rule was written twice, once here in substance
    and once inline in the manifest builder, so a change to what "current" means
    would have landed in one and left the other deciding manifest membership by
    the old rule. The grid would badge a work green while the wall silently
    dropped it, which is exactly the shortfall the exclusion report exists to
    make visible, arriving by the one path that did not consult the shared rule.

    A work holding no original at all has nothing that could vouch for any
    rendition, so none of them may be served on the strength of having once been
    generated. That is not the same as a mismatch and it is deliberately not
    reported differently — in both cases the render cannot be trusted to be a
    picture of what the work now holds.

    Derived on every read rather than stored, so it cannot drift from the
    original it is a statement about.
    """
    if original is None:
        return False
    return rendition.source_content_hash == original.content_hash


@dataclass(frozen=True, slots=True)
class MatColor:
    """A mat colour chosen for a work, and how it was chosen.

    Superseded choices are retained rather than overwritten: mat quality is this
    product's subjective quality bar, so "the new model picked a worse colour"
    has to be both answerable and reversible.
    """

    id: str
    artwork_id: str
    hex_rgb: str
    method: MatMethod
    chosen_at: datetime
    is_current: bool = True
    lab_l: float | None = None
    lab_a: float | None = None
    lab_b: float | None = None
    reason: str | None = None
    model_id: str | None = None


@dataclass(frozen=True, slots=True)
class ThemeMembership:
    """One work's place in one theme.

    An explicit join rather than an implicit set, so that order can be curated.
    A null `position` means the curator has expressed no order for this entry.
    """

    theme_id: str
    artwork_id: str
    added_at: datetime
    position: int | None = None
    #: The group Ask put the work in, for a theme that keeps itself in order by
    #: school or subject; None where it placed none. Ask's judgement for this
    #: theme alone, never a fact about the work, so it is held here and not
    #: among the work's facets.
    placed_in: str | None = None


class ArrangedBy(StrEnum):
    """What a theme that keeps itself in order is ordered by (`programming/arranging.py`)."""

    YEAR = "year"
    SCHOOL = "school"
    SUBJECT = "subject"


@dataclass(frozen=True, slots=True)
class Theme:
    """A curator's grouping of works, and the unit a wall rotates through.

    **Global, and hung rather than activated.** This record carries no
    `is_active` boolean, which could only ever mean "active on
    the one television" — the single-wall assumption written into the noun. What
    is hanging where is `ThemeAssignment`'s to say, so two walls may hang the
    same theme with nothing duplicated.

    **A theme has an order and is never shuffled, and sets no pace.** Like a
    playlist, it is played: whether the works come shuffled and how long each
    stays up are settings of the wall that plays it (`Wall.shuffle`,
    `Wall.rotation_interval_seconds`; the owner's ruling 2 of 2026-10-11,
    `ia-proposal.md`).
    """

    id: str
    name: str
    created_at: datetime
    description: str | None = None
    #: Whether works the Library accepts join this theme. At most one theme
    #: carries it. Read from the store and written only by marking a theme the
    #: default, never by saving a theme, so a rename built from a stale copy
    #: cannot move or clear it.
    is_default: bool = False
    #: A selection: the works a curator hung on one wall by choosing them, stored
    #: as a theme so the feed and readiness work unchanged. Left
    #: off the Themes index and every theme picker, because the curator never
    #: made it as a theme and would not recognise it in a list of theirs. Set
    #: when the theme is made and never changed.
    hidden: bool = False
    #: What the theme keeps itself in order by, or None for one in the order a
    #: curator gave it. While it is set, positions are worked out from the works'
    #: facts whenever one changes, and nobody moves a work by hand.
    arranged_by: ArrangedBy | None = None
    #: Whether every work accepted from now on joins, as it joins the default
    #: theme: an arrangement of the whole collection goes on holding it.
    holds_all: bool = False
    #: The member work that stands for the theme, or None. Cleared when that
    #: work leaves the theme or is archived.
    cover_work_id: str | None = None


@dataclass(frozen=True, slots=True)
class Client:
    """An installed Player, known to the server by a name and one credential.

    `clients.md` § The model. A client drives any number of walls, each on one of
    its outputs, and learns which from the server; the host is configured with
    the server's address and this client's token and nothing else.

    **Nothing about the device**, for the reason the `Wall` record gives: no
    address, no geometry, no model. What outputs a client has, and whether each
    is connected, is what the client *reports* in its heartbeat, a file beside
    the wall heartbeats rather than a column here.
    """

    id: str
    #: The curator's word for the host ("The Pi in the hall"). Unique, because
    #: every confirmation about a client names it.
    name: str
    created_at: datetime
    #: The SHA-256 hex digest of the client's token, never the token. None until
    #: one is issued, and such a client is admitted nowhere.
    token_verifier: str | None = None
    #: When the current token was issued, so a curator can tell which host still
    #: holds the old one after a rotation.
    token_issued_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class Display:
    """One physical screen a wall can be shown on, keyed by who the device says it is.

    `feeds-and-players.md` § Displays are configured, never discovered. A wall
    names a display, and the display names the client that drives it, so a Frame
    moved from one client to another moves no wall: the new client reports the
    same `identity`, and the record's client changes.

    **Nothing about the device beyond what it is and where it is plugged in**, for
    the reason the `Wall` record gives: no address, no geometry, no model. The
    Frame's network address stays on the client's host (ruling 9).
    """

    id: str
    #: Who the display is. A Frame's device id as its client read it from the set
    #: (`device.duid`, a `uuid:...` string); for an output with no identity a
    #: client can read, such as an HDMI connector, `{client_id}/{output}`. One per
    #: display: the store refuses a second display with the same identity.
    identity: str
    #: The client that last reported this display, and so drives it. None while no
    #: client does: another device has since been reported on the output it was
    #: on. Together with `output`, unique among displays that have a client.
    client_id: str | None
    #: The client's name for the output the display is on (`frame`, `hdmi-a-1`).
    output: str
    #: `frame` or `framebuffer`, as the client reported it; None until it has —
    #: a display a curator placed a wall on before its client first ran. A
    #: category, not a measurement, so Walls and Settings can say what the
    #: display is without asking the client.
    kind: str | None
    #: When the server first recorded it.
    first_seen: datetime


@dataclass(frozen=True, slots=True)
class LabelOutput:
    """A surface that captions a wall rather than showing one: today an e-paper panel.

    `labels-and-surfaces.md` § The model. Reported by the client that holds it
    and mapped to a wall here, server-side, so a panel can caption any wall on any
    client. **A label output captions at most one wall**, which is the shape of
    the record rather than a rule anything checks: `wall_id` is one nullable
    column. A wall may have many label outputs.
    """

    id: str
    #: The client that holds the panel. A label output never moves between
    #: clients: it is attached to its host.
    client_id: str
    #: The client's name for it (`epd-0`). Unique per client in the store.
    output: str
    #: The wall it captions, or None while it captions none.
    wall_id: str | None = None


@dataclass(frozen=True, slots=True)
class Wall:
    """A place where art hangs, and which display shows it.

    **Few fields, and the shortness is the design.** A wall is an identity, a
    name, and its display: the server's record of the screen it is shown on.
    It is not a device. Geometry, network address, panel model, TV content ids,
    upload state, reachability and last-heartbeat are all per-device runtime
    state and are permanently forbidden here — they belong to the client, which
    reports what it can drive in its own heartbeat.

    **The display is the one fact about the screen the catalogue holds**, by the
    owner's rulings of 2026-10-02 (`clients.md`) and 2026-10-08
    (`feeds-and-players.md` ruling 1): the server has to tell a client its walls,
    and a display record keyed by the device's own identity lets a curator place
    a wall on a screen without the device's geometry or address entering the
    catalogue, and keeps the wall there when the screen moves to another client.

    That this record lives in the catalogue at all is a ruling against
    `data-model.md`'s "per-device runtime state never lives in the catalogue"
    rather than an oversight: a wall is a *place* and its name is a *curatorial*
    fact, and assigning a theme to it is a curatorial act, which is precisely why
    it cannot live on the display side where the curator cannot reach it.
    Replace the television and the wall persists, keeps its name and keeps its
    theme — where a design keying assignment on a device would lose the curation
    along with the device.
    """

    id: str
    name: str
    created_at: datetime
    #: The display this wall is shown on, or None while it has none — an
    #: ordinary state, like a wall with nothing hanging. At most one wall per
    #: display, which the store enforces.
    display_id: str | None = None
    #: How the wall's Player draws the mat (`none`, `proportional`, `full`;
    #: `feeds-and-players.md` § Mat modes), or None when the curator has not
    #: chosen, and the Player uses its own default. A curatorial choice about
    #: the room, not a fact about its screen: the width stays the Player's.
    mat_mode: str | None = None
    #: How long each work stays up on this wall, or None for the deployment
    #: default. The wall's rather than the theme's (ruling 2 of 2026-10-11), and
    #: so kept when a different theme is hung or the wall is cleared.
    rotation_interval_seconds: int | None = None
    #: Whether this wall plays its theme shuffled, or None for the deployment
    #: default. None is "inherit", never "off": a theme's own order is what
    #: `False` plays.
    shuffle: bool | None = None
    #: The tallest shape this wall shows, as width over height, or None for no
    #: limit. The curator's choice for the room, set by hand: a work narrower
    #: than this is left off this wall's feed, by name.
    min_aspect_ratio: float | None = None
    #: The widest shape this wall shows, as width over height, or None for no
    #: limit. A portrait wall showing "nothing wider than 1:1" holds 1.0 here.
    max_aspect_ratio: float | None = None
    #: The wall's dark hours, each `HH:MM` in the household's local time
    #: (`TIME_ZONE`), or both None for a wall lit all day. Both or neither, and
    #: never equal; a start after its end crosses midnight. The curator's choice
    #: for the room, like its pace: its feed leaves each night's span with no
    #: slot (`programming/schedule.py`, `DarkHours`).
    dark_from: str | None = None
    dark_until: str | None = None


@dataclass(frozen=True, slots=True)
class ThemeAssignment:
    """What is hanging on one wall — the act the interface calls *hanging*.

    **`wall_id` alone is the primary key, which is what makes "one theme per
    wall" structural.** The predecessor needed a partial unique index over
    `Theme.is_active` plus a reconciliation pass to approximate it, and this
    product has already been bitten once by reading that arrangement as an
    absolute it never enforced. Nothing here has to claim anything: a second
    theme on a wall is not a violation to detect, it is a row that cannot be
    inserted.

    **A wall with no row hangs nothing, and that is an ordinary state** — an
    empty catalogue, or a curator who took everything down.
    """

    wall_id: str
    theme_id: str
    assigned_at: datetime


@dataclass(frozen=True, slots=True)
class AskedWork:
    """The work a curator last asked for by name on a wall (*Show now*).

    A dark wall opens on it though the theme does not hold it, and the wall's
    feed cannot say so: it names a work taken out of the theme while the theme
    hung nowhere in the same way, and that one must not open the wall. So the
    asking is a record of its own, one a wall. By itself it says nothing about
    what the wall shows: it is read against the feed, and counts only for a work
    the feed still has to come (`FeedPublisher._asked_for`), so it needs no
    clearing once shown. `work_id` is an opaque reference, as everywhere
    Programming names a work.
    """

    wall_id: str
    work_id: str


@dataclass(frozen=True, slots=True)
class Showing:
    """One stretch of a wall showing one work, as its Player reported it.

    Programming's, kept from each heartbeat that says `showing_art` with a work
    the wall's feed carries. A wall shows one thing at a time, so `(wall_id,
    started_at)` identifies it. A work shown, taken down and shown again is two
    showings. **Neither id is a foreign key**: a wall removed keeps the fact that
    a work was shown on it, and `work_id` is an opaque reference, as everywhere
    Programming names a work.
    """

    wall_id: str
    work_id: str
    #: When the screen began showing the work: the controller's `since`, or the
    #: first report naming it from a Player that does not send one.
    started_at: datetime
    #: The latest report still naming it. How far the showing is known to have
    #: run while it has no end.
    last_seen_at: datetime
    #: When the wall reported something else, and null until it does: a wall
    #: still showing it, or one that has stopped reporting.
    ended_at: datetime | None = None


@dataclass(frozen=True, slots=True)
class WallHangings:
    """How often one wall has shown one work, and when it first and last did: a wall's `Showing`s of it, counted."""

    #: As a `Showing` names it: the wall may have been removed since.
    wall_id: str
    times: int
    first_at: datetime
    last_at: datetime


class SceneStatus(StrEnum):
    """Where a scene is in its life. Stored, except that a live preview whose end has passed is ended (`Scene.status_at`)."""

    #: Being assembled: its pins stage their works on their walls, and nothing is shown because of it.
    DRAFT = "draft"
    #: Applied: each pinned wall shows its pin over the schedule.
    LIVE = "live"
    #: Released, replaced, or a preview run out. Kept so History can say when.
    ENDED = "ended"


class SceneLifetime(StrEnum):
    """How long an applied scene stays (`player-contract.md` § Scenes). Keep is not built (`data-model.md` § Scene)."""

    #: Until `until`, then each wall returns to its schedule on its own.
    PREVIEW = "preview"
    #: Until released.
    HOLD = "hold"


class SceneEnding(StrEnum):
    """How a live scene ended: the words History keeps, and the journal event each is said under."""

    #: Ended by hand.
    RELEASED = "released"
    #: Ended because another scene was applied.
    REPLACED = "replaced"
    #: A preview whose `until` passed. Each Player returned to its schedule on its own.
    RAN_OUT = "ran_out"

    @property
    def event(self) -> str:
        """The journal event this ending is said under."""
        return {"released": "scene.released", "replaced": "scene.replaced", "ran_out": "scene.expired"}[self.value]


@dataclass(frozen=True, slots=True)
class Scene:
    """One override spanning walls: a work per wall, shown together over each wall's schedule.

    Programming's own. Which walls and which works are its pins (`ScenePin`),
    not columns here, so a scene spans as many walls as the household has.
    **Whether a wall reached it is not stored**: that is the wall's heartbeat,
    read each time, because per-device runtime state never lives here.
    """

    id: str
    status: SceneStatus
    created_at: datetime
    #: Chosen at Apply; null on a draft.
    lifetime: SceneLifetime | None = None
    #: When it was applied; null on a draft.
    starts_at: datetime | None = None
    #: When a preview runs out; null on a draft and on a hold.
    until: datetime | None = None
    #: When it was released or replaced, or the `until` a preview ran out at.
    ended_at: datetime | None = None

    def status_at(self, now: datetime) -> SceneStatus:
        """The status as of `now`: a live preview whose `until` has passed is ended, stored or not.

        The Player returns to its schedule at `until` on its own, so the server
        keeps no timer to match it, and asks this instead.
        """
        if self.status is SceneStatus.LIVE and self.until is not None and self.until <= now:
            return SceneStatus.ENDED
        return self.status


@dataclass(frozen=True, slots=True)
class ScenePin:
    """One wall's work in a scene. A wall appears at most once in a scene.

    Neither id is a foreign key outside Programming: `work_id` is an opaque
    reference to a Library work, as everywhere Programming names one.
    """

    scene_id: str
    wall_id: str
    work_id: str


@dataclass(frozen=True, slots=True)
class WorkExclusion:
    """A work the curator said not to show again on any wall: *Not this one again*, from every wall.

    Programming's, not the Library's: the work stays held, in its themes, and
    every manifest leaves it out until the row is removed. **It is not Archive**,
    which takes the work out of the Library, because the curator who says "not
    this one again" has changed what the walls show and nothing else.
    `artwork_id` is an opaque reference, as everywhere Programming names a work.
    """

    artwork_id: str
    excluded_at: datetime


class EventKind(StrEnum):
    """What happened, in the history a curator reads. The values are what a filter names.

    Each is an act a curator or a Get performed. A work's image or mat changing
    is not here: those are the Library's announcements to Programming
    (`library/events.py`), which is a different audience.
    """

    #: A Get began: an Ask, a Get chosen from the registry, or a look-again.
    GET_STARTED = "get.started"
    #: A Get ended, however it ended. Which way is in the event's detail.
    GET_FINISHED = "get.finished"
    #: A candidate was accepted, and became a work in the Library.
    ACCEPTED = "work.accepted"
    #: A candidate was turned down.
    REJECTED = "work.rejected"
    ARCHIVED = "work.archived"
    RESTORED = "work.restored"
    #: Something was hung on a wall: a theme, or a selection of works.
    HUNG = "wall.hung"
    #: *Not this one again*, from this theme: the work left the theme hanging on a wall.
    LEFT_THEME = "work.left_theme"
    #: *Not this one again*, from every wall.
    EXCLUDED = "work.excluded"
    #: The undo of the above: the work may go on a wall again.
    ALLOWED = "work.allowed"
    #: A scene was applied: one line per wall it pins, naming that wall's work.
    SCENE_APPLIED = "scene.applied"
    #: A scene ended on a wall: released, replaced by another, or a preview run out. Which, in the detail.
    SCENE_ENDED = "scene.ended"


@dataclass(frozen=True, slots=True)
class HistoryEvent:
    """One act, as the history records it: what, when, and what it was about.

    **Every reference is opaque.** A work, a run, a wall or a theme named here
    may since have been archived, deleted or renamed, and the event still reads,
    because what a curator needs to recognise it (a title, a theme's name, how a
    Get ended) is copied into `detail` when the act happens. Walls and themes
    are Programming's, and the Library holds their ids the way Programming
    holds work ids: as references that may fail to resolve.
    """

    id: str
    kind: EventKind
    occurred_at: datetime
    work_id: str | None = None
    run_id: str | None = None
    wall_id: str | None = None
    theme_id: str | None = None
    #: What the act was about, in words that outlive the records it names.
    #: Plain values only, so the row can be written as JSON.
    detail: dict[str, Any] | None = None


@dataclass(frozen=True, slots=True)
class EventPage:
    """One page of history, newest first, and how many events the filter holds."""

    events: Sequence[HistoryEvent]
    total: int


@dataclass(frozen=True, slots=True)
class ArtworkPage:
    """One page of works plus the size of the set it was drawn from.

    `total` is what lets a caller say "showing 20 of 84" instead of silently
    handing back a short list.
    """

    artworks: Sequence[Artwork]
    total: int


@dataclass(frozen=True, slots=True)
class BackupReading(observations.Observation):
    """When the catalogue was last backed up, stated as an observation.

    An `Observation`, whose `absent` and `problem` are different answers, as
    they are for the heartbeat: nothing has ever run is the normal state of a
    deployment whose backup is not yet scheduled, and a receipt that will not
    parse is a fault. Its `contents` are handed through untouched past
    `completed_at`: where the copy went, and how large it was, are the job's to
    record and the panel's to show.
    """

    @property
    def completed_at(self) -> datetime | None:
        """When the backup finished, the instant the reading is aged from; None when there is nothing to age."""
        return self.at

    def describe(self) -> str:
        """One sentence stating what was observed, never a verdict about it.

        There is deliberately no threshold in here. "Six days" is alarming for a
        nightly job and unremarkable for a destination that is usually asleep,
        and the panel does not know which this deployment is — so it reports the
        age and the reader decides, exactly as it does for the heartbeat.
        """
        # A receipt read without a problem always has an age (`observations.observe`),
        # so the problem is asked first and a missing age is the absent receipt.
        if self.problem is not None:
            return f"The backup record at {self.path} could not be read: {self.problem}"
        if self.age_seconds is None:
            return f"No backup has been recorded at {self.path}; nothing has written one yet."
        return f"The Library was last backed up {observations.ago(self.age_seconds)}."


@dataclass(frozen=True, slots=True)
class WorkNote:
    """The person's private note on a work: their own diary line.

    A record of its own, never a field of `Artwork`. Labels, feeds, model
    prompts and assistant answers are all built from `Artwork`, so a note that
    is not on it cannot reach them by being carried along.
    """

    text: str
    updated_at: datetime
