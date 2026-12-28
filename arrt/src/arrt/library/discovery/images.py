"""The seam phase 2 reaches a provider through, and the types that cross it.

Phase 2 turns each work phase 1 named into image *instances* — where the picture
can actually be got, how big it is, and whether it is genuinely that work. Doing
that means calling a museum's API over the network. **None of that is in this
module.** What is here is the narrow interface those calls are reached through, so
everything above — driving a run, ranking instances, caching previews, deciding a
work is unresolved — is buildable and testable without a network.

The seam is the same shape as phase 1's for the same reason: the provider is
replaceable. `provider` is an open vocabulary in the data model precisely because
one museum is the first of many, and a second one is an implementation of this
protocol rather than a change to anything that consumes it.

**A provider reports what it found; it never decides whether it is right.** The
judgement — is this genuinely the work that was asked for — is made above the
seam, from the title and artist a provider reports, and deliberately not from
whatever relevance number the provider offers. That is not a stylistic
preference: the Art Institute's own score was measured non-comparable between
queries and non-zero for a collection it does not hold, so ranking by it attaches
a real painting by a real artist to a request for something else with no signal
that anything went wrong (`artic-api-findings.md`). One judgement, above the
seam, is also what stops two providers from disagreeing about what "confident"
means.

**Phase 2 over a museum API spends nothing**, which is why nothing here carries a
cost the way phase 1's seam does. The comparison that establishes confidence is
local and deterministic, and the APIs are open. A provider that did charge would
need spend to travel back across this seam, and that is a change to make when one
arrives rather than scaffolding for one that has not.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import timedelta
from email.utils import parsedate_to_datetime
from typing import Final, Protocol, runtime_checkable

from arrt import clock as ambient
from arrt.defaults import DEFAULT_PREVIEW_MAX_BYTES
from arrt.library.registry import ItemId
from arrt.persistence.records import AcquisitionMethod, RecordFacts, RightsStatus, SourceClass

#: Re-exported from `arrt.defaults`, where they are declared: importing them from here gives the same object.
__all__ = ["DEFAULT_PREVIEW_MAX_BYTES"]

#: The longest a `Retry-After` is read as asking: one that asks for more is asking to be
#: left alone, and a number past what a date can hold must not raise.
_LONGEST_WAIT: Final[timedelta] = timedelta(days=30)


@dataclass(frozen=True, slots=True)
class ImageQuery:
    """The work an instance is wanted for, as phase 1 named it.

    Carries the proposed title and artist rather than a `CandidateWork`, for the
    same reason `ProposedWork` is not a candidate row: a provider has no business
    with ids, run references or verdicts, and keeping the row on this side of the
    seam is what stops a provider implementation from being able to write one.
    """

    title: str
    artist: str | None = None
    #: The Wikidata item the work was asked for by, when the curator chose it
    #: from the registry. A source that can look a work up by item uses it; one
    #: that cannot ignores it and searches by title as before.
    qid: ItemId | None = None
    #: Pages the run's web search read, in its order (interface 1.1). They are
    #: about the run's intent, not this one work: a search for "Peter Stephens's
    #: paintings" cites his gallery's artist page, and a finder that recognises
    #: such a page looks for this work on it. Each was a public http(s) address
    #: when Arrt checked it, which is the only check made: what a page says is
    #: outside text, written by whoever controls it, and a finder reads only
    #: pages of a shape it recognises. Empty for a Get, and for a run with no
    #: search.
    pages: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class FoundImage:
    """One image instance a provider found, in the provider's own terms.

    **`title` and `artist` are what the provider calls this thing**, and they are
    the evidence confidence is judged from — not decoration, and not the same
    strings as the query. **`url` can be evidence too**: when it is, exactly, a
    page the work's Wikidata item records, the title comparison is settled by
    that, and the artist is still compared (`phase_two.py`). A provider that returned only a URL would leave nothing
    to check the identity against, which is the failure mode the whole
    near-match problem lives in.

    Dimensions are the *master's*, not the preview's. They are what the rendered
    size on the wall is computed from, so a provider that reports a preview's
    dimensions here would put every instance below the floor.

    **`culture` is the people a makerless record attributes the work to**
    (interface 1.10), as the holder writes it in the maker's place: "Moche" for a
    vessel no named person made. It is kept apart from `artist` because the
    identity check reads `artist` as a person's name, and a culture there would
    refuse "Moche culture" against "Moche". A provider sets it only when the
    record names no person; phase 2 accepts an asked artist keyed equal to it.

    **`from_registry` says the title and artist are the registry item's, not a
    holder's record** (interface 1.10). A provider that finds a file through the
    work's Wikidata item, as Commons does, reports the item's label and creator,
    so the identity check compared the request with Wikidata and no museum
    record; the rationale says so rather than "the museum holds this as".

    **`facts` is what the same record says of the work beyond its name**
    (interface 1.11): its date, medium, size, description and its maker's years.
    Carried because the finder has just read the record, so a work accepted on
    this image is labelled without asking the holder again. It is evidence of
    nothing: phase 2 does not read it. `None` for a finder that reads no record,
    or was written before 1.11.
    """

    url: str
    provider: str
    source_class: SourceClass
    acquisition_method: AcquisitionMethod
    title: str
    artist: str | None = None
    preview_url: str | None = None
    estimated_width: int | None = None
    estimated_height: int | None = None
    rights_status: RightsStatus | None = None
    culture: str | None = None
    from_registry: bool = False
    facts: RecordFacts | None = None


@dataclass(frozen=True, slots=True)
class FoundPage:
    """A page about the work that a finder found and does not read itself.

    Not an image: nothing here says the page shows one, how large, or under what
    title, so phase 2 has nothing to judge, and a page is never an instance. Arrt
    offers it to the installed plugins' readers instead, and records one that
    none of them claims as a sighting, evidence of a holder no plugin here reads
    yet (`source-plugins.md` § Sightings). A finder that knows a page only by its
    address, as the Wikidata finder knows MoMA's from an identifier, answers with
    this rather than a `FoundImage` with nothing in it.
    """

    url: str

    def __post_init__(self) -> None:
        # Only an address a reader could be given. The registry checks its own,
        # and this is the check a finder outside this repository gets.
        if not isinstance(self.url, str) or not self.url.startswith(("https://", "http://")):
            raise ValueError(f"A found page is an http(s) URL, not {self.url!r}.")


class ImageSearchFailure(Exception):
    """A provider could not be asked, or could not be understood.

    Distinct from "asked, and there was nothing there": finding no instance is an
    ordinary and reportable outcome that makes a work `unresolved`, while a
    provider being unreachable says nothing about whether the work exists. A run
    that recorded the second as the first would tell a curator their painting is
    not in the collection because a server was briefly down.

    `retry_after` is how long the provider asked to be left alone, where it said
    (source interface 1.12): a `Retry-After`, read by `retry_after`. A search made again
    by itself waits at least so long.
    """

    #: On the class too: a plugin's own kind of this need not call this one's initializer.
    retry_after: timedelta | None = None

    def __init__(self, *said: object, retry_after: timedelta | None = None) -> None:
        super().__init__(*said)
        self.retry_after = retry_after


def asked_to_wait(failure: ImageSearchFailure) -> timedelta | None:
    """How long the provider asked to be left alone, or None where the plugin set something that is no length of time.

    A plugin may set anything, so an absurd wait is cut short as `retry_after` cuts one.
    """
    wait = failure.retry_after
    return min(wait, _LONGEST_WAIT) if isinstance(wait, timedelta) and wait > timedelta(0) else None


def retry_after(header: str | None) -> timedelta | None:
    """How long a `Retry-After` header asks its reader to wait, or `None` where it asks nothing that can be read.

    Both of the header's forms are read, a number of seconds and a date, and a wait that
    is over already is none.
    """
    if header is None:
        return None
    said = header.strip()
    if said.isascii() and said.isdigit():
        wait = timedelta(seconds=min(int(said), int(_LONGEST_WAIT.total_seconds())))
    else:
        try:
            until = parsedate_to_datetime(said)
        except ValueError:
            return None
        wait = min(until - ambient.now(), _LONGEST_WAIT) if until.tzinfo is not None else timedelta(0)
    return wait if wait > timedelta(0) else None


class LinkGone(ImageSearchFailure):
    """The holder said the page is not there (source interface 1.6): an answer, not a failure to ask.

    **A finder raises it when every page the work's registry item links at this
    holder is gone** (a 404 or 410 from each, or the holder's own "no such
    object"), and only then: one gone page beside another that answered is the
    other's answer. **A reader raises it when the page it was given is gone.**
    The holder answered, and what it said is that it no longer has the page, so
    Arrt treats the work as settled for this source until the work's Wikidata
    item changes, where "could not be asked" would have it asked again for ever
    (`source-plugins.md` § Answers).

    **A subclass of `ImageSearchFailure`, so it costs a plugin one word.** Where
    a plugin raised `ImageSearchFailure` for a dead link it raises this, and its
    own `except ImageSearchFailure` still catches it. An Arrt older than 1.6 has
    no such class: a plugin that must load on one takes
    `getattr(arrt.library.sources, "LinkGone", ImageSearchFailure)`, and there
    the dead link reads as "could not be asked", as it always did.
    """


class ImageQueryUnanswerable(Exception):
    """This source cannot look this kind of work up at all.

    A third answer, apart from finding nothing and from not being reachable:
    Commons looks a work up by its Wikidata item, so a work named only by title
    is not a question it can answer. An empty list would say the source looked
    and holds nothing, which nobody observed; a failure would say it was down,
    which it was not.
    """


@runtime_checkable
class Finder(Protocol):
    """Phase 2's providers, as everything above them sees them.

    **No `unavailable_reason` here, deliberately — the asymmetry with phase 1's
    seam is the design.** Phase 1 needs one because it refuses at `start`, before
    a run exists, and has to say why. Phase 2 has a run in hand by the time it
    could refuse, and a deployment with no provider is represented by *having no
    provider* rather than by holding one that declines: the run stays at
    `resolving_images`, and the wording a caller reads comes from whether the
    wiring is there. A refusing stand-in here would be a second way to express
    the same absence, and the two would eventually disagree.

    **A finder that offers only pages says so**, with a class attribute
    `offers_images = False` (a `bool`; a finder without one offers images). Its
    answer says nothing about whether any image of the work exists, so the pool
    never counts it as a source that answered: a work only it answered for waits,
    as when no source can be asked, instead of being recorded as held by nobody.
    An attribute rather than a member of this protocol, so a finder written
    before it needs no change.

    **A finder that reads a holder's page of an artist's works says so with a
    method `list_works(page, artist)`** (interface 1.10), optional for the same
    reason. Arrt asks it only of the plugin whose `claims` takes the page, and
    only for a page a run's search cited that phase 1 named as an artist's page
    at a gallery whose excerpt named no works. It answers the `FoundImage`s the
    page shows for that artist, in the holder's own words, as `find_images`
    answers, or raises `ImageSearchFailure` when the page could not be read.
    Arrt takes at most `LISTED_WORKS_PER_GALLERY` of them, in the page's order,
    and proposes each by its title and artist; phase 2 then searches for it as
    for any proposed work, with the page among the query's `pages`. A finder
    without the method, as every one written for 1.9 is, is never asked.
    """

    @property
    def provider(self) -> str:
        """The name instances from this search are recorded under.

        Here so that wiring which needs to key something by provider can ask the
        provider rather than repeat its name — a second copy of that string is a
        second thing to update when a provider is added, and the wiring is the
        copy nobody would think to check.
        """

    def find_images(self, query: ImageQuery) -> Iterable[FoundImage | FoundPage]:
        """Every instance this provider holds for the work, unjudged and unranked, and any page it found and cannot read.

        Raises `ImageSearchFailure` when the provider could not be asked,
        `LinkGone` when every page the work's item links at it is gone (1.6), and
        `ImageQueryUnanswerable` when it cannot look a work like this one up.
        An empty answer means it looked and holds nothing, and only that.
        """

    def fetch_preview(self, url: str) -> bytes | None:
        """The bytes behind a preview URL, or `None` if they could not be got.

        Returning `None` rather than raising, because a preview that will not
        download is a degraded review card and not a failed resolution: the
        instance is still real, still selectable, and still carries a source-side
        URL. Losing the whole work over a missing thumbnail would be the tail
        wagging the dog.

        **An implementation must bound what it reads.** `url` came out of a
        provider's own response, so its size and its host are both the
        provider's choice (and a redirect, if one were followed, would choose
        the host again), and the bytes are held
        whole in memory before any caller sees them — an unbounded read here is
        an unbounded allocation driven by a foreign service. Enforce the ceiling
        while streaming rather than trusting `Content-Length`, which is that
        same service's claim about itself, and report an over-ceiling body as
        the `None` this signature already has: it is one more preview that did
        not arrive, and no curator could act on the distinction. The interface's
        `read_preview` (1.9) does all of this, with the plugin's host check and
        no redirect followed, and every built-in calls it.
        """


def offers_images(finder: Finder) -> bool:
    """Whether a finder's answer can hold an image, and so whether its answering says anything about one."""
    return getattr(finder, "offers_images", True) is not False
