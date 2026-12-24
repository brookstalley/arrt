"""Which image instance represents a candidate work, decided in one place.

A work usually has several instances and exactly one of them stands for it while
any unrejected instance meets the quality minimum. **Two states hold none**, and
`best()` below returns `None` for both: every instance rejected, and every
surviving instance too small to show without being asked for. The second is the
floor working rather than a gap — it is why acceptance refuses a work with no
selection instead of promoting one nobody chose. That ordering is asked for from
more than one
direction — a resolution attempt choosing the instance to present, and a curator
rejecting the one on offer, which has to fall through to the next — so it lives
here rather than being decided twice and differently.

**Confidence leads, because the two axes conflict and only one of them is about
being right.** `confidence` asks whether this is genuinely that work rather than
a detail crop, a study, a poster, or an "after"; `quality_score` asks how good
the file is. A gorgeous scan of the wrong painting is worse than a modest scan of
the right one, so quality only breaks ties. Which axis should dominate varies by
`source_class` — for a contemporary web image there is usually one instance and
the whole risk is that it is the wrong one — and that weighting arrives with the
engine that ranks instances at discovery time. What is fixed here is that there
is exactly one ordering, and that a caller never invents its own.

**What a scan shows comes before both.** Confidence is agreement of records, a title
and a maker, and a detail of a painting is confirmed by both as surely as the whole
of it. So a scan that shows the picture the work's page showed
(`CandidateImage.shows_picture`) goes before one nobody compared with it, and that
one before a scan that seems a detail or something else.
"""

from collections.abc import Callable, Iterable

from arrt.library.services.quality import Fit, QualityProfile
from arrt.persistence.discovery_records import CandidateImage, likeness_rank

#: Where a source stands in the deployment's preference order, lower preferred:
#: the image-source pool's `precedence`. Breaks a tie between instances that rank
#: level before the id does, so the stored selection agrees with phase 2's.
Precedence = Callable[[str], int]


def surviving(images: Iterable[CandidateImage], *, precedence: Precedence | None = None) -> list[CandidateImage]:
    """The instances still eligible, best first.

    A rejected instance is excluded from re-selection for its work — and only
    from that. The work itself stays eligible, which is the whole point of
    keeping instance suppression on a different key from work suppression:
    turning down a scan must never blacklist the painting.

    **Instances below the quality minimum are included here.** They are the
    alternates a review card offers, labelled with their size, and a curator may
    choose one. What they are excluded from is being chosen *for* the curator —
    see `best`.
    """
    return sorted((image for image in images if image.rejected_at is None), key=lambda image: _rank(image, precedence))


def below_minimum(image: CandidateImage, profile: QualityProfile) -> bool:
    """Whether this instance falls short of the quality profile's minimum.

    An instance whose dimensions were never recorded is **not** below it:
    "we do not know how big it is" and "we know it is too small" are different
    facts, and only the second justifies withholding it from selection. The
    engine that records instances refuses ones it cannot size, so this is the
    rule for rows that predate it rather than a path phase 2 produces.
    """
    if image.estimated_width is None or image.estimated_height is None:
        return False
    return profile.judge(width=image.estimated_width, height=image.estimated_height) is Fit.BELOW_MINIMUM


def _rank(image: CandidateImage, precedence: Precedence | None = None) -> tuple[int, float, int, float, int, str]:
    """Sort key: what it shows, then confidence, then quality, unscored last, then the source's preference, then id.

    Unscored is a separate term rather than a stand-in number, so the ordering
    does not quietly depend on what range quality scores happen to use. A source
    the order does not name ranks after every named one. The id is last so the
    same set never comes back in two different orders.
    """
    return (
        likeness_rank(shows_picture=image.shows_picture),
        -image.confidence,
        0 if image.quality_score is not None else 1,
        -(image.quality_score or 0.0),
        _preference(image.provider, precedence),
        image.id,
    )


def _preference(provider: str, precedence: Precedence | None) -> int:
    if precedence is None:
        return 0
    try:
        return precedence(provider)
    except ValueError:
        # A source no longer wired, on a row recorded when it was.
        return 1_000_000


def best(
    images: Iterable[CandidateImage], *, profile: QualityProfile | None = None, precedence: Precedence | None = None
) -> CandidateImage | None:
    """The instance that should represent the work, or None if none may be chosen.

    **An instance below the quality minimum is never chosen automatically**,
    which is why the profile comes in. Passing none means "no minimum applies"
    and is what a caller with no deployment profile to hand gets — the ranking,
    and nothing withheld.

    Returning `None` when every survivor is below the minimum is the specified
    outcome, not a gap: such a work holds no selection and is reported
    `unresolved`, which keeps a wall of postage stamps from being assembled
    silently while leaving every instance on the card for a curator who wants one
    anyway.
    """
    ranked = surviving(images, precedence=precedence)
    eligible = [image for image in ranked if not below_minimum(image, profile)] if profile is not None else ranked
    return eligible[0] if eligible else None
