"""What a work is made with, as few words as say it, out of a museum's own.

A museum writes a medium as a sentence ("Color screenprint on aluminum panel",
"Watercolor with graphite on ivory wove paper"), so no two works ever share one
and nothing could be said of what they have in common. This names the making
each sentence states, from a fixed list, and answers nothing for one it does
not know.
"""

import functools
import re
from collections.abc import Mapping
from typing import Final

#: Each making, and the words that state it. A name is given only for what the
#: words themselves say: a "gelatin silver print" is a photograph, and "mixed
#: media" is nothing at all.
_MAKINGS: Final[tuple[tuple[str, re.Pattern[str]], ...]] = tuple(
    (name, re.compile(words, re.IGNORECASE))
    for name, words in (
        ("Oil on canvas", r"\boil(?: paint)?(?:,? and [\w ]+)? on (?:\w+ ){0,3}canvas(?:es)?\b"),
        ("Oil on panel", r"\boil(?: paint)?(?:,? and [\w ]+)? on (?:\w+ )?panels?\b"),
        ("Tempera", r"\btempera\b"),
        ("Fresco", r"\bfrescoe?s?\b"),
        ("Encaustic", r"\bencaustic\b"),
        ("Acrylic", r"\bacrylics?\b"),
        ("Watercolor", r"\bwatercolou?rs?\b|\baquarelle\b"),
        ("Gouache", r"\bgouache\b"),
        ("Pastel", r"\bpastels?\b"),
        ("Charcoal", r"\bcharcoal\b"),
        ("Graphite", r"\bgraphite\b|\bpencils?\b"),
        ("Ink", r"^ink\b|\bink on\b|\b(?:brush|pen)\b.*\bink\b"),
        ("Collage", r"\bcollage\b"),
        ("Woodcut", r"\bwood-?cuts?\b|\bwood-?block prints?\b"),
        ("Etching", r"\betchings?\b"),
        ("Engraving", r"\bengravings?\b"),
        ("Lithograph", r"\blithograph\w*\b"),
        ("Screenprint", r"\bscreen-?prints?\b|\bserigraph\w*\b|\bsilk-?screen\w*\b"),
        ("Photograph", r"\bphotograph\w*\b|\bgelatin silver\b|\balbumen\b|\bdaguerreotypes?\b|\bchromogenic\b|\bcyanotypes?\b"),
        ("Bronze", r"\bbronze\b"),
        ("Marble", r"\bmarble\b"),
        ("Ceramic", r"\bceramics?\b|\bearthenware\b|\bstoneware\b|\bporcelain\b|\bterra-?cotta\b|\bfaience\b"),
        ("Glass", r"\bglass\b"),
        ("Textile", r"\btapestr(?:y|ies)\b|\bweav(?:e|ing)\b|\bwoven (?:wool|silk|cotton|linen)\b|\bembroider\w*\b|\bquilts?\b"),
    )
)

#: Paint or paper named for a support is not what the work is made with: a
#: painting under glass is not glasswork.
_ASIDES: Final[re.Pattern[str]] = re.compile(r"\((?:[^()]*)\)|\b(?:under|behind|framed?|frames)\b.*$", re.IGNORECASE)

#: Above the works of any library this serves, so a listing reads each sentence once.
_REMEMBERED: Final[int] = 32_768


@functools.lru_cache(maxsize=_REMEMBERED)
def makings(medium: str | None) -> tuple[str, ...]:
    """What `medium` says the work was made with, in `_MAKINGS`' order; empty when it says nothing known."""
    if medium is None:
        return ()
    stated = _ASIDES.sub(" ", medium)
    return tuple(name for name, words in _MAKINGS if words.search(stated))


#: What a person calls a work made each way. An ink, a textile and glass are called by what they are.
_CALLED: Final[Mapping[str, str]] = {
    "Oil on canvas": "Painting",
    "Oil on panel": "Painting",
    "Tempera": "Painting",
    "Fresco": "Painting",
    "Encaustic": "Painting",
    "Acrylic": "Painting",
    "Watercolor": "Painting",
    "Gouache": "Painting",
    "Pastel": "Drawing",
    "Charcoal": "Drawing",
    "Graphite": "Drawing",
    "Ink": "Drawing",
    "Woodcut": "Print",
    "Etching": "Print",
    "Engraving": "Print",
    "Lithograph": "Print",
    "Screenprint": "Print",
    "Photograph": "Photograph",
    "Bronze": "Sculpture",
    "Marble": "Sculpture",
}
#: Oil on hardboard, on copper or on paper is a painting too, and no making of its own.
_OILS: Final[re.Pattern[str]] = re.compile(r"\boils?\b", re.IGNORECASE)


def called(medium: str | None) -> tuple[str, ...]:
    """What a person would call a work of this medium: a painting, a drawing, a print. More than one where it is, or none."""
    names = [_CALLED[making] for making in makings(medium) if making in _CALLED]
    if medium is not None and _OILS.search(medium):
        names.append("Painting")
    return tuple(dict.fromkeys(names))
