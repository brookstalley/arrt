"""One work as a registry knows it, for the page of a work the library may not hold.

Ruling 2 puts the library and the registry in one world: a work Wikidata lists
has a page here whether or not the library holds it, instead of a link out. The
page asks this by QID. A QID the library holds is answered with the works that
are it, so the page can send the curator to the library's own; one it does not
is answered with what the registry says, and with the library's artist for any
creator it holds, so the page can link there rather than out.

**Kept per work for a week, across restarts**, as the Artist page's half is: a
work's facts change rarely and a curator going back and forth between a work
and its artist should not wait on the network each time. A failure is not
kept, so the next visit asks again.

**Its picture's pixel size is asked of the registry too, and judged against
the quality profile**, which the review grid's verdict comes from too, so the
page and the review cannot disagree about one file. The size is kept per file,
as the work is per QID. Only Commons knows it, and Commons can be down while
the query service answers, so a failure to ask leaves the work known and its
size unknown, and is not kept. The verdict is on the file as Commons holds it:
a Get of a file wider than Commons' widest rendering fetches that rendering,
which judges the same wherever that rendering itself meets the minimum. A work
the library holds is not asked about: its page goes to the library's own, and
should not wait on Commons first.

**The work's size is checked for plausibility before the page shows it**
(`registry/sizes.py`), against its picture: one that fails is unknown, not shown
with a doubt.
Its year is checked where the client reads it (`wikidata.plausible_year`), so
the work arrives here with an implausible year already unknown.
"""

import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from enum import StrEnum
from functools import partial
from typing import Protocol

from arrt.library.registry import CommonsFile, Registry, RegistryImageSize, RegistryUnavailable, RegistryWork
from arrt.library.registry.sizes import believed_size
from arrt.library.services.artists import REGISTRY_KEPT_FOR, WantedItems, artist_ids_by_qid
from arrt.library.services.discovery import AskedFor
from arrt.library.services.quality import Fit, QualityProfile
from arrt.library.services.remembered import NOT_CONFIGURED_NOTE, REMEMBERED, answered, asked_again_in, checked_qid
from arrt.persistence.catalogue import CatalogueStore
from arrt.persistence.kept import JsonCodec, Kept, KeptAnswers

log = logging.getLogger(__name__)


class RegistryWorkState(StrEnum):
    """Why a registry work's page says what it says."""

    #: The registry answered with the work.
    KNOWN = "known"
    #: The registry was asked and has no such item.
    NOT_FOUND = "not_found"
    #: No registry is configured (`WIKIDATA_USER_AGENT` unset).
    NOT_CONFIGURED = "not_configured"
    #: The registry was asked and could not answer.
    UNAVAILABLE = "unavailable"


class AskedItems(WantedItems, Protocol):
    """What this page needs of discovery: which items are wanted, and what was asked for of one."""

    def asked_for(self, qid: str) -> AskedFor | None: ...


@dataclass(frozen=True, slots=True)
class RegistryWorkView:
    """A registry work's page: the work, or why there is none, and what the library holds of it."""

    state: RegistryWorkState
    #: A sentence for the curator when the state is not `KNOWN`.
    note: str | None = None
    known: RegistryWork | None = None
    #: The library's works in circulation that are this one, by QID. Answered
    #: whatever the registry is doing, because it is the library's to say.
    held: Sequence[str] = ()
    #: A wanted work names this item. Answered whatever the registry is doing,
    #: as `held` is, because it is the library's to say.
    wanted: bool = False
    #: The search of this item somebody asked for, while it goes on or what it
    #: found waits for them; None when nobody has, or it is over. Answered
    #: whatever the registry is doing, as `held` is.
    asked: AskedFor | None = None
    #: The library's artist for each creator it holds, by the creator's QID.
    artists: Mapping[str, str] = field(default_factory=dict)
    #: The work's own size, where the registry gives it and it is plausible
    #: (`plausible_size`): what the page may show, unlike `known`'s raw values.
    height_cm: float | None = None
    width_cm: float | None = None
    #: The pixel size of the work's picture, where it has one and Commons said.
    image_size: RegistryImageSize | None = None
    #: How that picture would meet this deployment's wall, beside its size.
    fit: Fit | None = None


class RegistryWorkService:
    """Ask the registry about one work, and say what the library holds of it."""

    def __init__(
        self, store: CatalogueStore, registry: Registry | None, *, kept: KeptAnswers, wanted: AskedItems, profile: QualityProfile
    ) -> None:
        self._store = store
        self._registry = registry
        self._wanted = wanted
        self._profile = profile
        # Named for the rule its titles and picture follow, as `ArtistService` does.
        self._kept: Kept[str, RegistryWork] = kept.namespace(
            "registry.work.looked_into",
            codec=JsonCodec(RegistryWork),
            max_age=REGISTRY_KEPT_FOR,
            size=REMEMBERED,
            sooner=lambda work: asked_again_in([work]),
        )
        self._sizes: Kept[str, RegistryImageSize] = kept.namespace(
            "registry.image_size", codec=JsonCodec(RegistryImageSize), max_age=REGISTRY_KEPT_FOR, size=REMEMBERED
        )

    def view(self, qid: str) -> RegistryWorkView:
        found = self.known(qid)
        if not found.held:
            found = replace(found, asked=self._wanted.asked_for(qid))
        known, registry = found.known, self._registry
        if known is None or registry is None:
            return found
        ours = artist_ids_by_qid(self._store)
        size = None if known.image is None or found.held else self._size(known.image, registry)
        height_cm, width_cm = believed_size(qid, known.height_cm, known.width_cm, size, form=known.form)
        return replace(
            found,
            artists={creator.qid: ours[creator.qid] for creator in known.creators if creator.qid in ours},
            height_cm=height_cm,
            width_cm=width_cm,
            image_size=size,
            fit=None if size is None else self._profile.judge(width=size.width, height=size.height),
        )

    def kept(self, qid: str) -> RegistryWork | None:
        """What the registry said of a work the last time it was asked, if that is still kept. Asks nothing."""
        return self._kept.last(qid)

    def known(self, qid: str, *, to_judge: bool = False) -> RegistryWorkView:
        """The work as the registry knows it, or why there is none, and what the library holds of it.

        `view` without the picture's size or the library's artists: what a
        look at the work needs, asked as often as the page polls, so it costs no
        more than reading the kept answer and the library's own rows.

        `to_judge` is for a reader about to decide something by the work's picture, once:
        an answer kept from when nobody could look into it is good enough to draw a page
        by and not for that, so the registry is asked again.
        """
        checked_qid(qid)
        held = tuple(self._store.circulating_ids_by_qid().get(qid, ()))
        wanted = qid in self._wanted.wanted_qids()
        if self._registry is None:
            return RegistryWorkView(
                state=RegistryWorkState.NOT_CONFIGURED,
                note=NOT_CONFIGURED_NOTE,
                held=held,
                wanted=wanted,
            )
        try:
            known = self._known(qid, self._registry, to_judge=to_judge)
        except RegistryUnavailable as exc:
            log.warning("Could not ask Wikidata about work %s: %s", qid, exc)
            return RegistryWorkView(
                state=RegistryWorkState.UNAVAILABLE,
                note="Wikidata could not be asked just now. Try again later.",
                held=held,
                wanted=wanted,
            )
        if known is None:
            return RegistryWorkView(
                state=RegistryWorkState.NOT_FOUND,
                note=f"Wikidata has no item {qid}. It may have been merged into another, or the address is mistyped.",
                held=held,
                wanted=wanted,
            )
        return RegistryWorkView(state=RegistryWorkState.KNOWN, known=known, held=held, wanted=wanted)

    def _size(self, image: CommonsFile, registry: Registry) -> RegistryImageSize | None:
        kept = self._sizes.get(image)
        if kept is not None:
            return kept
        try:
            size = registry.image_size(image)
        except RegistryUnavailable as exc:
            log.warning("Could not ask Commons how big %s is: %s", image, exc)
            return None
        if size is not None:
            # A missing file is not kept, as a missing item is not: it can be uploaded.
            self._sizes.put(image, size)
        return size

    def _known(self, qid: str, registry: Registry, *, to_judge: bool) -> RegistryWork | None:
        kept = self._kept.get(qid) if to_judge else None
        return answered(self._kept, qid, partial(registry.work, qid), afresh=kept is not None and kept.image_doubted is None)
