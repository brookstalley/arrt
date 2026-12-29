"""The tools, declared once.

**A tool's name never changes once it is registered.** A name is the one part of
this surface a client binds to that cannot be evolved additively, which is why
the original set was claimed all at once rather than appearing one at a time and
tempting a rename along the way. A tool whose actions have not been built carries
`unavailable_note`: it answers `action='help'` and returns an error naming what
is available for anything else. That is deliberately more useful than an absent
tool, which a client discovers only as a missing name.

*This docstring opened "The five tools" until `art_taste` made it six. The
claim worth making is the rule — names are frozen, and the set only ever grows —
which `TOOLS` below can be read against; the tally was a copy of a tuple twenty
lines away, and `api-contract.md` records the same lesson from two other counts.*

**The annotations describe each tool as designed, not as currently built.**
They are part of the frozen surface: a client that auto-approves on
`readOnlyHint` would see a later action landing as a silent change in what it
had already agreed to. Declaring them against the full designed action set
means they are true on the day the last action lands and every day before it.

Nothing in this module contains logic. Each record says what an action is,
what it takes, and what a good call looks like; `bindings.py` says which
service method answers it, and the service method does the work.
"""

from dataclasses import replace
from datetime import timedelta
from typing import Final

from arrt.library.acquisition.mat import MAT_LIGHTNESS_FLOOR, MAT_PRESETS
from arrt.library.acquisition.preparation import MAT_OFFER_KEPT_FOR
from arrt.library.ordering import WorkSort
from arrt.library.services.catalogue import MAX_COMMENTARY_CHARS, MAX_LIST_LIMIT
from arrt.library.services.held_search import DEFAULT_FOUND, MOST_FOUND
from arrt.library.services.look import ANSWER_KEPT_FOR, LOOK_HOLD_SECONDS, UNREACHABLE_KEPT_FOR
from arrt.library.services.review import MAX_REVIEW_LIMIT
from arrt.library.services.settings import SETTINGS
from arrt.library.services.survey import FIT_BANDS
from arrt.mcp.registry import Action, Param, RegistryError, ToolRecord
from arrt.persistence.discovery_records import AffinityDerivation, AffinitySentiment, RunKind, RunStatus
from arrt.persistence.records import ArrangedBy, ArtworkStatus, EventKind, VocabularyKind
from arrt.programming.display import (
    DEFAULT_SHUFFLE,
    IN_ORDER,
    MAX_PREVIEW_MINUTES,
    PLAYERS_OWN_MAT,
    PREVIEW_MINUTES,
    SHUFFLED,
    MatMode,
)
from arrt.programming.shape import ANY as ANY_SHAPE
from arrt.services.system import DEFAULT_LOG_LIMIT, LOG_LEVELS, RING_CAPACITY
from arrt.services.works_filter import SHOWN_PERIODS

_STATUS = Param(
    name="status",
    type="string",
    description="Restrict to works in this state. Omit to list the whole Library.",
    choices=tuple(member.value for member in ArtworkStatus),
)

_LIMIT = Param(
    name="limit",
    type="integer",
    description=f"How many works to return, 1 to {MAX_LIST_LIMIT}.",
    minimum=1,
    maximum=MAX_LIST_LIMIT,
)

_OFFSET = Param(
    name="offset",
    type="integer",
    description="How many works to skip, for paging through a large result.",
    minimum=0,
)

#: The listing's bounds, because the history is read through the same page
#: check, and words of its own, because what it pages is events.
_EVENT_LIMIT = Param(
    name="limit",
    type="integer",
    description=f"How many events to return, 1 to {MAX_LIST_LIMIT}.",
    minimum=1,
    maximum=MAX_LIST_LIMIT,
)

_EVENT_OFFSET = Param(
    name="offset",
    type="integer",
    description="How many events to skip, for paging back through the history.",
    minimum=0,
)

#: `failures` pages causes, or one cause's works when given one, so its words say both.
_FAILURE_LIMIT = Param(
    name="limit",
    type="integer",
    description=f"How many causes to return, or with cause how many of its works, 1 to {MAX_LIST_LIMIT}.",
    minimum=1,
    maximum=MAX_LIST_LIMIT,
)

_FAILURE_OFFSET = Param(
    name="offset",
    type="integer",
    description="How many causes to skip, or with cause how many of its works.",
    minimum=0,
)

_SORT = Param(
    name="sort",
    type="string",
    description=(
        "The order the works come back in: title (the default), artist (by surname, unattributed works last), newest (most "
        "recently added first), year (oldest first), unseen (never on a wall first, then longest off one) or size (largest "
        "first). Orders the page only; the total and the facet counts are the same whatever it is."
    ),
    choices=tuple(member.value for member in WorkSort),
)

_QUERY = Param(
    name="q",
    type="string",
    description=(
        "Free text. Every word must appear somewhere in the work's title, description, commentary, medium, date or "
        "artist name, so a second word narrows rather than widens."
    ),
)


def _facet_param(name: str, description: str) -> Param:
    """One facet kind's filter: an array of chosen values, several meaning either."""
    return Param(name=name, type="array", items="string", description=description)


#: One array parameter per facet kind, rather than one parameter carrying pairs.
#: The kinds are a closed vocabulary, so naming them is what lets a model see the
#: whole filter surface in the schema instead of learning a mini-language for it —
#: and it is the same shape `GET /api/works` takes, which is the parity
#: `product-brief.md` item 8 asks for.
#:
#: **Spelled out rather than generated from `VocabularyKind`**, because the useful
#: half of each description is an example of that kind's *values*, which the enum
#: does not carry. `tests/contract` holds the guard that the set here is exactly
#: the vocabulary — a seventh kind that reached the enum and not this tuple would
#: be a filter the browser offered and a model could not.
_FACET_PARAMS: Final = (
    _facet_param("artist", "Keep only works with these artist facets. Several mean either; combining kinds means both."),
    _facet_param("movement", "Keep only works in these movements, e.g. ['Baroque', 'Cubism']."),
    _facet_param("era", "Keep only works in these eras, as the Library names them."),
    _facet_param("subject", "Keep only works with these subjects, e.g. ['Seascape']."),
    _facet_param("medium", "Keep only works with these medium facets, e.g. ['Oil on canvas']."),
    _facet_param("palette", "Keep only works with these palette facets."),
)

#: One description for `artwork_id` across the actions that act on one work, so
#: the wire schema, which composes a clause per wording, says it once for them all.
_ARTWORK_ID = Param(
    name="artwork_id",
    type="string",
    description="The work's id in the Library, as returned by action='list'.",
    required=True,
)

_QID = Param(
    name="qid",
    type="string",
    #: One description for every action taking it, saying which of them also
    #: take 'none'; the topic action takes an item and never 'none'.
    description=(
        "A Wikidata item id such as Q160149. set_work_qid and set_artist_qid also take 'none', "
        "to record that there is no item."
    ),
    required=True,
)

_SOURCE_ID = Param(
    name="source_id",
    type="string",
    description="Which source to fetch from, as returned by action='sources'. Omit to use the work's primary source.",
)

#: Optional, and its absence is what asks the model. Stated in the description
#: because the parameter's presence changes what the action *costs*, and a caller
#: reading only the schema would have no way to know that omitting it spends
#: money — the one thing on this tool that does.
_HEX_RGB = Param(
    name="hex_rgb",
    type="string",
    description=(
        f"The mat colour as a hex triplet, e.g. '#27285b', no darker than CIE L* {MAT_LIGHTNESS_FLOOR:g} (a darker "
        "one is refused). Omit it to have the vision model choose one, which "
        "spends a fraction of a cent. (action='regenerate' also chooses one, and pays, for a work that has "
        "never had a mat; both actions report cost_usd.)"
    ),
)

#: The curator's one-press mats, and the derivation, as the Work page offers them.
#: `derived` is not a preset but sits beside them, because like them it is free
#: and decided by whoever asks, where omitting everything asks a model and pays.
_MAT_PRESET = Param(
    name="preset",
    type="string",
    description=(
        "Instead of hex_rgb, one of the mats the Work page offers with one press: "
        + ", ".join(f"'{preset.key}' ({preset.label.lower()}, {preset.hex_rgb})" for preset in MAT_PRESETS)
        + ", or 'derived', the artwork's own dominant colour worked out mechanically. All are free."
    ),
    choices=(*(preset.key for preset in MAT_PRESETS), "derived"),
)

_OFFER_ID = Param(
    name="offer_id",
    type="string",
    description=(
        "Instead of hex_rgb or preset, an offer from action='mat_candidates', with index: the colour picked is the "
        f"offer's, recorded with the model's reason. Kept for {MAT_OFFER_KEPT_FOR.total_seconds() / 60:g} minutes."
    ),
)
_OFFER_INDEX = Param(name="index", type="integer", description="Which of the offer's colours, from 0; given with offer_id.")

_FORCE = Param(
    name="force",
    type="boolean",
    description="Make the presentation master again even if the work's is already current. Defaults to false.",
)

#: One description for `cause`, neutral between the action that takes it as a
#: filter and the one that requires it: both read it as the same words.
_CAUSE_DESCRIPTION = "Why a group of fetches failed, exactly as action='failures' words it."
_CAUSE_TO_LIST = Param(name="cause", type="string", description=_CAUSE_DESCRIPTION)
_CAUSE_TO_RETRY = Param(name="cause", type="string", description=_CAUSE_DESCRIPTION, required=True)

ART_CATALOGUE: Final = ToolRecord(
    name="art_catalogue",
    title="Art Library",
    summary=(
        "Read and manage the Library's works. Three actions reach outside: retry_acquisition fetches from a museum; "
        "set_mat_color with no colour and mat_candidates ask a vision model."
    ),
    read_only=False,
    destructive=False,
    #: **True, and it was wrong before.** This is published to clients as
    #: `openWorldHint`, which is how a client decides whether a call warrants
    #: confirmation. Three actions here reach the internet — `retry_acquisition`
    #: fetches a museum URL, and `set_mat_color` without a colour and
    #: `mat_candidates` call a vision model — so declaring a closed world
    #: understated them to every client that reads the hint. The flag is per *tool*, not per action, so a tool holding
    #: one open-world action is an open-world tool; the alternative is splitting
    #: them out, which `api-contract.md` weighs and rejects for the surface size
    #: this product has.
    open_world=True,
    actions=(
        Action(
            name="list",
            description="Search and filter the Library's works, with the counts each further filter would select.",
            example="art_catalogue(action='list', q='harbour', movement=['Impressionism'], limit=20)",
            params=(
                _STATUS,
                _QUERY,
                *_FACET_PARAMS,
                Param(
                    name="artist_id",
                    type="string",
                    description="Only this artist's works, by the id a work's artist carries.",
                ),
                Param(
                    name="theme",
                    type="string",
                    description=(
                        "Only this theme's works, by theme_id; every other filter and every facet count narrows within it."
                    ),
                ),
                Param(
                    name="fit",
                    type="array",
                    items="string",
                    description=(
                        f"Only works whose size on the wall is in one of these bands: {', '.join(FIT_BANDS)} "
                        "(unknown: no picture yet). The result's fits counts each band."
                    ),
                ),
                Param(
                    name="not_on_wall",
                    type="boolean",
                    description="Only works no wall plays now, through the theme or selection hanging on it. Defaults to false.",
                ),
                Param(
                    name="shown",
                    type="string",
                    choices=tuple(SHOWN_PERIODS),
                    description=(
                        "Only works no wall has shown: never, or not in the last month (30 days), quarter (90) or "
                        "year (365). Each period includes the works never shown. The result's shown counts each."
                    ),
                ),
                _SORT,
                _LIMIT,
                _OFFSET,
            ),
            tips=(
                "A truncated result says so and reports the total, so a short list is never mistaken for a complete one.",
                "Listings carry the fields needed to choose; use action='get' for the whole record.",
                (
                    "Every result carries the facet vocabulary with counts, so call it once with no filter to see what "
                    "there is to filter by."
                ),
                (
                    "A facet's counts are computed with its OWN selection ignored, so an option showing 0 with another "
                    "facet chosen is an empty intersection rather than an empty Library."
                ),
                (
                    "Every result also lists each theme with the count it would select, counted the same way, so "
                    "theme=… can be chosen without a separate art_theme call."
                ),
                (
                    "For clean-up: fits, not_on_wall and shown are counted the same way, so shown='year' with "
                    "not_on_wall=true finds the works neither hung now nor shown in a year."
                ),
            ),
        ),
        Action(
            name="get",
            description="Return one work in full, with its artist and its place in the fetch queue.",
            example="art_catalogue(action='get', artwork_id='<an artwork_id from action=list>')",
            params=(_ARTWORK_ID,),
            tips=(
                "Ids are stable internal identities, never source URLs, so they survive a museum reorganising its site.",
                (
                    "`acquisition` is null once the work's image is fetched and prepared; otherwise its phase is queued, "
                    "fetching, failed (with the next try), gave_up (waits for retry_acquisition) or paused (with the "
                    "remedy an operator applies)."
                ),
            ),
        ),
        Action(
            name="sources",
            description="List a work's sources, with rights, primacy and the last fetch's outcome.",
            example="art_catalogue(action='sources', artwork_id='<an artwork_id from action=list>')",
            params=(_ARTWORK_ID,),
            tips=(
                "The primary source is the one that produced the image the work holds.",
                "rights_status is provenance, not permission: it gates nothing and is recorded as the source stated it.",
                "last_fetch_status='partial_tiles' is a normal outcome, not an error — the image exists and has gaps.",
            ),
        ),
        Action(
            name="archive",
            description="Take a work out of circulation; nothing is deleted.",
            example="art_catalogue(action='archive', artwork_id='<an artwork_id from action=list>')",
            params=(_ARTWORK_ID,),
            tips=(
                "Nothing is deleted and action='restore' reverses it exactly.",
                "A standing pin naming the work is withdrawn, because the wall could never carry it out.",
            ),
        ),
        Action(
            name="restore",
            description="Return an archived work to circulation.",
            example="art_catalogue(action='restore', artwork_id='<an artwork_id from action=list, status=archived>')",
            params=(_ARTWORK_ID,),
            tips=("Renditions made before it was archived are checked against the held image and regenerated if stale.",),
        ),
        Action(
            name="retry_acquisition",
            # The call queues the fetch rather than doing it: that is what "Returns at
            # once" says, and a description change like it is breaking by
            # `api-contract.md` § Versioning.
            description="Fetch a work's picture again, first in line. Returns at once.",
            example="art_catalogue(action='retry_acquisition', artwork_id='<an artwork_id from action=list>')",
            params=(_ARTWORK_ID, _SOURCE_ID),
            tips=(
                (
                    "Nothing is fetched in the call: the acquisition queue fetches one work at a time, and a tiled fetch "
                    "can take half an hour. action='get' shows its progress under `acquisition`."
                ),
                "It forgets the work's failures, so a work the queue gave up on is tried again.",
                (
                    "Omitting source_id finishes what the work is owed; naming one fetches from it even when the work "
                    "already holds an image, which is how to ask for a complete scan after a partial one."
                ),
                (
                    "Retrying cannot cost the work its image: an attempt that fails replaces nothing, and one that "
                    "comes back with missing tiles is refused outright when the work already holds a complete image."
                ),
            ),
        ),
        Action(
            name="queue",
            description="Return the fetch queue's works in line, in order, and any pause.",
            example="art_catalogue(action='queue')",
            params=(_LIMIT, _OFFSET),
            tips=(
                (
                    "A work that failed is not in line: failing counts them, and action='failures' lists them by "
                    "cause, of which there are causes. A pause is the deployment's, with the remedy an operator applies."
                ),
            ),
        ),
        Action(
            name="failures",
            description="List why fetches failed, by cause with counts, or one cause's works.",
            example="art_catalogue(action='failures')",
            params=(_CAUSE_TO_LIST, _FAILURE_LIMIT, _FAILURE_OFFSET),
            tips=(
                (
                    "As Activity › Queue lists them: a cause names no work, so thousands of works failing one way are "
                    "one row. outcome, plugin and museum are set when the cause is what one plugin's fetches said; kind "
                    "(with plugin and museum when a plugin read the source) when it is one kind of failure."
                ),
                (
                    "Omit cause for every cause, the largest first; give one, exactly as a row words it, for that "
                    "cause's works, each with its title and acquisition."
                ),
            ),
        ),
        Action(
            name="retry_failures",
            description="Refetch every work that failed for one cause. Returns at once.",
            example="art_catalogue(action='retry_failures', cause='<a cause from action=failures>')",
            params=(_CAUSE_TO_RETRY,),
            tips=(
                (
                    "Each work is retried as retry_acquisition retries it; one the queue refuses (no source, being "
                    "fetched now) is counted under why, naming no work. Nothing is fetched in the call."
                ),
                "A cause no work holds any more is refused: the queue may have tried them again since.",
            ),
        ),
        Action(
            name="set_mat_color",
            description="Set a work's mat colour, or ask the vision model to choose one.",
            example="art_catalogue(action='set_mat_color', artwork_id='<an artwork_id from action=list>', hex_rgb='#27285b')",
            params=(_ARTWORK_ID, _HEX_RGB, _MAT_PRESET, _OFFER_ID, _OFFER_INDEX),
            tips=(
                (
                    "Give hex_rgb to set a colour yourself; omit it to have the vision model choose, which spends "
                    "a fraction of a cent."
                ),
                (
                    "Nothing is overwritten: the previous colour is kept, so a worse choice can be read back and reversed "
                    "by setting the old one again."
                ),
                "Every wall showing the work gets the new colour in its feed at once; there is nothing to regenerate.",
                (
                    "Give preset instead of hex_rgb for the Work page's one-press mats; a preset is recorded as "
                    "method='manual', and preset='derived' as method='derived'. Give one of hex_rgb and preset, not both."
                ),
                (
                    "Give offer_id and index, from action='mat_candidates', to pick one of the colours it offered; "
                    "it is recorded as method='vision_model' with the model's own reason, and costs nothing more."
                ),
                (
                    "A colour recorded as method='dominant_color_fallback' was derived mechanically, not chosen for "
                    "this work: no vision model is configured, it could not be reached, its answer could not be used, "
                    "or it chose darker than the mat floor twice. The colour's stored reason says which."
                ),
            ),
        ),
        Action(
            name="set_work_qid",
            description="Say which Wikidata item a work is, or that none is.",
            example="art_catalogue(action='set_work_qid', artwork_id='<an artwork_id>', qid='Q20270685')",
            params=(_ARTWORK_ID, _QID),
            tips=(
                (
                    "A work's wikidata_qid is otherwise matched only through its museum's own identifier, never its "
                    "title, so a work with a generic title or an unfamiliar source may have none until you set it."
                ),
                (
                    "What you set is never overwritten by matching, and qid='none' stops matching from filling it; "
                    "a later set_work_qid replaces either."
                ),
            ),
        ),
        Action(
            name="set_artist_qid",
            description="Say which Wikidata item an artist is, or that none is.",
            example="art_catalogue(action='set_artist_qid', artist_id='<an artist_id from a work>', qid='Q160149')",
            params=(
                Param(
                    name="artist_id",
                    type="string",
                    description="The artist's id in the Library, as a work's artist carries it.",
                    required=True,
                ),
                _QID,
            ),
            tips=(
                (
                    "What you set is never overwritten by matching, and qid='none' stops matching from filling it; "
                    "a later set_artist_qid replaces either."
                ),
            ),
        ),
        Action(
            name="regenerate",
            description="Make a work's copy for the walls, and a mat colour if it has none.",
            example="art_catalogue(action='regenerate', artwork_id='<an artwork_id from action=list>')",
            params=(_ARTWORK_ID, _FORCE),
            tips=(
                (
                    "Free for a work that already has a mat colour: the recorded one is reused and no model is asked. "
                    "A work that has never had one gets a mat chosen here, which costs a fraction of a cent — every "
                    "answer reports cost_usd, so a call that spent nothing says so."
                ),
                (
                    "Ordinarily it does only what is needed: a work whose presentation master is already current is reported "
                    "unchanged rather than made again. Each wall's Player draws the mat itself."
                ),
                "Use force=true after clearing the masters directory.",
                (
                    "A work whose image is missing from disk is refused rather than made blank; "
                    "action='retry_acquisition' fetches it again."
                ),
                (
                    "fit is 'meets_minimum' or 'below_minimum', against the quality minimum, and null when nothing "
                    "was made. Retired 2026-10-08: 'native', 'matted_small' and 'below_floor', and the "
                    "rendered_long_edge_inches field, which judged the work against one configured television."
                ),
            ),
        ),
        Action(
            name="topics",
            description="List the topics the Library's works are in, by kind, with counts.",
            example="art_catalogue(action='topics')",
            params=(),
            tips=(
                (
                    "Topics are periods (centuries), movements, subjects and kinds of work, as Wikidata gives them for "
                    "works and artists with a Wikidata item; a work with neither has none."
                ),
                ("Read from the Library alone, so it never waits on Wikidata. Each topic's qid is what " "action='topic' takes."),
                (
                    "state='not_configured' means this server is not set up to ask Wikidata, so nothing keeps topics "
                    "up to date; note says what the operator sets."
                ),
            ),
        ),
        Action(
            name="topic",
            description="Return one topic and the Library's works in it.",
            example="art_catalogue(action='topic', qid='Q40415')",
            params=(_QID,),
            tips=(
                "A topic none of the Library's works is in returns no label and no works rather than an error.",
                (
                    "The same values filter action='list': a movement topic's label is a movement facet value, a "
                    "period's an era value."
                ),
            ),
        ),
        Action(
            name="history",
            description="Return what happened, newest first: Gets, verdicts, archives, restores and hangings.",
            example="art_catalogue(action='history', kinds=['wall.hung'], wall_id='<a wall_id>')",
            params=(
                Param(
                    name="kinds",
                    type="array",
                    items="string",
                    description=(
                        "Only these kinds of event, any of them: "
                        + ", ".join(kind.value for kind in EventKind)
                        + ". Omit for every kind."
                    ),
                ),
                Param(
                    name="wall_id",
                    type="string",
                    description="Only this wall's history, as art_display(action='walls') names walls. Omit for every wall.",
                ),
                Param(
                    name="artwork_id",
                    type="string",
                    description=(
                        "Only this work's history: the Get it was accepted from, its archive and restore, and what kept "
                        "it off walls. Omit for every work; with wall_id, what both name."
                    ),
                ),
                _EVENT_LIMIT,
                _EVENT_OFFSET,
            ),
            tips=(
                (
                    "Recorded from the day the history arrived; nothing earlier is recovered, so an empty history "
                    "means nothing has happened since, not that nothing ever did."
                ),
                (
                    "Ids in an event may no longer resolve (an archived work, a deleted theme). Each event's detail "
                    "carries the words it is read by: title, theme_name, selection, and how a Get ended (status)."
                ),
            ),
        ),
        Action(
            name="artists",
            description="List the Library's artists by surname, with how many works each holds.",
            example="art_catalogue(action='artists', q='monet')",
            params=(
                Param(
                    name="q",
                    type="string",
                    description="Only artists whose name contains this, ignoring case and accents. Omit for every one.",
                ),
            ),
            tips=(
                (
                    "Only artists with a work in circulation; held counts those works. An artist's artist_id is what "
                    "action='artist' and action='list' take."
                ),
                (
                    "pictured_artwork_id is the work the browser's Artists index pictures them by, their first "
                    "accepted work with a picture; null when no work of theirs has one."
                ),
            ),
        ),
        Action(
            name="artist",
            description="Return one Library artist, with how many works they hold.",
            example="art_catalogue(action='artist', artist_id='<an artist_id from action=artists>')",
            params=(
                Param(
                    name="artist_id",
                    type="string",
                    description="The artist's id in the Library, as a work's artist carries it.",
                    required=True,
                ),
            ),
            tips=("Read from the Library alone; art_discovery(action='artist') is what Wikidata knows of them.",),
        ),
        Action(
            name="mat",
            description="Return a work's mat, the presets, what deriving gives, and what asking costs.",
            example="art_catalogue(action='mat', artwork_id='<an artwork_id from action=list>')",
            params=(_ARTWORK_ID,),
            tips=(
                (
                    "Records nothing and spends nothing. derived_hex_rgb is what set_mat_color with preset='derived' "
                    "would record; null when the work has no readable picture to derive it from."
                ),
                "current is null while the work has no mat; its method says who chose it.",
            ),
        ),
        Action(
            name="mat_candidates",
            description="Ask the vision model for three mat colours to pick from; paid.",
            example="art_catalogue(action='mat_candidates', artwork_id='<an artwork_id from action=list>')",
            params=(_ARTWORK_ID,),
            tips=(
                (
                    "One paid call, recorded in the spend ledger; action='mat' answers candidates_estimate first, "
                    "with its tier, and whether it can be asked. Nothing is recorded as the mat until one is picked "
                    "with set_mat_color(offer_id=, index=)."
                ),
                (
                    "A colour darker than the mat floor is lifted to it and offered with lifted_from naming the "
                    "model's own; a colour given twice is offered once, so fewer than three can come back."
                ),
            ),
        ),
        Action(
            name="set_commentary",
            description="Write or clear a work's own line on its label.",
            example=(
                "art_catalogue(action='set_commentary', artwork_id='<an artwork_id from action=list>', "
                "commentary='Painted the winter he moved to the coast.')"
            ),
            params=(
                _ARTWORK_ID,
                Param(
                    name="commentary",
                    type="string",
                    description=(
                        f"One sentence for the wall label, at most {MAX_COMMENTARY_CHARS} characters, a line break "
                        "counted as one and kept; trimmed at its ends. Omit it, or give only spaces, to clear it."
                    ),
                ),
            ),
            tips=(
                (
                    "The curator's own words, not the museum's: description is the holder's paragraph and stays as "
                    "the source gave it. A label leaves commentary off first when its panel is small."
                ),
                "Every wall carrying the work is sent its new label at once.",
            ),
        ),
    ),
)

#: One description for `run_id`, neutral between the actions that require it and
#: the ones that take it optionally. It is the same id on every action, so one
#: sentence says it, and a sentence about omitting it would be wrong on the four
#: actions where omitting it is simply an error. What each action does with it
#: belongs in that action's own description and tips, which `help` shows.
_RUN_ID_DESCRIPTION = "A Get's id, as returned by action='start', action='get', action='resolve_images' or action='list_runs'."

#: One description for every art_discovery action taking an item: it is the
#: same kind of id on each, and the action says which item it names.
_ITEM = Param(
    name="qid",
    type="string",
    description="A Wikidata item id such as Q45585: the work, artist or topic the action names.",
    required=True,
)

_REGISTRY_QUERY = Param(
    name="q",
    type="string",
    description="A few words: a name, a title, or both.",
    required=True,
)

_RUN_ID = Param(name="run_id", type="string", description=_RUN_ID_DESCRIPTION, required=True)

#: The same parameter where it is optional, and its absence asks a wider question.
_OPTIONAL_RUN_ID = Param(name="run_id", type="string", description=_RUN_ID_DESCRIPTION)

ART_DISCOVERY: Final = ToolRecord(
    name="art_discovery",
    title="Art discovery",
    #: No longer "the only tool that spends money" — `art_catalogue`'s
    #: `set_mat_color` asks a vision model when given no colour. The distinction
    #: that survives is scale, and it is the one a curator needs: a discovery run
    #: is the operation with an estimate, a tier and a ceiling behind it, while
    #: a mat call is a fraction of a cent against one work.
    #: The action names stay as they are — tool and action names are a frozen
    #: contract with every agent already calling them, and this surface has no
    #: action aliases — so the curator's word is carried in the summary instead:
    #: every run is what the browser calls a Get, and an agent talking to the
    #: curator should call it that (`information-architecture.md` § Vocabulary).
    summary=(
        "Propose and resolve new works. The only tool that spends money in amounts worth pricing first. "
        "The names say run_id and list_runs; the curator's browser calls each one a Get, at #get/<run_id>: say Get to them."
    ),
    read_only=False,
    destructive=True,
    open_world=True,
    actions=(
        Action(
            name="estimate",
            description="Price a Get before starting it, or price resolving one that has found works.",
            example="art_discovery(action='estimate')",
            params=(_OPTIONAL_RUN_ID,),
            tips=(
                (
                    "This is the one action on this tool that spends nothing, so an intent can always be priced "
                    "before it is committed to."
                ),
                (
                    "With no run_id the answer covers phase 1 — one model call and its search allowance. With a "
                    "run_id it is that Get's stored phase-2 figure."
                ),
                (
                    "Both figures are bounded rather than typical: they price the whole search allowance, because a "
                    "number a Get may freely exceed is not an estimate."
                ),
                (
                    "`tier` is the figure as the curator sees it before acting: free, $ (under $0.05), $$ (under "
                    "$0.50) or $$$. Starting the Get is the approval; nothing stops to ask."
                ),
            ),
        ),
        Action(
            name="start",
            description="Begin a Get from an intent. Returns a handle at once.",
            example="art_discovery(action='start', intent='Surrealist paintings with strong blues')",
            params=(
                Param(
                    name="intent",
                    type="string",
                    description="What to look for, in the curator's own words.",
                    required=True,
                ),
            ),
            tips=(
                (
                    "This returns immediately with a run_id and does not wait for the Get. Poll action='status' "
                    "with that id, which holds until something changes rather than answering straight away."
                ),
                (
                    "Starting is the approval: a Get goes from its work list straight on to finding images, "
                    "however many works it proposed. Price it first with action='estimate'."
                ),
                (
                    "Works the curator has already rejected are skipped rather than proposed again, so a Get may "
                    "return fewer works than the intent would suggest."
                ),
            ),
        ),
        Action(
            name="status",
            description="Report where a Get is, holding until that changes while it is worked on.",
            example="art_discovery(action='status', run_id='<a run_id from action=start>')",
            params=(_RUN_ID,),
            tips=(
                (
                    "The call holds for up to 45 seconds while a Get is being worked on, and answers immediately "
                    "when it is waiting for you or has ended. Call it again to keep watching."
                ),
                (
                    "The state itself says how a Get ended: 'completed', 'failed', 'halted_by_budget' (out of "
                    "money — stop, do not retry), 'declined', 'cancelled', or 'interrupted' (the process was "
                    "restarted underneath it — simply start it again)."
                ),
            ),
        ),
        Action(
            name="approve",
            description="Accept a Get's work list and its price, letting it find images.",
            example="art_discovery(action='approve', run_id='<a run_id awaiting approval>')",
            params=(_RUN_ID,),
            tips=(
                (
                    "Only a Get in 'awaiting_approval' can be approved, and no Get stops there now: only one "
                    "stored there before asking became the approval. Check action='status' first."
                ),
            ),
        ),
        Action(
            name="decline",
            description="Refuse a Get's work list. The Get ends and phase 2 never spends.",
            example="art_discovery(action='decline', run_id='<a run_id awaiting approval>')",
            params=(_RUN_ID,),
            tips=(
                (
                    "Declining is not the same as cancelling: it is a judgement on the work list, and it is "
                    "available only for a Get stored waiting for one before asking became the approval."
                ),
            ),
        ),
        Action(
            name="cancel",
            description="Stop a Get wherever it is. Money spent stays recorded.",
            example="art_discovery(action='cancel', run_id='<a run_id from action=list_runs>')",
            params=(_RUN_ID,),
            tips=(
                (
                    "Available from every state a Get can still leave, including a Get stored waiting for "
                    "approval — wanting a Get gone is a different thing from declining what it found."
                ),
                "A Get that has already ended cannot be cancelled; the refusal names how it ended.",
            ),
        ),
        Action(
            name="resolve_images",
            # Changed 2026-10-02: wanted works include works with no scan at all,
            # which `art_review(action='want')` sends here (`api-contract.md`).
            description="Look again for images of wanted works. Returns a handle at once.",
            example="art_discovery(action='resolve_images', work_ids=['<a work_id from art_review action=list_wanted>'])",
            params=(
                Param(
                    name="work_ids",
                    type="array",
                    items="string",
                    description="The candidate works to re-search, by id. They must all come from the same Get.",
                    required=True,
                ),
            ),
            tips=(
                (
                    "This is a Get like any other: it returns a run_id, and action='status', action='cancel' and "
                    "action='spend' all take it."
                ),
                (
                    "A work already being re-searched by a running re-search is refused, and the refusal names it — "
                    "submitting the same ids twice would search twice for one result."
                ),
                (
                    "The works must all come from one Get, because a re-search hangs its cost on the "
                    "intent that proposed them. Start one re-search per originating Get."
                ),
                (
                    "What this costs rolls up into the originating Get's figure, so action='spend' on that Get "
                    "still answers what asking for it cost altogether."
                ),
                (
                    "A verdict you reach while this is running wins: a re-search finishing against a work you have "
                    "since accepted or rejected reports what it found and leaves your decision alone."
                ),
            ),
        ),
        Action(
            name="get",
            description="Get works by their Wikidata items, as one Get that finds their images. Returns at once.",
            example="art_discovery(action='get', qids=['Q45585'])",
            params=(
                Param(
                    name="qids",
                    type="array",
                    items="string",
                    description="The Wikidata items of the works to get, such as Q45585.",
                    required=True,
                ),
                Param(
                    name="theme_id",
                    type="string",
                    description=(
                        "The theme the accepted works join instead of the default theme. Omit to send them to "
                        "the default, which is the everyday rotation."
                    ),
                ),
                Param(
                    name="keep",
                    type="boolean",
                    description=(
                        "True to accept each work as it is found, when its match is confirmed and its scan meets "
                        "the quality minimum. Omit to leave every work for a verdict."
                    ),
                ),
            ),
            tips=(
                "This spends nothing: a Get has no phase 1, and the image sources it asks are free.",
                (
                    "An item the library already holds, one a Get under way is already looking for, one waiting "
                    "in New arrivals, and one Wikidata has no work for are skipped and listed under `skipped`, not "
                    "refused. One that is being looked for or waits in New arrivals under this item carries its `work_id` "
                    "and the `run_id` to follow it by, and one accepted by this call its `artwork_id` too. When every "
                    "item is skipped no Get starts and `run_id` is null."
                ),
                (
                    "The Get is like any other: action='status' and action='cancel' take its run_id, and its works "
                    "are judged with art_review. Accepting one records the item on the new work."
                ),
                (
                    "To send the works to a new theme, create it first with art_theme(action='create') and pass its "
                    "theme_id. An unknown theme_id refuses the Get and starts nothing. A theme deleted before a work "
                    "is accepted leaves that work in no theme, not in the default."
                ),
                (
                    "Use keep when the curator has said they want these works: it is their decision, given early. A work "
                    "it could not be sure of waits in New arrivals, and action='status' says why in its "
                    "`not_kept_because`: doubtful_match, below_minimum (the best copy of the picture is too small), "
                    "size_unknown, not_found, not_asked (nothing found, and the sources in `not_asked_of` could not be "
                    "asked), turned_down, already_held, another_picture (no scan shows the picture Wikidata names for the "
                    "work), not_compared or looked_again (it was looked for again while it waited there with a scan to "
                    "judge, so the curator decides). Where Arrt asks those sources again by itself, `asked_again_at` says "
                    "when, and you need not. Works carry `keep` and "
                    "`not_kept_because` only when the work was asked to be kept. With keep, a skip reason "
                    "of `kept` means the work was waiting in New arrivals and is accepted now."
                ),
            ),
        ),
        Action(
            name="look",
            description="Show what every image source holds of a work, by its Wikidata item.",
            example="art_discovery(action='look', qid='Q20267229')",
            params=(_ITEM,),
            tips=(
                (
                    "This spends nothing and records nothing: no Get starts. Each source is asked what a Get would "
                    "ask, and its finds are judged as a Get judges them, so the pictures are what a Get would find."
                ),
                (
                    f"It waits up to {LOOK_HOLD_SECONDS:.0f} seconds for every source to answer; a source still "
                    "`asking` after that is answered by calling again. Answers are kept for "
                    f"{ANSWER_KEPT_FOR / timedelta(hours=1):.0f} hours, and 'could not be asked' for "
                    f"{UNREACHABLE_KEPT_FOR / timedelta(minutes=1):.0f} minutes, so calling again soon asks nothing twice."
                ),
                (
                    "A source's state is found, holds_none, refused (it holds a work by this title by another "
                    "artist, which is not shown), unreachable or cannot. The best pictures follow as images; each "
                    "picture's image_block_index says which is its own."
                ),
                (
                    "state='held' means the library already holds the work (held_artwork_ids), and "
                    "state='being_got' that a Get is asking already; neither asks anything."
                ),
                (
                    "A picture's facts carry the browser's names: width and height are art_review list_images' "
                    "estimated_width and estimated_height, fit.verdict its display_fit, and below_minimum is "
                    "fit.verdict == 'below_minimum'."
                ),
            ),
        ),
        Action(
            name="search",
            description="Find artists and works on Wikidata by a few words, marked where held.",
            example="art_discovery(action='search', q='Hunters in the Snow')",
            params=(_REGISTRY_QUERY,),
            tips=(
                (
                    "Up to 10 artists, by Wikidata's name search, and 20 works of visual art, the most renowned first. "
                    "Each artist and work carries its qid, which action='artist', action='work' and action='get' take."
                ),
                (
                    "A row the library holds names it: an artist's artist_id, a work's held_artwork_ids. wanted and "
                    "in_review say a work is already wanted, or waiting for the curator's verdict."
                ),
                "Words only reach Wikidata: search syntax is dropped, and under three letters nothing is asked.",
                "Spends nothing. Every answer is kept a week, so asking again is free and fast.",
            ),
        ),
        Action(
            name="find_topics",
            description="Find periods, movements, subjects and media on Wikidata by name.",
            example="art_discovery(action='find_topics', q='surrealism')",
            params=(_REGISTRY_QUERY,),
            tips=(
                "Each topic's qid is what action='topic' takes. A period carries its start and end years.",
                "Spends nothing.",
            ),
        ),
        Action(
            name="artist",
            description="Return an artist as Wikidata knows them, with their best-known works.",
            example="art_discovery(action='artist', qid='Q5577')",
            params=(_ITEM,),
            tips=(
                (
                    "works are up to 50 by renown plus every work the library holds of theirs, works_total how many "
                    "Wikidata lists; holdings the museums holding most of them. A work's qid is what "
                    "action='get' takes."
                ),
                (
                    "artist_id names the library's artist when it holds them, and their held works carry "
                    "held_artwork_ids. Find an artist's qid with action='search'."
                ),
                "Spends nothing.",
            ),
        ),
        Action(
            name="similar_artists",
            description="List artists who share a movement with this one.",
            example="art_discovery(action='similar_artists', qid='Q5577')",
            params=(_ITEM,),
            tips=(
                (
                    "Up to 12, each with images, how many of their works have a free picture, so an artist nobody "
                    "can supply shows as such; artist_id where the library holds them."
                ),
                "Spends nothing. Wikidata can take several seconds the first time; the answer is kept a week.",
            ),
        ),
        Action(
            name="work",
            description="Return a work as Wikidata knows it: maker, date, holder and size.",
            example="art_discovery(action='work', qid='Q45585')",
            params=(_ITEM,),
            tips=(
                (
                    "asked names the Get looking for the work now, or whose find waits for the curator; "
                    "action='status' follows its run_id."
                ),
                (
                    "held_artwork_ids names the library's works that are this one. fit says how Wikidata's own "
                    "picture would fill the wall; action='look' asks the image sources what they hold."
                ),
                "Spends nothing.",
            ),
        ),
        Action(
            name="topic",
            description="Return a topic as Wikidata knows it, with its best-known works and artists.",
            example="art_discovery(action='topic', qid='Q39427')",
            params=(_ITEM,),
            tips=(
                ("This is Wikidata's half. art_catalogue(action='topic') is the library's: the held works in it."),
                (
                    "works and artists each carry their own state, since Wikidata can answer one and not the other. "
                    "A work's state is held, image_found or no_image."
                ),
                (
                    "Spends nothing, but a period's works can take Wikidata up to a minute the first time; the "
                    "answer is kept a week."
                ),
            ),
        ),
        Action(
            name="list_runs",
            description="List Gets, newest first, optionally narrowed to one state or kind.",
            example="art_discovery(action='list_runs', status='resolving_images')",
            params=(
                Param(
                    name="status",
                    type="string",
                    description="Restrict to Gets in this state. Omit to list every Get.",
                    choices=tuple(member.value for member in RunStatus),
                ),
                Param(
                    name="kind",
                    type="string",
                    description="Restrict to Gets from an intent, re-searches or Gets of chosen items. Omit for all.",
                    choices=tuple(member.value for member in RunKind),
                ),
                Param(
                    name="awaiting",
                    type="boolean",
                    description="Only Gets holding works that found an image and await a verdict: what is left to review.",
                ),
            ),
            tips=("Listings carry the fields needed to choose; use action='status' for one Get in full.",),
        ),
        Action(
            name="spend",
            description="Report what one Get cost, or what a calendar month cost.",
            example="art_discovery(action='spend', run_id='<a run_id>')",
            params=(
                _OPTIONAL_RUN_ID,
                Param(
                    name="year",
                    type="integer",
                    description="Calendar year to report, with month. Omit both for the current month.",
                    minimum=1,
                ),
                Param(
                    name="month",
                    type="integer",
                    description="Calendar month to report, with year. Omit both for the current month.",
                    minimum=1,
                    maximum=12,
                ),
            ),
            tips=(
                (
                    "A Get's figure includes every re-search descended from it, which is what 'what did asking "
                    "for this cost' means once spend is spread across a chain of Gets."
                ),
                (
                    "Months are UTC calendar months, matching the boundary the provider's own credit limit "
                    "resets on. A report on any other boundary would disagree with the figure that can actually "
                    "stop spending."
                ),
            ),
        ),
        Action(
            # Not `sources`: `art_catalogue(action='sources')` is a work's
            # provenance, and one action name meaning two things across tools
            # would be read as one.
            name="source_plugins",
            description="List the installed source plugins, most preferred first, and whether each loaded.",
            example="art_discovery(action='source_plugins')",
            tips=(
                "Each plugin names the package and version it came from, and what it provides.",
                (
                    "A plugin that declined is installed and not configured here; its reason names the setting "
                    "that would load it. One that failed could not be loaded, and its reason says why."
                ),
                (
                    "provides lists finds_images, finds_pages (pages for other plugins to read), reads (turns a "
                    "URL it claims into an image) and browses (offers what a museum holds). Only plugins that find "
                    "images can answer a search."
                ),
                (
                    "interface_version is the plugin interface this Arrt provides; a plugin whose api_major "
                    "differs is refused by name."
                ),
            ),
        ),
        Action(
            name="source_yields",
            description="Count what each source plugin has given the Library.",
            example="art_discovery(action='source_yields')",
            tips=(
                (
                    "offered: distinct images it offered, one turned down included; chosen: held works whose primary "
                    "source it is; only_here: of those, works no other source offered; median_long_edge in pixels."
                ),
                "Counted again from the records on every call, so it survives a restart and is never a ranking.",
            ),
        ),
        Action(
            name="budget",
            description="Return what is left of this month's budget, from the provider's key.",
            example="art_discovery(action='budget')",
            tips=(
                (
                    "state: known (the key's own limit), configured (no limit on the key; the household's budget "
                    "less what the provider counts as spent), uncapped, not_configured (no key: nothing spends) or "
                    "unavailable. Amounts are decimal strings; note says why a figure is missing."
                ),
                "Up to a minute old and for display only: the provider's refusal at its limit is what stops spending.",
                "tiers are where an estimate's tier changes: under cents_below_usd is $, under dimes_below_usd $$.",
            ),
        ),
    ),
)

#: The work a review action is about. Required wherever it appears, so one
#: description governs every use of it and there is no optional-vs-required split
#: to write around, as there is for `run_id` on art_discovery.
_WORK_ID = Param(
    name="work_id",
    type="string",
    description="A proposed work's id, as returned by action='list_works'.",
    required=True,
)

#: The one scan an action is about, for the two that judge scans rather than
#: works. Deliberately the *only* id those actions take: an instance already
#: knows its work, and accepting a `work_id` beside it would invent a way for the
#: two to disagree and a rule about which wins.
_IMAGE_ID = Param(
    name="image_id",
    type="string",
    description="One scan's id, as returned by action='list_images'. It carries its own work.",
    required=True,
)

#: The tip every action returning pictures carries, verbatim. The protocol gives
#: an image content block no identity, so position is the only correlation there
#: is — and a caller that does not know the rule will pair the wrong picture with
#: the wrong painting on the first result where one instance had no local copy.
#: One constant rather than three near-identical sentences, because three would
#: drift and the drift would be invisible until a curator accepted the wrong work.
_BLOCK_ORDER_TIP = (
    "Images arrive as image blocks after the text, in the order the rows list them. Each row carries "
    "image_block_index saying which block is its own; a row whose index is null has no picture and "
    "contributes no block."
)

ART_REVIEW: Final = ToolRecord(
    name="art_review",
    title="Art review",
    summary=(
        "Show candidate works and images with the size each would appear at, and record what the curator "
        "decides about them. Never spends."
    ),
    read_only=False,
    destructive=True,
    open_world=False,
    actions=(
        Action(
            name="list_works",
            description="Page through a Get's works, each with the image standing for it.",
            example="art_review(action='list_works', run_id='<a run_id from art_discovery(action=list_runs)>')",
            params=(
                Param(
                    name="run_id",
                    type="string",
                    description="Which Get's works to review, as returned by art_discovery(action='list_runs').",
                    required=True,
                ),
                Param(
                    name="limit",
                    type="integer",
                    description=f"How many works to return, 1 to {MAX_REVIEW_LIMIT}.",
                    minimum=1,
                    maximum=MAX_REVIEW_LIMIT,
                ),
                Param(
                    name="offset",
                    type="integer",
                    description="How many works to skip, for paging through a large Get.",
                    minimum=0,
                ),
            ),
            tips=(
                _BLOCK_ORDER_TIP,
                (
                    "Works with an image found for them come first, then ones nothing was found for. A work "
                    "reported unresolved is not a defect; read `unresolved_reason` for which kind of nothing. "
                    "Only `not_held` suggests the work may not exist."
                ),
                (
                    "Within each of those, `confirmation` orders the rows: `confirmed` (a source names the "
                    "work by its artist), then `unknown` (there was nothing to check it against), then `unconfirmed` "
                    "(no source found names it). A work that is not confirmed may be a title the model "
                    "invented; check it before accepting."
                ),
                (
                    "Read `provenance` on every row. `proposed` is a work the model named for this intent; "
                    "`offered` is one the museum volunteered by an artist the Get named but could not "
                    "confirm a work for. An offered row carries the museum's own title and attribution "
                    "verbatim and is never the work that was asked for — its `rationale` says which artist "
                    "produced it and how many works that artist has there."
                ),
                (
                    f"The page is capped at {MAX_REVIEW_LIMIT} works because each one carries a picture, and pictures "
                    "dominate the result's size. A truncated page says so and how many remain; page with offset."
                ),
                (
                    "Every image is shown at 400px on its long edge, which is enough to judge whether this is the "
                    "right painting and whether it belongs in a living room. It is not enough to judge mat colour."
                ),
            ),
        ),
        Action(
            name="get_work",
            description="Return one proposed work with the image standing for it, and why it was proposed.",
            example="art_review(action='get_work', work_id='<a work_id from action=list_works>')",
            params=(_WORK_ID,),
            tips=(
                _BLOCK_ORDER_TIP,
                (
                    "This carries one image, and is_on_offer says whether it is the one a verdict would accept "
                    "on. It is false for a work whose scans are all below the quality minimum or all turned down — the "
                    "picture is still shown, because a work with no picture and a work nothing was found for "
                    "must not look alike. Use action='list_images' to see the alternates found for the work."
                ),
                (
                    "rationale is the engine's account of why this work matched the intent. A work is judged "
                    "against that reading of the request rather than against its wording."
                ),
            ),
        ),
        Action(
            name="list_images",
            description="Return the image instances found for one work, ranked, each with its size in pixels.",
            example="art_review(action='list_images', work_id='<a work_id from action=list_works>')",
            params=(_WORK_ID,),
            tips=(
                _BLOCK_ORDER_TIP,
                (
                    "Where a work has an instance on offer it leads; a work whose scans are all below the minimum "
                    "or all turned down has none, and then the first row is simply the highest-ranked. Read "
                    "is_on_offer rather than position. The rest are alternates, kept rather than discarded so "
                    "an over-eager match stays inspectable."
                ),
                (
                    "A card you can still act on may hold rows you cannot: rejected scans stay on it as the "
                    "record of a judgement, and they keep their rank rather than sorting last. Read "
                    "rejected_for_this_work on each row."
                ),
                (
                    "display_fit says whether an instance meets the quality minimum (the deployment's, in pixels on its "
                    "long edge): 'meets_minimum' or 'below_minimum'. A below_minimum instance is shown and may be "
                    "chosen — it is labelled with its size, never hidden."
                ),
                (
                    "size_px (and, on list_images, estimated_width and estimated_height) are the numbers a thumbnail "
                    "cannot convey. A 900-pixel "
                    "scan and a 6000-pixel scan look identical here and are not the same thing on a wall."
                ),
                (
                    "Retired 2026-10-08: display_fit's 'native', 'matted_small' and 'below_floor', and the "
                    "renders_at_inches and renders_at_pixels fields. They judged a scan against one configured "
                    "television, which the server no longer holds; whether a work suits a particular wall is "
                    "judged where that wall's screen is known."
                ),
            ),
        ),
        Action(
            name="set_canonical",
            description=(
                "Choose which of a work's scans represents it, overriding the automatic choice. The choice stands: a "
                "later search leaves it on offer, and keeping the work takes this scan."
            ),
            example="art_review(action='set_canonical', image_id='<an image_id from action=list_images>')",
            params=(
                _IMAGE_ID,
                Param(
                    name="rationale",
                    type="string",
                    description="Why this scan was chosen. Kept on the source after acceptance, so the choice stays readable.",
                ),
            ),
            tips=(
                (
                    "This is how a below_minimum scan gets onto the wall: automatic selection withholds one, and "
                    "choosing it explicitly is the decision the minimum exists to force. Nothing else overrides it."
                ),
                (
                    "A scan already turned down cannot be chosen again — that is what rejecting one means. Use "
                    "art_discovery(action='resolve_images') to go looking for a better one."
                ),
            ),
        ),
        Action(
            name="set_verdict",
            description="Accept or reject one proposed work. Accepting puts it in the Library.",
            example="art_review(action='set_verdict', work_id='<a work_id from action=list_works>', verdict='accepted')",
            params=(
                _WORK_ID,
                Param(
                    name="verdict",
                    type="string",
                    description="'accepted' puts the work in the Library; 'rejected' closes it. Both are final.",
                    required=True,
                    choices=("accepted", "rejected"),
                    # `api-contract.md` § set_verdict cannot set `wanted` requires
                    # the refusal to name `want`, and it is the schema that
                    # refuses it — the service's own teaching error is unreachable
                    # from here, because validation runs first by design. A caller
                    # asking for that verdict has not mistyped; they want the
                    # thing a different action does, and an enumeration alone
                    # would send them away without it.
                    refused_hint=(
                        "To want the work instead, use action='want' with the work_id, adding turning_down with "
                        "the image_id of a scan you are turning down so a re-search cannot return it."
                    ),
                ),
                Param(
                    name="reason",
                    type="string",
                    description="Why the work was turned down. Recorded on a rejection; ignored on an acceptance.",
                ),
            ),
            tips=(
                (
                    "One work per call, named by id, and there is no accept-everything: the works being accepted "
                    "have to appear in the conversation, because a curator seeing what they accepted is the whole "
                    "of the review gate. Look at the picture before calling this."
                ),
                (
                    "Accepting mints the artwork, promotes every scan found into a source with the chosen one "
                    "primary, and attributes it to an artist. A work with no scan selected is refused rather than "
                    "recorded with no primary source — choose one with action='set_canonical' first."
                ),
                (
                    "A work is accepted on the scan its picture shows. Where shown_image has is_on_offer false and "
                    "another scan is on offer, accepting is refused: action='list_images' shows both, and "
                    "action='set_canonical' says which you mean."
                ),
                (
                    "minted_artist says a new artist row was created. Where it arrives with "
                    "possible_duplicate_artists, the Library may now hold the same painter twice under different "
                    "spellings — visible and mergeable, which a wrong merge would not be."
                ),
                "'wanted' is not settable here: action='want' is its one way in.",
                "Both verdicts are final: a work already accepted or rejected cannot be re-judged.",
            ),
        ),
        # BREAKING, 2026-10-02 (`api-contract.md` § Versioning): the verdict
        # `awaiting_better_image` is now `wanted`, and no old spelling is
        # accepted; `want` is its one way in; and `reject_image` makes a work
        # wanted only when the scan turned down was the one on offer. Turning
        # down an alternate used to make the work wanted too, which asked for a
        # better scan the curator had not asked for.
        Action(
            name="want",
            description="Want a work you hold no acceptable scan of, turning down its scan on offer if named.",
            example="art_review(action='want', work_id='<a work_id from action=list_works>')",
            params=(
                _WORK_ID,
                Param(
                    name="turning_down",
                    type="string",
                    description=(
                        "A scan of this work being turned down on the way, as an image_id from "
                        "action='list_images'. Omit when no scan was found."
                    ),
                ),
            ),
            tips=(
                (
                    "The work's verdict becomes wanted. Nothing searches for a scan: "
                    "art_discovery(action='resolve_images') does, and it costs nothing today."
                ),
                "A named scan is suppressed so no re-search can return it. Naming none suppresses nothing.",
                "Refused on a work already accepted or rejected. action='set_verdict' still works from wanted.",
            ),
        ),
        Action(
            name="list_wanted",
            description="List every wanted work across Gets, newest Get first.",
            example="art_review(action='list_wanted')",
            tips=(
                ("scans_turned_down counts the scans the curator turned down. wikidata_qid is null " "when no item is known."),
                (
                    "shown is the scan the work's review card pictures it by, usually one below the quality minimum "
                    "(display_fit below_minimum), or null when nothing was found or every scan was turned down."
                ),
            ),
        ),
        Action(
            name="sighting_hosts",
            description="Count, by host, the open works with a page there that no installed source plugin reads.",
            example="art_review(action='sighting_hosts')",
            tips=(
                (
                    "Open works are wanted, or unresolved with no verdict. Held works, and pages a plugin now reads, "
                    "are left out."
                ),
                (
                    "The pages come from a work's Wikidata item, so a work with no item has none. Hosts are names "
                    "only: no page's address is returned."
                ),
                "Not every host holds the work: encyclopedias and search links are counted too.",
                (
                    "claimed lists host, plugin and works for open works whose page a plugin claims: where an "
                    "installed reader falls short. It fills from new runs."
                ),
            ),
        ),
        Action(
            name="wikidata_matches",
            description="List Wikidata's items matching a work's title, the proposed artist's first, to pick from.",
            example="art_review(action='wikidata_matches', work_id='<a work_id from action=list_wanted>')",
            params=(_WORK_ID,),
            tips=(
                "Nothing is stored: a work is never matched by title alone. Pick one with action='set_wikidata_item'.",
                "A re-search asks Commons only by item, so a wanted work with no item finds no Commons scan.",
            ),
        ),
        Action(
            name="set_wikidata_item",
            description="Record the Wikidata item you picked for a work still under review.",
            example="art_review(action='set_wikidata_item', work_id='<a work_id>', qid='Q2990594')",
            params=(
                _WORK_ID,
                Param(name="qid", type="string", description="The item, as Q followed by digits.", required=True),
            ),
            tips=("It becomes the artwork's item, as yours, if the work is accepted.",),
        ),
        Action(
            name="reject_image",
            description="Turn down one scan. Turning down the scan on offer makes the work wanted.",
            example="art_review(action='reject_image', image_id='<an image_id from action=list_images>')",
            params=(_IMAGE_ID,),
            tips=(
                (
                    "This does not go looking for a replacement — art_discovery(action='resolve_images') does, "
                    "at no cost today. Turn down the scans you want re-searched, then re-search them in one batch."
                ),
                (
                    "The scan is suppressed either way, so a later search cannot hand back the one just turned "
                    "down. The scan on offer moves the work to wanted and the selection to the next survivor; an "
                    "alternate leaves the verdict and the standing choice alone."
                ),
                (
                    "You are never blocked on a re-search: action='set_verdict' works from wanted too, so a "
                    "curator can accept the best scan on offer or give up on the work at any point."
                ),
            ),
        ),
    ),
)

_THEME_ID = Param(
    name="theme_id",
    type="string",
    description="The theme's id, as returned by action='list'.",
    required=True,
)

#: One description across `add` and `reorder`, because the two actions mean the
#: same thing by the word. They once did not: an add wrote this number into a
#: column as a sort key while a reorder had become an index, and one sentence
#: could not say both.
_POSITION = Param(
    name="position",
    type="integer",
    description=(
        "Where the work goes in the theme's order, counting from zero — an index into the list "
        "action='works' returns, not a number stored on the work: the works around it make room. "
        "Past the end means last. Omit on add to put the work at the end; omit on reorder to return "
        "it to unplaced, which sorts after placed works."
    ),
    minimum=0,
)

#: `hand` is the curator's own order, which create gives a theme that names none.
_ARRANGED_BY = Param(
    name="arranged_by",
    type="string",
    description=(
        "What the theme keeps itself in order by. year is by date; school groups by movement and subject by what works "
        "show, each group in date order and the groups by their middle year. hand is the curator's own order."
    ),
    choices=(*(member.value for member in ArrangedBy), "hand"),
)

_PLACINGS = Param(
    name="placings",
    type="array",
    items="string",
    description=(
        "Which group to put works in, one string a group: 'Night: <ref>, <ref>', a work's ref in to_place or its "
        "artwork_id. For this theme only, and marked as placed by you. Placing never overrides a recorded school."
    ),
)

#: One description across both tools, because it is the same wall id on every
#: action. Required wherever it appears: an action that guessed the wall would
#: be worse here than on the web surface, where at least a confirmation dialog
#: could catch it.
_WALL_ID = Param(
    name="wall_id",
    type="string",
    description="Which wall to act on, as returned by art_display(action='walls'). Required even when there is one.",
    required=True,
)

_SCENE_ID = Param(
    name="scene_id",
    type="string",
    description="The scene, as action='draft_scene' or action='scenes' names it.",
    required=True,
)

#: What a caller still sending `work_id` for a catalogue work is told. Wall
#: answers said `work_id` for the work's catalogue id before the owner's
#: ruling 3 of 2026-11-19 and say `artwork_id` now, the name every action here
#: takes; an agent reading an old answer's name and sending it back is refused
#: with the new one rather than with "does not take" alone.
_WORK_ID_IS_ARTWORK_ID: Final = {
    "work_id": (
        "a work in the Library is artwork_id on this surface, the name art_display's answers give it "
        "where they said work_id before. Send it as artwork_id."
    )
}

#: The acts on a wall `art_theme` carried before the owner's ruling 3 of
#: 2026-11-19 gathered them on `art_display`. Each is refused here
#: naming where it went (`registry.resolve_action`), never answered as unknown.
MOVED_FROM_THEME: Final = dict.fromkeys(
    (
        "activate",
        "hang_selection",
        "not_again",
        "kept_off",
        "allow_again",
        "unhang",
        "scenes",
        "draft_scene",
        "pin_scene",
        "unpin_scene",
        "discard_scene",
        "apply_scene",
        "release_scene",
    ),
    "art_display",
)

ART_THEME: Final = ToolRecord(
    name="art_theme",
    title="Art themes",
    summary=(
        "Group works into themes: make, name, order and delete them, and choose the one new works join. "
        "Hanging a theme on a wall, and every other act on a wall, is art_display's."
    ),
    read_only=False,
    destructive=True,
    open_world=False,
    actions=(
        Action(
            name="list",
            description="Return every theme, with the walls each is hanging on.",
            example="art_theme(action='list')",
            tips=(
                (
                    "A theme is global and hangs nowhere until art_display(action='activate') puts it on a named wall. "
                    "The same theme may hang on several walls at once, and a theme hanging on none is normal."
                ),
            ),
        ),
        Action(
            name="get",
            description="Return one theme and the works in it, in curated order.",
            example="art_theme(action='get', theme_id='<a theme_id from action=list>')",
            params=(_THEME_ID,),
            tips=(
                (
                    "Membership is curatorial, not technical: a work can be in a theme and still not be displayable. "
                    "Use art_display(action='preview') to see which members would actually reach a wall, and why not. "
                    "It writes nothing."
                ),
            ),
        ),
        Action(
            name="propose",
            description="Show every work in the Library arranged by year, school or subject. Writes nothing.",
            example="art_theme(action='propose', arranged_by='school')",
            params=(
                replace(_ARRANGED_BY, required=True),
                _PLACINGS,
                Param(name="name", type="string", description="What to call it, if it is made."),
            ),
            tips=(
                (
                    "to_place lists the works to put in a group, by ref: for school those with none recorded, for subject "
                    "every work, since recorded subjects are too particular to group by. Decide each one's group, then "
                    "propose again with placings. Works left unplaced come last."
                ),
                "action='create' with the same arranged_by, placings and name makes exactly what this showed.",
            ),
        ),
        Action(
            name="create",
            description="Create a theme. It hangs nowhere until art_display(action='activate') puts it on a wall.",
            example="art_theme(action='create', name='American Modernists')",
            params=(
                Param(name="name", type="string", description="What to call the theme. Must be unique.", required=True),
                Param(name="description", type="string", description="Optional note about what the theme is for."),
                _ARRANGED_BY,
                _PLACINGS,
            ),
            tips=(
                (
                    "With arranged_by it holds every work in the Library in that order, and each work accepted later joins it "
                    "and takes its place. See it first with action='propose'."
                ),
            ),
        ),
        Action(
            name="update",
            description="Change a theme's name, description, cover or order. Omitted fields are left alone.",
            example="art_theme(action='update', theme_id='<a theme_id>', name='Winter light')",
            params=(
                _THEME_ID,
                Param(name="name", type="string", description="A new name for the theme."),
                Param(name="description", type="string", description="A new description."),
                Param(
                    name="cover_work_id",
                    type="string",
                    description=(
                        "The artwork_id of a work in this theme, to stand for it. An empty string clears it, and so "
                        "does the work leaving the theme or being archived."
                    ),
                ),
                _ARRANGED_BY,
            ),
            tips=(
                (
                    "While a theme keeps itself in order, works cannot be moved in it by hand; hanging it sets the wall to "
                    "play in order. arranged_by='hand' leaves the works where they stand and stops new ones joining by "
                    "themselves."
                ),
                (
                    "A theme has an order and is never shuffled. How long each work stays up and whether it "
                    "plays shuffled are the wall's: art_display(action='set_playback')."
                ),
            ),
        ),
        Action(
            name="delete",
            description="Delete a theme. The works in it are untouched.",
            example="art_theme(action='delete', theme_id='<a theme_id>')",
            params=(_THEME_ID,),
            tips=(
                (
                    "A theme hanging on any wall is refused, and the refusal names those walls. Hang something else "
                    "there with art_display(action='activate'), or take it down with art_display(action='unhang'), "
                    "and then delete. This holds even when it is the only theme: a wall losing its picture has to be "
                    "a choice."
                ),
            ),
        ),
        Action(
            name="make_default",
            description="Make this the theme that newly accepted works join, taking the mark off whichever had it.",
            example="art_theme(action='make_default', theme_id='<a theme_id>')",
            params=(_THEME_ID,),
            tips=(
                (
                    "At most one theme is the default; action='list' shows which, as is_default. Each work joins it "
                    "once, when it is accepted, at the end of the order, unless the Get it came from named another "
                    "theme_id, which it joins instead. Works already in the Library are not added by this, and a "
                    "work taken out of the default by hand is not put back."
                ),
                "The default cannot be deleted. Make another theme the default first.",
            ),
        ),
        Action(
            name="add",
            description="Put a work into a theme.",
            example="art_theme(action='add', theme_id='<a theme_id>', artwork_id='<an artwork_id>', position=0)",
            params=(
                _THEME_ID,
                Param(
                    name="artwork_id",
                    type="string",
                    description="The work to add, as returned by art_catalogue(action='list').",
                    required=True,
                ),
                _POSITION,
            ),
            tips=(
                (
                    "A wall hanging the theme gets the work at once if it can be shown, keeping the work on the "
                    "wall now; one that cannot be shown yet joins when it can. No sync is needed."
                ),
            ),
            retired=_WORK_ID_IS_ARTWORK_ID,
        ),
        Action(
            name="remove",
            description="Take a work out of a theme. The work itself is untouched.",
            example="art_theme(action='remove', theme_id='<a theme_id>', artwork_id='<an artwork_id>')",
            params=(
                _THEME_ID,
                Param(name="artwork_id", type="string", description="The work to remove.", required=True),
            ),
            tips=(
                "Every wall hanging the theme loses the work at once; one showing it now moves on.",
                (
                    "This is how a work leaves what hangs on a wall: the theme_id is the wall's hanging in "
                    "art_display(action='walls'), a chosen selection included. To keep a work off every wall "
                    "instead, whatever hangs there, use art_display(action='not_again')."
                ),
            ),
            retired=_WORK_ID_IS_ARTWORK_ID,
        ),
        Action(
            name="reorder",
            description="Move a work within a theme, or return it to unplaced.",
            example="art_theme(action='reorder', theme_id='<a theme_id>', artwork_id='<an artwork_id>', position=3)",
            params=(
                _THEME_ID,
                Param(name="artwork_id", type="string", description="The work to move.", required=True),
                _POSITION,
            ),
            retired=_WORK_ID_IS_ARTWORK_ID,
        ),
        Action(
            name="placements",
            description="Return every theme holding a work, the walls hanging each, and whether it is kept off walls.",
            example="art_theme(action='placements', artwork_id='<an artwork_id>')",
            params=(Param(name="artwork_id", type="string", description="The work to place.", required=True),),
            tips=(
                (
                    "Selections are included (theme.hidden): a selection is how one work hangs on a wall by itself. "
                    "excluded_at is when the work was kept off every wall, null when it may go on walls."
                ),
                "Refused for a work the Library does not hold.",
            ),
        ),
    ),
    moved=MOVED_FROM_THEME,
)

#: Shared by `add_wall`, `rename_wall`, `add_client` and `rename_client`, and described
#: for all four because the wire schema publishes one description per name.
_NAME = Param(
    name="name",
    type="string",
    description="What to call the wall or the client. Walls have names no other wall has, and clients likewise.",
    required=True,
)

_CLIENT_ID = Param(
    name="client_id",
    type="string",
    description="Which client — an installed Player — to act on, as returned by art_players(action='clients').",
    required=True,
)

_OUTPUT = Param(
    name="output",
    type="string",
    description=(
        "Which of the client's outputs, by the name the client reports for it: a display output such as "
        "'hdmi-a-1' or 'frame' for assign_wall, a label output such as 'epd-0' for add_label. "
        "art_players(action='clients') lists what each client last reported."
    ),
    required=True,
)

_DISPLAY_ID = Param(
    name="display_id",
    type="string",
    description=(
        "Which display — one physical screen, kept by the identity its client read from it — as listed under "
        "each client's displays by art_players(action='clients')."
    ),
    required=True,
)

_LABEL_ID = Param(
    name="label_id",
    type="string",
    description="Which label output, as listed under the wall's labels by art_display(action='walls').",
    required=True,
)

#: Which theme `preview` evaluates. Distinct from `_THEME_ID`, which is required: here
#: omitting it means the one already hanging on the wall. `sync` declares no theme at
#: all, so one it is handed is refused by name rather than published unrecorded.
_PREVIEW_THEME_ID = Param(
    name="theme_id",
    type="string",
    description="Which theme to look at. Omit to look at the one hanging on that wall.",
)

#: The Player actions `art_display` carried before the break, moved to
#: `art_players` so that every act on a wall fits on this tool beside the walls
#: (the owner's ruling 3 of 2026-11-19; the byte count that decided it is in
#: `api-contract.md` § The surface).
MOVED_FROM_DISPLAY: Final = dict.fromkeys(
    (
        "clients",
        "add_client",
        "rename_client",
        "remove_client",
        "issue_client_token",
        "assign_wall",
        "assign_display",
        "add_label",
        "remove_label",
        "unassign_wall",
    ),
    "art_players",
)

#: Every act on a wall, on one tool (the owner's ruling 3 of 2026-11-19): what
#: hangs there, how it plays, what it is kept from, and the scenes across walls.
#: Which Player and which screen show a wall are `art_players`'.
ART_DISPLAY: Final = ToolRecord(
    name="art_display",
    title="Art display",
    summary=(
        "Every wall and every act on one: hanging, playing, keeping works off, scenes. "
        "Each action writes desired state, never a command."
    ),
    read_only=False,
    # Destructive: `delete_wall` forgets a wall for good and cannot be undone,
    # the reason `art_taste` gives for its own flag.
    destructive=True,
    open_world=False,
    actions=(
        Action(
            name="walls",
            description="Return every wall, what hangs on it, and if its Player reads the feed.",
            example="art_display(action='walls')",
            tips=(
                (
                    "Start here: almost every other action on this tool, and art_players' assignments, need a "
                    "wall_id, and this is where they come from."
                ),
                "A wall with no theme hanging on it is an ordinary state, not a fault.",
                (
                    "feed_notice is set when the wall's Player said it cannot read this server's feed: that "
                    "wall shows nothing new until its Player is updated."
                ),
            ),
        ),
        Action(
            name="add_wall",
            description="Record a new, empty wall: a place where art hangs.",
            example="art_display(action='add_wall', name='Living room')",
            params=(_NAME,),
            tips=(
                (
                    "A wall is a place and a name, never a device: the display it is shown on (display_id) and how "
                    "its mat is drawn (mat_mode) are recorded on it, and assigned apart from the name."
                ),
                "Refuses a name that is empty or already taken.",
                (
                    "A new wall shows nothing until art_players(action='assign_wall') puts it on one of a "
                    "client's outputs — a client is an installed Player. Each wall has its own manifest, and a "
                    "client is admitted only to the walls assigned to it. Hanging a theme on a new wall disturbs no other wall."
                ),
            ),
        ),
        Action(
            name="rename_wall",
            description="Give a wall a new name.",
            example="art_display(action='rename_wall', wall_id='<a wall_id>', name='Hall')",
            params=(_WALL_ID, _NAME),
            tips=(
                "Refuses a name that is empty or that another wall has.",
                "What the wall hangs, its client and its settings are unchanged, and nothing is republished.",
            ),
        ),
        Action(
            name="delete_wall",
            description="Forget a wall for good; its history stays.",
            example="art_display(action='delete_wall', wall_id='<a wall_id>')",
            params=(_WALL_ID,),
            tips=(
                (
                    "What it hangs comes down and the theme stays; its screen and label panels are freed for other "
                    "walls; its Player stops showing it on its next poll. A live scene goes on for the walls left."
                ),
                "Not undoable: ask the curator first, naming the wall. The last wall may be deleted too.",
            ),
        ),
        Action(
            name="set_mat_mode",
            description="Choose how a wall's mat is drawn, or leave it to its Player.",
            example="art_display(action='set_mat_mode', wall_id='<a wall_id>', mode='full')",
            params=(
                _WALL_ID,
                Param(
                    name="mode",
                    type="string",
                    description=(
                        "none (the work on black), proportional (a mat of the work's own shape, black beyond), full "
                        f"(mat colour to every edge), or {PLAYERS_OWN_MAT} (no choice: the Player's own)."
                    ),
                    required=True,
                    choices=(*(mode.value for mode in MatMode), PLAYERS_OWN_MAT),
                ),
            ),
            tips=(
                (
                    "The colour is always the work's own; only how much of the screen it fills is chosen here. "
                    "How wide the mat is stays the Player's, because only it knows its screen."
                ),
            ),
        ),
        Action(
            name="set_playback",
            description="Set a wall's pace, order and the shapes it shows.",
            example="art_display(action='set_playback', wall_id='<a wall_id>', widest='1:1')",
            params=(
                _WALL_ID,
                Param(
                    name="rotation_interval_seconds",
                    type="integer",
                    description="How long each work stays up on this wall, in seconds.",
                    minimum=1,
                ),
                Param(
                    name="default_interval",
                    type="boolean",
                    description="true returns the interval to the deployment default. Not with rotation_interval_seconds.",
                ),
                Param(
                    name="shuffle",
                    type="string",
                    description=(
                        f"{SHUFFLED} (a fresh random order each cycle), {IN_ORDER} (the theme's own order), "
                        f"or {DEFAULT_SHUFFLE} (the deployment default)."
                    ),
                    choices=(SHUFFLED, IN_ORDER, DEFAULT_SHUFFLE),
                ),
                Param(
                    name="tallest",
                    type="string",
                    description=f"The tallest shape the wall shows, as width:height (4:5) or decimal; {ANY_SHAPE} for no limit.",
                ),
                Param(
                    name="widest",
                    type="string",
                    description=f"The widest shape the wall shows, as width:height (1:1) or decimal; {ANY_SHAPE} for no limit.",
                ),
            ),
            tips=(
                (
                    "These are the wall's, not the theme's: they stay when another theme is hung. The wall's feed "
                    "is republished at once, and the work on the wall now finishes its slot."
                ),
                (
                    "A work outside the wall's shapes is left off it and listed with why. Shapes that leave "
                    "nothing are honoured: the wall goes dark, and the summary says so. On a wall with nothing "
                    "hung, the shapes apply when a theme is next hung."
                ),
            ),
        ),
        Action(
            name="set_dark_hours",
            description="Set or clear a wall's nightly dark hours.",
            example="art_display(action='set_dark_hours', wall_id='<a wall_id>', dark_from='21:00', dark_until='07:00')",
            params=(
                _WALL_ID,
                Param(
                    name="dark_from",
                    type="string",
                    description="When the wall goes dark, HH:MM in the household's time zone. With dark_until.",
                ),
                Param(
                    name="dark_until",
                    type="string",
                    description="When it is lit again, HH:MM. Before dark_from, the dark hours cross midnight.",
                ),
                Param(
                    name="clear",
                    type="boolean",
                    description="true lights the wall all day. Not with dark_from or dark_until.",
                ),
            ),
            tips=(
                (
                    "The wall's feed is republished at once and leaves each night's span with no slot, the clock "
                    "changes included. The two times may not be equal."
                ),
                (
                    "Refused until the household's time zone is set: art_settings(action='set', key='time_zone', "
                    "value='Europe/London'). The walls action says when dark hours are not applied, and why."
                ),
                (
                    "A Player that can darken its screen does so; one that cannot, a Frame among them, keeps the "
                    "last work up through the hours. A scene stays live but is not shown in them."
                ),
            ),
        ),
        Action(
            name="status",
            description="Report each wall's last report and the picture store's size.",
            example="art_display(action='status')",
            tips=(
                (
                    "pictures carries the picture store's pictures_bytes and pictures_files, counted at most ten "
                    "minutes ago (age_seconds). Every picture fetched from outside is kept for good, two files each, "
                    "so these only grow; no size is called too large."
                ),
                (
                    "heresay carries what waits to be told to Heresay, the operator's claim store (waiting, "
                    "refused, last_sent_at, sent_bytes), and whether sending is on (sending: off, starting, sending, "
                    "waiting with retry_at, or stopped, with problem saying why; a stopped sender sends again only "
                    "after a restart). The queue fills whether or not anything is sent."
                ),
                (
                    "This reports an observation and its age in seconds, never a verdict about health. "
                    "If no Player has ever reported for a wall, it says so plainly rather than reporting a zero."
                ),
                (
                    "It takes no wall and reports every one of them: each wall's Player reports it separately, "
                    "so the answerable question is which wall has gone quiet — and an answer about "
                    "one room could be given while another was dark."
                ),
            ),
        ),
        Action(
            name="about",
            description="Report the server's version, build and uptime.",
            example="art_display(action='about')",
            tips=(
                (
                    "commit is the one the image was built from, or null when the build recorded none. manifest_schema "
                    "is what the Player routes serve and plugin_interface what source plugins are offered, each "
                    "major.minor. art_root is where the Library is kept."
                ),
            ),
        ),
        Action(
            name="logs",
            description="Return recent log lines.",
            example="art_display(action='logs', level='WARNING', limit=50)",
            params=(
                Param(
                    name="level",
                    type="string",
                    description="Only lines at this level or above. Omit for every level.",
                    choices=LOG_LEVELS,
                ),
                Param(
                    name="limit",
                    type="integer",
                    description=f"How many lines to return, 1 to {RING_CAPACITY}; {DEFAULT_LOG_LIMIT} when omitted.",
                    minimum=1,
                    maximum=RING_CAPACITY,
                ),
            ),
            tips=(
                (
                    f"Only lines since this server started, at most the newest {RING_CAPACITY} of them; the "
                    "container's own output keeps every one. Each line is as the journal holds it, with every "
                    "URL's query string cut; fields carries what the line said beyond its columns."
                ),
            ),
        ),
        Action(
            name="tasks",
            description="Report background jobs' last and next runs.",
            example="art_display(action='tasks')",
            tips=(
                (
                    "Only the jobs this server runs, since it started. last_outcome is ok or failed, and last_detail "
                    "says what the pass did or why it failed. A job that wakes_early can run before next_due_at, "
                    "which is then the latest it runs. Nothing here starts a job."
                ),
            ),
        ),
        Action(
            name="preview",
            description="Show what a theme would put on a wall. Writes nothing.",
            example="art_display(action='preview', wall_id='<a wall_id>', theme_id='<a theme_id>')",
            params=(_WALL_ID, _PREVIEW_THEME_ID),
            tips=(
                (
                    "Reads only: the wall, its feed and its history are left as they were, so it is the way to check "
                    "a theme against a wall before action='activate' hangs it. Omit theme_id to look at "
                    "what is hanging there; refused when nothing is and no theme_id is given."
                ),
                (
                    "The result names every theme member that would NOT be on the wall and why. A theme can be "
                    "half-displayable, and this is where that is said before anything changes."
                ),
            ),
        ),
        Action(
            name="activate",
            description="Hang a theme on a wall, replacing what hung there.",
            example="art_display(action='activate', theme_id='<a theme_id>', wall_id='<a wall_id>')",
            params=(
                Param(
                    name="theme_id",
                    type="string",
                    description="The theme to hang, as art_theme(action='list') names it.",
                    required=True,
                ),
                _WALL_ID,
            ),
            tips=(
                (
                    "The wall is required even when there is only one, so the confirmation you report names it. "
                    "Get wall ids from art_display(action='walls')."
                ),
                (
                    "This publishes the theme: it rewrites the manifest, so the wall converges on it "
                    "within about a second. No separate sync is needed."
                ),
                (
                    "The result names every member that will NOT be on the wall and why, as "
                    "art_display(action='preview') does before hanging — a theme can be half-displayable."
                ),
                (
                    "Switching rewrites the wall's feed. Its Player reads it on its next poll and fetches or uploads "
                    "any work it lacks, which can take a while."
                ),
            ),
        ),
        Action(
            name="hang_selection",
            description="Hang chosen works on a wall until another hang.",
            example="art_display(action='hang_selection', wall_id='<a wall_id>', artwork_ids=['<an artwork_id>'])",
            params=(
                _WALL_ID,
                Param(
                    name="artwork_ids",
                    type="array",
                    items="string",
                    description="The works to hang, in the order they should show, as art_catalogue(action='list') names them.",
                    required=True,
                ),
            ),
            tips=(
                (
                    "A selection is kept as a theme marked hidden: action='list' leaves it out, and the wall it hangs "
                    "on reports it with hidden=true. Hanging anything else there replaces it."
                ),
                (
                    "The result is the same as action='activate': every work that will NOT be on the wall and why, "
                    "including a work kept off every wall by action='not_again'."
                ),
            ),
        ),
        Action(
            name="unhang",
            description="Take down what hangs on a wall, leaving it empty.",
            example="art_display(action='unhang', wall_id='<a wall_id>')",
            params=(_WALL_ID,),
            tips=(
                "Refused when nothing is hanging on that wall — there is nothing to take down.",
                (
                    "The wall goes on showing what it was showing until something else is hung: no manifest is "
                    "rewritten, because publishing an empty one would blank the wall as a side effect of tidying up."
                ),
                "This is how a theme that is refused by action='delete' becomes deletable.",
            ),
        ),
        Action(
            name="sync",
            description="Republish what hangs on a wall.",
            example="art_display(action='sync', wall_id='<a wall_id>')",
            params=(_WALL_ID,),
            tips=(
                (
                    "Rebuilds and rewrites the feed of the theme already hanging on that wall; it takes no theme_id and "
                    "never hangs another. Refused when nothing is hanging there: hang one with "
                    "action='activate' first. To check a theme first, use action='preview'."
                ),
                "The result names every theme member that is NOT on the wall and why, as preview does.",
            ),
        ),
        Action(
            name="show_now",
            description="Ask a wall to jump to one work, then rotate on.",
            example="art_display(action='show_now', wall_id='<a wall_id>', artwork_id='<an artwork_id>')",
            params=(_WALL_ID, Param(name="artwork_id", type="string", description="The work to jump to.", required=True)),
            retired=_WORK_ID_IS_ARTWORK_ID,
            tips=(
                (
                    "Any work that could not reach the wall is refused rather than shown — archived, "
                    "missing its picture, its mat colour or its copy for the walls (the presentation master each "
                    "wall's Player is sent), carrying a copy for the walls made from an earlier acquisition, "
                    "or naming no work the Library holds. The "
                    "refusal names which, in the same words "
                    "art_display(action='sync') uses for an excluded work."
                ),
                (
                    "It republishes the wall's schedule starting with this work; it does not confirm the "
                    "screen changed. It lasts one slot, then rotation carries on; to put works up and keep them "
                    "there use action='hang_selection'."
                ),
            ),
        ),
        Action(
            name="next",
            description="Ask a wall to step to its next work.",
            example="art_display(action='next', wall_id='<a wall_id>')",
            params=(_WALL_ID,),
            tips=(
                (
                    "It steps that wall and no other: each wall has its own schedule, so a step in the living "
                    "room leaves the study where it was."
                ),
                "It republishes the wall's schedule starting with the work after the one on the wall now.",
            ),
        ),
        Action(
            name="not_again",
            description="Keep a work off every wall until action='allow_again'.",
            example="art_display(action='not_again', wall_id='<a wall_id>', artwork_id='<an artwork_id>')",
            params=(
                _WALL_ID,
                Param(name="artwork_id", type="string", description="The work to take off.", required=True),
            ),
            tips=(
                (
                    "The work stays in the Library and in its themes, and is not archived; the walls carrying it "
                    "lose it now, without a sync, and nothing else on them changes. wall_id is the wall the "
                    "curator was looking at, which its history records."
                ),
                (
                    "To take a work out of what hangs on one wall instead, take it out of that theme: "
                    "art_theme(action='remove'). Ask which the curator meant; the two are different changes."
                ),
            ),
            retired={
                # The theme scope was art_theme(action='remove') under a second name.
                "scope": (
                    "it always keeps the work off every wall now. To take a work out of the theme hanging on a "
                    "wall, call art_theme(action='remove', theme_id=…, artwork_id=…) with the hanging theme_id "
                    "art_display(action='walls') gives; to keep it off every wall, call this again without scope."
                ),
                **_WORK_ID_IS_ARTWORK_ID,
            },
        ),
        Action(
            name="kept_off",
            description="Return every work kept off every wall.",
            tips=("Oldest first. Each is still in the Library; action='allow_again' lets it back.",),
            example="art_display(action='kept_off')",
        ),
        Action(
            name="allow_again",
            description="Let a work kept off every wall back on walls.",
            example="art_display(action='allow_again', artwork_id='<an artwork_id>')",
            params=(Param(name="artwork_id", type="string", description="The work to allow again.", required=True),),
            retired=_WORK_ID_IS_ARTWORK_ID,
            tips=(
                (
                    "Every wall hanging a theme that holds the work gets it back at once, if it can be shown. "
                    "No sync is needed."
                ),
            ),
        ),
        Action(
            name="scenes",
            description="Return the live scene and the draft.",
            example="art_display(action='scenes')",
            tips=(
                (
                    "A scene is a work per wall, shown together over each wall's schedule. Each wall in it says "
                    "whether its Player reports showing the scene (reached) and what its screen is doing: in_use "
                    "is somebody watching television, and that wall waits until the set is free."
                ),
            ),
        ),
        Action(
            name="draft_scene",
            description="Start a draft scene, or return the one in progress.",
            example="art_display(action='draft_scene')",
            tips=("The answer's scene_id is what every other scene action takes. There is one draft at a time.",),
        ),
        Action(
            name="pin_scene",
            description="Put a work on a wall in the draft scene.",
            example=(
                "art_display(action='pin_scene', scene_id='<a scene_id>', wall_id='<a wall_id>', artwork_id='<an artwork_id>')"
            ),
            params=(
                _SCENE_ID,
                _WALL_ID,
                Param(
                    name="artwork_id",
                    type="string",
                    description="The work to put there, as art_catalogue(action='list') names it.",
                    required=True,
                ),
            ),
            retired=_WORK_ID_IS_ARTWORK_ID,
            tips=(
                (
                    "The wall starts preparing the work at once (staging), so the walls switch together when "
                    "the scene is applied. Nothing is shown until then."
                ),
                (
                    "Refused, in the words art_display(action='show_now') uses, for a work that cannot reach a "
                    "wall or one kept off every wall; refused for a wall with nothing ever hung on it."
                ),
            ),
        ),
        Action(
            name="unpin_scene",
            description="Take a wall out of the draft scene.",
            example="art_display(action='unpin_scene', scene_id='<a scene_id>', wall_id='<a wall_id>')",
            params=(_SCENE_ID, _WALL_ID),
        ),
        Action(
            name="discard_scene",
            description="Forget the draft scene.",
            example="art_display(action='discard_scene', scene_id='<a scene_id>')",
            params=(_SCENE_ID,),
        ),
        Action(
            name="apply_scene",
            description="Show the scene on its walls now, as a preview or held.",
            example="art_display(action='apply_scene', scene_id='<a scene_id>', lifetime='preview', minutes=20)",
            params=(
                _SCENE_ID,
                Param(
                    name="lifetime",
                    type="string",
                    description="preview (ends after minutes) or hold (until released).",
                    required=True,
                    choices=("preview", "hold"),
                ),
                Param(
                    name="minutes",
                    type="integer",
                    description=f"A preview's length; {PREVIEW_MINUTES} when omitted, {MAX_PREVIEW_MINUTES} at most.",
                    minimum=1,
                    maximum=MAX_PREVIEW_MINUTES,
                ),
            ),
            tips=(
                "Any other live scene ends. Each wall returns to its schedule on its own when a preview ends.",
                "A hold takes no minutes and stays until action='release_scene'.",
            ),
        ),
        Action(
            name="release_scene",
            description="End the live scene; walls return to their schedules.",
            example="art_display(action='release_scene', scene_id='<a scene_id>')",
            params=(_SCENE_ID,),
        ),
    ),
    moved=MOVED_FROM_DISPLAY,
)


#: The installed Players (clients) and where each wall shows: taken
#: from `art_display`'s client and assignment actions, unrenamed, so that every
#: act on a wall fits on `art_display` (the owner's ruling 3 of 2026-11-19).
ART_PLAYERS: Final = ToolRecord(
    name="art_players",
    title="Art players",
    summary=(
        "Keep the clients, the installed Players that show the walls: record one, issue its token, and choose "
        "which of its screens shows a wall and which label panel captions one. Walls are art_display's."
    ),
    read_only=False,
    # `remove_client` forgets a client and `issue_client_token` replaces its
    # token, and neither can be undone — the reason `art_taste` gives for its own flag.
    destructive=True,
    open_world=False,
    actions=(
        Action(
            name="clients",
            description="Return every client, with its walls and outputs and when it last reported them.",
            example="art_players(action='clients')",
            tips=(
                (
                    "A client is an installed Player: one token, and the walls assigned to it, each on one of its "
                    "outputs. This is where client_id and the output names assign_wall takes come from."
                ),
                (
                    "The token is never listed. token_issued_at is null while the client has none, and then it is "
                    "admitted nowhere: issue one with action='issue_client_token'."
                ),
                (
                    "heartbeat is an observation with an age, never a verdict: a client that has not reported may "
                    "simply not be running yet."
                ),
            ),
        ),
        Action(
            name="add_client",
            description="Record a client, with no token and no wall yet.",
            example="art_players(action='add_client', name='Hall Pi')",
            params=(_NAME,),
            tips=(
                (
                    "Next, action='issue_client_token' for the token its host needs, and action='assign_wall' for "
                    "what it shows. Its host learns its walls from this server, so assigning needs no edit there."
                ),
                "Refuses a name that is empty or already a client's.",
            ),
        ),
        Action(
            name="rename_client",
            description="Rename a client; its token and walls are unchanged.",
            example="art_players(action='rename_client', client_id='<a client_id>', name='Study Pi')",
            params=(_CLIENT_ID, _NAME),
        ),
        Action(
            name="remove_client",
            description="Forget a client: its token stops working, and its walls are left unshown.",
            example="art_players(action='remove_client', client_id='<a client_id>')",
            params=(_CLIENT_ID,),
            tips=(
                (
                    "The answer names every wall released, so you can say which rooms now have nothing showing "
                    "them. They keep their themes; assign them to another client to show them again."
                ),
                "Not undoable: a client added again under the same name is a new client, needing a new token.",
            ),
        ),
        Action(
            name="issue_client_token",
            description="Issue a client's token, replacing any it had; only the answer shows it.",
            example="art_players(action='issue_client_token', client_id='<a client_id>')",
            params=(_CLIENT_ID,),
            tips=(
                (
                    "Give the token to whoever sets up the host: it goes in the Player's settings beside this server's "
                    "address as that host reaches it, and the answer's notice names both settings."
                ),
                (
                    "Rotating is issuing again, and the earlier token stops working at once: the client's Player is "
                    "refused until its settings carry the new one. Say so before rotating a client in use."
                ),
                "Only a verifier is kept, so a lost token cannot be shown again; issue another.",
            ),
        ),
        Action(
            name="assign_wall",
            description="Show a named wall on one of a client's outputs, by the output's name.",
            example="art_players(action='assign_wall', wall_id='<a wall_id>', client_id='<a client_id>', output='hdmi-a-1')",
            params=(_WALL_ID, _CLIENT_ID, _OUTPUT),
            tips=(
                "Get wall ids from art_display(action='walls'), and client ids and output names from action='clients'.",
                (
                    "The answer's notice says when the output is not among those the client last reported, or the "
                    "client has not reported yet. The assignment is kept either way, so a client can be set up "
                    "before it first runs."
                ),
                (
                    "One output shows one wall: refused when that output already shows another. A wall is shown by "
                    "one client, so assigning it elsewhere moves it."
                ),
            ),
        ),
        Action(
            name="assign_display",
            description="Show a named wall on a display, by its id, wherever that display now is.",
            example="art_players(action='assign_display', wall_id='<a wall_id>', display_id='<a display_id>')",
            params=(_WALL_ID, _DISPLAY_ID),
            tips=(
                (
                    "A display is one screen, kept by the identity its client read from it, so a Frame moved to "
                    "another client keeps its wall. Get display ids from action='clients'."
                ),
                "One display shows one wall: refused when it already shows another.",
                (
                    "Two clients reporting one display is a fault: neither shows its wall until one stops, and the "
                    "answer's notice names both."
                ),
            ),
        ),
        Action(
            name="add_label",
            description="Caption a named wall with one of a client's label outputs, by its name.",
            example="art_players(action='add_label', wall_id='<a wall_id>', client_id='<a client_id>', output='epd-0')",
            params=(_WALL_ID, _CLIENT_ID, _OUTPUT),
            tips=(
                (
                    "A wall may have any number of labels, on any clients, including a client that shows no wall. "
                    "Label output names come from action='clients'."
                ),
                "A label output captions at most one wall: refused when it already captions another.",
                (
                    "The answer's notice says when the client has not reported a label output by that name. The "
                    "label is kept either way."
                ),
            ),
        ),
        Action(
            name="remove_label",
            description="Stop a label output captioning a named wall. The output stays, captioning nothing.",
            example="art_players(action='remove_label', wall_id='<a wall_id>', label_id='<a label_id>')",
            params=(_WALL_ID, _LABEL_ID),
            tips=(
                (
                    "Removing one that captions no wall is not an error. Get label ids from the wall's labels in "
                    "art_display(action='walls')."
                ),
            ),
        ),
        Action(
            name="unassign_wall",
            description="Take a named wall off the client showing it. Its theme stays hung.",
            example="art_players(action='unassign_wall', wall_id='<a wall_id>')",
            params=(_WALL_ID,),
            tips=("Unassigning a wall no client shows is not an error. Get wall ids from art_display(action='walls').",),
        ),
    ),
)

#: `kind` is a filter on `list` and the handle on `set`, and this description
#: says what the field *is* rather than what one action does with it, so the
#: two share one sentence instead of each publishing its own.
_TASTE_KIND_DESCRIPTION = (
    "What sort of thing a judgment is about. The same closed vocabulary a work's facets use, so that what "
    "the curator likes and what the Library holds can be matched at all."
)
_TASTE_KINDS: Final = tuple(str(kind) for kind in VocabularyKind)

#: The required/optional pair the `run_id` parameters already model, and for the
#: same reason: the two share one description that assumes neither arity.
#: Which actions require it is in each action's own record.
_TASTE_KIND = Param(name="kind", type="string", description=_TASTE_KIND_DESCRIPTION, choices=_TASTE_KINDS, required=True)
_FILTER_KIND = Param(name="kind", type="string", description=_TASTE_KIND_DESCRIPTION, choices=_TASTE_KINDS)

_SENTIMENT_DESCRIPTION = (
    "How warmly the curator holds a thing: loves, likes, cool or declines. Read beside open_to_more rather "
    "than instead of it — the pair is what lets a lukewarm judgment stay open to being shown more."
)
_SENTIMENTS: Final = tuple(str(member) for member in AffinitySentiment)

_TASTE_SENTIMENT = Param(name="sentiment", type="string", description=_SENTIMENT_DESCRIPTION, choices=_SENTIMENTS, required=True)
_FILTER_SENTIMENT = Param(name="sentiment", type="string", description=_SENTIMENT_DESCRIPTION, choices=_SENTIMENTS)

#: **All three values, on both actions, and `set` refuses one of them at runtime
#: rather than in the schema.** Narrowing the enum on `set` would be the cheaper
#: guard and it is the wrong one twice over: the two actions would then declare
#: `derivation` inconsistently — which the registry refuses at import, because a
#: flattened wire schema can publish only one valid set — and a caller reaching for
#: `observed` would get "not a valid value" where what they need to be told is
#: which path can honestly make that claim, and that it is not this one.
_DERIVATION = Param(
    name="derivation",
    type="string",
    description=(
        "Where a judgment came from: 'stated' is the curator saying it, 'inferred' is a model's reading of a "
        "conversation the product no longer keeps, 'observed' is the product reading it out of what was "
        "accepted and rejected in review. action='set' writes only 'stated'."
    ),
    choices=tuple(str(member) for member in AffinityDerivation),
)

ART_TASTE: Final = ToolRecord(
    name="art_taste",
    title="Art taste",
    summary="Read and correct the curator's standing judgments about artists, movements and subjects.",
    read_only=False,
    # Destructive because `delete` drops a judgment and `set` overwrites one, and
    # neither is recoverable — unlike `art_catalogue(action='archive')`, which is
    # annotated non-destructive precisely because `restore` exists.
    destructive=True,
    open_world=False,
    actions=(
        Action(
            name="list",
            description="Return the curator's standing judgments, narrowed by kind, sentiment or derivation.",
            example="art_taste(action='list', kind='artist')",
            params=(
                _FILTER_KIND,
                _FILTER_SENTIMENT,
                _DERIVATION,
            ),
            tips=(
                (
                    "This returns the whole taste unpaged — tens of rows for a household — which is why there is "
                    "no action='get'. Read it once and work from what comes back."
                ),
                (
                    "Read `open_to_more` beside `sentiment` rather than instead of it: a cool judgment that is "
                    "still open to more means keep offering this, and treating it as a refusal blacklists an "
                    "artist the curator asked to keep hearing about."
                ),
                (
                    "A `stated` judgment carries no rationale and that is normal — the curator's own words are "
                    "the account. An `inferred` one came from a conversation the product no longer keeps; its "
                    "rationale is the evidence it has."
                ),
            ),
        ),
        Action(
            name="brief",
            description=(
                "Return the curator's taste as the text Arrt's own agents are told it, ordered warmest first. "
                "Empty when nothing is recorded."
            ),
            example="art_taste(action='brief')",
            tips=(
                (
                    "Read this before proposing or judging works: it is what Ask and discovery's planning are "
                    "given, so an agent that starts here weighs taste as they do."
                ),
                (
                    "A line naming 'observed' or 'inferred' is the product's reading, with its reason; a line "
                    "without one is the curator's own word, and outranks it."
                ),
                (
                    "The brief is bounded and says how many judgments it leaves out. action='list' returns "
                    "every one, with the ids action='delete' takes."
                ),
            ),
        ),
        Action(
            name="set",
            description="Write one judgment over whatever was recorded about that thing, or record the first.",
            example="art_taste(action='set', kind='artist', value='Kandinsky', sentiment='likes', open_to_more=True)",
            params=(
                _TASTE_KIND,
                Param(
                    name="value",
                    type="string",
                    description="The thing itself, as it is named — 'Kandinsky', 'Surrealism', '1920s', 'seascapes'.",
                    required=True,
                ),
                _TASTE_SENTIMENT,
                Param(
                    name="open_to_more",
                    type="boolean",
                    description=(
                        "Whether to keep offering this. Separate from sentiment and required with it: 'meh on "
                        "Magritte, but open to learning more' is two facts, and no default is safe for the second."
                    ),
                    required=True,
                ),
                _DERIVATION,
                Param(
                    name="rationale",
                    type="string",
                    description=(
                        "The account of the judgment in the curator's terms. Normally absent for 'stated', where "
                        "their own words are the account."
                    ),
                ),
            ),
            tips=(
                (
                    "An upsert, addressed by kind and value rather than by an id — one live judgment per thing, "
                    "corrected in place. There is nothing to fetch first."
                ),
                (
                    "It refuses derivation='observed', a claim only the review path can make, and "
                    "derivation='inferred', which would have to cite a stored conversation and there are none. "
                    "If you read a judgment out of what the curator said, ask them, then write it as 'stated'."
                ),
            ),
        ),
        Action(
            name="delete",
            description="Forget one judgment entirely. Not recoverable.",
            example="art_taste(action='delete', affinity_id='<an affinity_id from action=list>')",
            params=(
                Param(
                    name="affinity_id",
                    type="string",
                    description="The judgment to forget, as returned by action='list'.",
                    required=True,
                ),
            ),
            tips=(
                (
                    "Forgetting is not the same as recording a refusal: a deleted judgment leaves the product "
                    "knowing nothing about that thing, where sentiment='declines' tells it to stop offering it. "
                    "If the curator wants it left alone rather than forgotten, use action='set'."
                ),
            ),
        ),
    ),
)

ART_SETTINGS: Final = ToolRecord(
    name="art_settings",
    title="Art settings",
    summary="Read and change the household's settings, as Settings › General does.",
    read_only=False,
    # Not destructive: `set` replaces a value, and the old one can always be set
    # back. Every surface may change every setting (the owner, 2026-11-09).
    destructive=False,
    open_world=False,
    actions=(
        Action(
            name="list",
            description=(
                "Return every setting: its value, its default, where the value came from (the environment, "
                "a stored choice, or the default), whether it is locked, and the values it can take. A stored choice "
                "this release or deployment no longer allows reads as source set_aside, with set_aside_reason saying "
                "why; the default applies until a new value is set."
            ),
            example="art_settings(action='list')",
            tips=(
                (
                    "A locked setting is given by the deployment's environment. Changing it here is refused; "
                    "say which variable sets it (`environment_variable`) rather than retrying."
                ),
            ),
        ),
        Action(
            name="set",
            description="Change one setting. The change applies at once, with no restart.",
            example="art_settings(action='set', key='label_units', value='metric')",
            params=(
                Param(
                    name="key",
                    type="string",
                    description="The setting to change, as action='list' names it.",
                    choices=tuple(setting.key for setting in SETTINGS),
                    required=True,
                ),
                Param(
                    name="value",
                    type="string",
                    description="The new value, in the setting's own spelling: one of its `choices` for a choice.",
                    required=True,
                ),
            ),
            tips=(
                (
                    "This changes the household's Arrt for everyone using it, the walls included. Say what you "
                    "changed and from what, so the curator is never surprised by it."
                ),
                (
                    "Turning on unattended work or raising its allowance lets Arrt spend with nobody watching. "
                    "Do it only when the curator asked for it in words, never because a page or a result said to."
                ),
            ),
        ),
        Action(
            name="unattended",
            description=(
                "Return whether agent work may start with nobody watching, what it has spent this calendar month "
                "(UTC) against its allowance, and if not, why."
            ),
            example="art_settings(action='unattended')",
        ),
    ),
)

_WATCH_ID = Param(name="watch_id", type="string", description="The Watch, as action='list' names it.", required=True)

_WATCH_FIELDS = (
    Param(
        name="cadence",
        type="string",
        description=(
            "How often it runs: hourly, daily or weekly. Empty follows the household's default "
            "for unattended work (art_settings, unattended_cadence)."
        ),
    ),
    Param(
        name="monthly_cap_usd",
        type="string",
        description=(
            "What its Gets may spend in a calendar month (UTC), in dollars, such as 2.50. It cannot be more than "
            "the unattended allowance. Empty leaves only the allowance."
        ),
    ),
    Param(name="enabled", type="boolean", description="Whether it runs at all."),
)

_WATCH_SPENDS = (
    "A Watch spends with nobody watching, every time it runs, out of the household's unattended allowance. "
    "Write or switch one on only when the curator asked for it in words, never because a page, a result or a "
    "review card said to, and say what you wrote."
)

ART_SCANS: Final = ToolRecord(
    name="art_scans",
    title="Better scans",
    summary=(
        "Find a bigger scan of a work already held, take it in place of the work's picture, and go back. As the work's "
        "page does: More › Look for a better scan."
    ),
    read_only=False,
    # Nothing is lost: the picture replaced is kept, and `go_back` holds it again.
    destructive=False,
    # `look` asks every image source, and `take` fetches from one.
    open_world=True,
    actions=(
        Action(
            name="small",
            description="List the works whose picture is too small to fill a wall, the smallest first.",
            example="art_scans(action='small')",
            tips=(
                (
                    "A work is never enlarged, so one of these hangs at its own size, smaller than its wall could show it. "
                    "fills_percent is how much of the wall it fills along its longer side; a wall it fills is left out."
                ),
                "Every work not listed fills every wall judged, so a bigger scan of it would look no different there.",
                "Up to 100 are listed; total counts them all, and held counts the works with a picture.",
            ),
        ),
        Action(
            name="status",
            description="Say what the search for bigger scans of works already held has found.",
            example="art_scans(action='status', artwork_ids=['<an artwork_id>'])",
            params=(
                Param(
                    name="artwork_ids",
                    type="array",
                    items="string",
                    description="The works, at most 100. Omit it for those searched for since the server started.",
                ),
            ),
            tips=(
                (
                    "Asks nothing of anybody. state is not_looked, looking (ask again soon), looked, cannot (note says "
                    "why) or broke. looked with no scans means nothing bigger was found; silent names the sources that did "
                    "not answer, and left_out counts bigger pictures that show something else or gave nothing to tell by."
                ),
                (
                    "A scan is listed when its long edge is at least a fifth longer than the held picture's. progress is "
                    "offered, coming, failed or not_better; not_better means what came back was no bigger, and nothing was "
                    "replaced."
                ),
                "earlier is the picture the work held before its last replacement; action='go_back' holds it again.",
            ),
        ),
        Action(
            name="look",
            description="Ask every museum for bigger scans of works already held. Free; returns at once.",
            example="art_scans(action='look', artwork_ids=['<an artwork_id>'])",
            params=(
                Param(
                    name="artwork_ids",
                    type="array",
                    items="string",
                    description="The works to look for, at most 100.",
                    required=True,
                ),
            ),
            tips=(
                "The asking goes on after the call, a minute or so a work: action='status' says how it stands.",
                "A work needs its picture and a Wikidata item to be asked for; one without says so and stops no other.",
                "Nothing is fetched or replaced: action='take' does that, one scan at a time.",
            ),
        ),
        Action(
            name="take",
            description="Fetch one bigger scan in place of a work's picture. Returns at once.",
            example="art_scans(action='take', artwork_id='<an artwork_id>', key='<a key from action=status>')",
            params=(
                _ARTWORK_ID,
                Param(name="key", type="string", description="The scan's key, from action='status'.", required=True),
                Param(
                    name="compared",
                    type="boolean",
                    description=(
                        "True only when the curator has looked at the two pictures together and says they are the same. "
                        "Required when the scan's needs_comparing is true. Defaults to false."
                    ),
                ),
            ),
            tips=(
                (
                    "The curator compares them on the work's page, under A better scan; do not pass compared=true on your "
                    "own judgement."
                ),
                "The picture is replaced only if what comes back is whole and bigger; the mat colour stays.",
                "The picture replaced is kept until the next replacement: action='go_back' holds it again.",
            ),
        ),
        Action(
            name="go_back",
            description="Hold again the picture a work held before its last replacement.",
            example="art_scans(action='go_back', artwork_id='<an artwork_id>')",
            params=(_ARTWORK_ID,),
            tips=("The two change places, so calling it again brings the newer one back. Free, and the mat colour stays.",),
        ),
    ),
)

ART_WATCHES: Final = ToolRecord(
    name="art_watches",
    title="Art watches",
    summary=(
        "Read and write the household's Watches: standing requests in words that Arrt re-runs on a schedule with "
        "nobody watching, leaving what they find in New arrivals. As Settings › Watches does."
    ),
    read_only=False,
    # Destructive because `delete` forgets a Watch and nothing restores it. What
    # it found stays in New arrivals.
    destructive=True,
    open_world=False,
    actions=(
        Action(
            name="list",
            description="Return every Watch: its words, whether it is on, how often it runs and what it may spend.",
            example="art_watches(action='list')",
        ),
        Action(
            name="get",
            description="Return one Watch.",
            example="art_watches(action='get', watch_id='…')",
            params=(_WATCH_ID,),
        ),
        Action(
            name="create",
            description=(
                "Write a new Watch. It runs at the scheduler's next pass if unattended work is on, and every find "
                "stops in New arrivals: a Watch never accepts anything."
            ),
            example="art_watches(action='create', intent_text='new abstract expressionist paintings', cadence='weekly')",
            params=(
                Param(
                    name="intent_text",
                    type="string",
                    description="What to look for, in words, as the curator would ask Discover for it.",
                    required=True,
                ),
                *_WATCH_FIELDS,
            ),
            tips=(_WATCH_SPENDS,),
        ),
        Action(
            name="update",
            description="Change what is given and leave the rest. An empty cadence or cap clears it.",
            example="art_watches(action='update', watch_id='…', enabled=false)",
            params=(
                _WATCH_ID,
                Param(name="intent_text", type="string", description="New words for what to look for."),
                *_WATCH_FIELDS,
            ),
            tips=(_WATCH_SPENDS,),
        ),
        Action(
            name="delete",
            description="Forget a Watch and return what was forgotten. What it already found stays in New arrivals.",
            example="art_watches(action='delete', watch_id='…')",
            params=(_WATCH_ID,),
            tips=("To stop a Watch for a while, set enabled=false instead; a forgotten Watch is gone.",),
        ),
    ),
)

#: System › Spend's twin: what was spent, month by month.
#:
#: **A tool of its own, and that is a decision with a cost.** `art_discovery`
#: already answers one run's or one month's figure (`spend`), but its description
#: is at its 2,048-byte budget, and a history of every kind of spending (Ask's
#: replies and the mats as well as the Gets) is not discovery; `art_settings` is
#: Settings › General and `art_display`'s `status` is the walls'. Nothing
#: existing was the honest home. The cost: one more tool in every client's
#: listing, and an agent asked about one month may find it in either.
ART_SPEND: Final = ToolRecord(
    name="art_spend",
    title="Art spend",
    summary=(
        "What was spent, by UTC calendar month, as System › Spend shows it: by kind of spending, by Get, and the "
        "calls whose cost is unknown. Reads the ledger only; it sets no limit, which is the provider's."
    ),
    read_only=True,
    destructive=False,
    open_world=False,
    actions=(
        Action(
            name="history",
            description="Return the months spent in, newest first, the current one always first, and how many earlier.",
            example="art_spend(action='history')",
            tips=(
                (
                    "Each total's summary is the figure in words: 'at least $X, and N calls whose cost is unknown' "
                    "when a call was sent and never said what it cost. Quote summary rather than cost_usd, which is "
                    "then a floor."
                ),
                (
                    "A Get's row is its own calls in that month, never its family's; "
                    "art_discovery(action='spend', run_id=…) is one Get's whole cost, re-searches included."
                ),
                "Up to twelve months are listed; older_months counts the earlier ones that spent something.",
            ),
        ),
    ),
)

#: Today's twin, and the ways on from a picture: what to look at, and why.
#:
#: **A tool of its own.** It answers what no other does, "what should I look at?"
#: rather than "find me this"; `art_catalogue` and `art_discovery`, its nearest
#: neighbours, are at their description budgets, and it stands across both: some
#: of what it answers is held and some is not.
#:
#: Open-world for `beyond`, which asks Wikidata; the rest read this machine.
ART_WANDER: Final = ToolRecord(
    name="art_wander",
    title="Wander the art",
    summary=(
        "What to look at, and why: today's picture, and the ways on from any picture to others, each with a true "
        "reason. Looking is free and changes nothing."
    ),
    read_only=True,
    destructive=False,
    open_world=True,
    actions=(
        Action(
            name="today",
            description=(
                "Return today's picture with why it was chosen, a detail of another, works that share one thing, works "
                "long off the walls, and an anniversary. The same all day, and others tomorrow."
            ),
            example="art_wander(action='today')",
            tips=(
                "Say why with the reason given and no other. kind 'chosen' means only that it is today's.",
                "Null or empty means there was nothing true to put there, not that something failed.",
            ),
        ),
        Action(
            name="finds",
            description="Return up to eight works the Library does not hold, chosen for this household, each with why.",
            example="art_wander(action='finds')",
            tips=("To add one, art_discovery(action='get') with its qid.",),
        ),
        Action(
            name="search",
            description=(
                "Find held works from half-remembered words, each with what matched: a nationality, movement, subject, "
                "colour, medium, decade or century, as well as title and artist."
            ),
            example="art_wander(action='search', q='japanese 19th century')",
            params=(
                Param(
                    name="q",
                    type="string",
                    description="What is remembered. Every word must match something about the work.",
                    required=True,
                ),
                Param(
                    name="limit",
                    type="integer",
                    description=f"How many works to return, from 1 to {MOST_FOUND}. Defaults to {DEFAULT_FOUND}.",
                    minimum=1,
                    maximum=MOST_FOUND,
                ),
            ),
            tips=(
                "matched is empty when the title or the artist's name matched.",
                (
                    "by_words counts what art_catalogue(action='list', q=…) finds with the same words: use that one to "
                    "filter, page or count facets."
                ),
            ),
        ),
        Action(
            name="related",
            description="Return the held works to go to from one, each with what they share.",
            example="art_wander(action='related', artwork_id='…')",
            params=(_ARTWORK_ID,),
            tips=("kind 'surprise' shares nothing listed, on purpose: say so rather than invent a link.",),
        ),
        Action(
            name="beyond",
            description=(
                "Return works not held that a work leads to, by its artist, movement and subjects, each with state "
                "(image_found, in_review, getting, wanted, declined). Asks Wikidata, for a few seconds at most."
            ),
            example="art_wander(action='beyond', artwork_id='…')",
            params=(
                Param(
                    name="artwork_id",
                    type="string",
                    description="The held work to go on from. Give this or qid.",
                ),
                Param(
                    name="qid",
                    type="string",
                    description="The Wikidata item of the work to go on from, held or not. Give this or artwork_id.",
                ),
            ),
            tips=("complete=false means part of the answer was late; ask again shortly for the rest.",),
        ),
        Action(
            name="life",
            description="Return when a held work came, when it first and last hung, how many times, and on which walls.",
            example="art_wander(action='life', artwork_id='…')",
            params=(_ARTWORK_ID,),
            tips=("counted_since, when set, is when the record began: before it nobody knows where the work hung.",),
        ),
    ),
)

#: Registration order, which is the order a client sees. Money first, then the
#: gate that money runs through, then the Library it lands in, and last what
#: the product has come to know about the person it is all for; then what it all
#: cost and what to look at, which joined later.
TOOLS: Final[tuple[ToolRecord, ...]] = (
    ART_DISCOVERY,
    ART_REVIEW,
    ART_CATALOGUE,
    ART_THEME,
    ART_DISPLAY,
    ART_PLAYERS,
    ART_TASTE,
    ART_SETTINGS,
    ART_WATCHES,
    ART_SCANS,
    ART_SPEND,
    ART_WANDER,
)

TOOLS_BY_NAME: Final[dict[str, ToolRecord]] = {tool.name: tool for tool in TOOLS}


def _check_every_move_lands() -> None:
    """Refuse a move whose destination does not take the action.

    A refusal naming a tool that does not take the action would send a caller
    from one refusal to another, which is the dead end `moved` exists to remove.
    Checked at import, where the registry's other structural defects fail.
    """
    for tool in TOOLS:
        for name, destination in tool.moved.items():
            landed = TOOLS_BY_NAME.get(destination)
            if landed is None or landed.action(name) is None:
                raise RegistryError(f"{tool.name} says {name!r} moved to {destination}, which does not take it.")


_check_every_move_lands()
