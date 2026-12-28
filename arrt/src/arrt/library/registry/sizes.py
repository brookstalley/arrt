"""Whether a work's size, as a registry records it, can be believed.

The owner ruled that whatever reads a size or a date from the registry checks it for
plausibility before relying on it (`procurement-corpus.md` § Gaps, 4): Wikidata holds
sizes swapped, wrong and mis-scaled. A size that fails is unknown, not used with a doubt.

**Every reader of a size passes through here**: the page of a work not held
(`services/registry_works.py`), the label of one that is (`services/fact_sweep.py`), and
the comparing of a scan with its picture (`services/likeness.py`). A year is checked where
the client reads it (`wikidata.plausible_year`). A size cannot be, because what tells
swapped sides is the work's picture, and how large that is is another question, of Commons.
"""

import logging
import math
from typing import Final

from arrt.library.forms import WorkForm
from arrt.library.registry import RegistryImageSize

log = logging.getLogger(__name__)

#: How far a work's shape (height over width) may differ from its picture's
#: before the size is doubted, as a factor either way. Measured 2026-10-05: 14
#: well-recorded works, a photograph with its frame among them, were within
#: 1.034; the corpus's two known-bad sizes were 2.27 (*Whaam!*, row 33) and about
#: 100 (*Tête Dada*, row 12) off. A picture that is a detail or an installation
#: view fails too, which costs a true size its showing, not a wrong one.
SHAPE_TOLERANCE: Final[float] = 1.25

#: The sides a work can have, in centimetres: a miniature's half centimetre to a
#: panorama's 120 m (the Racławice Panorama is 114 m long).
SMALLEST_CM: Final[float] = 0.5
LARGEST_CM: Final[float] = 12_000.0

#: How much longer than wide a work can be, either way. A Chinese handscroll
#: runs to about 21 : 1; *Tête Dada* as Wikidata records it is 210 : 1.
MOST_ELONGATED: Final[float] = 50.0


def plausible_size(
    height_cm: float | None, width_cm: float | None, picture: RegistryImageSize | None, *, form: WorkForm = WorkForm.UNSAID
) -> tuple[float | None, float | None]:
    """A registry's size for a work, or `(None, None)` when it is not believable.

    Each side must be one a work can have (`SMALLEST_CM`, `LARGEST_CM`); with both,
    the work no more elongated than any is (`MOST_ELONGATED`), and, where its
    picture's size is known, its shape that picture's within `SHAPE_TOLERANCE`.
    Swapped sides fail the last, and a side entered in the wrong unit fails one
    of the first two. Doubt about either side withdraws both, since a height
    beside a mis-scaled width would be read as the pair it was entered as.

    **An object's picture says nothing of its shape**: it is a photograph from one
    side, on whatever the thing stands on. So with `form` an object, only the bounds
    are held to.
    """
    sides = [side for side in (height_cm, width_cm) if side is not None]
    if any(not SMALLEST_CM <= side <= LARGEST_CM for side in sides):
        return None, None
    if height_cm is None or width_cm is None:
        return height_cm, width_cm
    if max(height_cm, width_cm) / min(height_cm, width_cm) > MOST_ELONGATED:
        return None, None
    if picture is not None and form is not WorkForm.OBJECT:
        disagreement = abs(math.log((height_cm / width_cm) / (picture.height / picture.width)))
        if disagreement > math.log(SHAPE_TOLERANCE):
            return None, None
    return height_cm, width_cm


def believed_size(
    qid: str,
    height_cm: float | None,
    width_cm: float | None,
    picture: RegistryImageSize | None,
    *,
    form: WorkForm = WorkForm.UNSAID,
) -> tuple[float | None, float | None]:
    """`plausible_size` of the work `qid`, for a reader that tells somebody the size: one that fails is logged."""
    believed = plausible_size(height_cm, width_cm, picture, form=form)
    if believed != (height_cm, width_cm):
        log.info(
            "an implausible size from Wikidata is treated as unknown",
            extra={"event": "registry.size_implausible", "qid": qid, "height_cm": height_cm, "width_cm": width_cm},
        )
    return believed
