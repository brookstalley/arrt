"""The accessibility baseline, asserted against the stylesheets rather than claimed.

WCAG 2.1 AA is a recorded decision for this surface, and "AA contrast verified"
is exactly the kind of sentence that is true on the day it is written and false
three token edits later. So the check reads the real token values out of
`app.css` and computes the ratios: a colour nudged to look nicer fails the suite
instead of quietly failing a reader. Every other stylesheet (`styles/`) is read for
what it may not do, which is name a colour of its own.

**Two floors, deliberately, and the difference is not a loophole.** WCAG 1.4.11
governs the parts of a component needed to *identify* it — a control's boundary,
a state indicator — at 3:1. It does not govern a decorative rule between a card
and the page, and holding one to a control's floor would put a hard line around
every picture on a surface whose whole constraint is that chrome recedes behind
the artwork. `--border` is that decorative rule and is unchecked; controls use
`--border-strong`, which is checked.
"""

import re
from pathlib import Path

import pytest
from stylesheets import TOKENS, stylesheets

from arrt.http.pages import STATIC_DIR
from arrt.library.services.quality import Fit
from arrt.persistence.discovery_records import ResolutionStatus, Verdict, WorkProvenance
from arrt.persistence.records import ArtworkStatus

#: Normal text. Nothing on this surface is large enough to claim the 3:1 relief
#: AA gives text at 18.66px bold or 24px regular, so every pair is held to 4.5.
TEXT_CONTRAST_FLOOR = 4.5

#: Control boundaries and state indicators, per WCAG 1.4.11.
UI_CONTRAST_FLOOR = 3.0

TEXT_TOKENS = ("text-strong", "text", "text-muted")
SURFACES = ("surface-0", "surface-1", "surface-2")


def _balanced_block(css: str, header: str, *, start: int = 0) -> tuple[str, int, int]:
    """The text inside the balanced braces after `header`, and the span it occupies.

    Brace-counted rather than matched with a regex, and that is not fussiness.
    The first version of this file stripped the token blocks with two non-greedy
    regexes, and the second one **ate three quarters of the stylesheet**: the
    `:root` pattern removed the dark scheme's nested `:root` too, leaving the
    media query with a single closing brace, so the pattern hunting for `}` `}`
    ran on to the end of the file. Every rule after the token blocks then went
    unchecked, and the test suite was entirely green about it.
    """
    at = css.find(header, start)
    assert at != -1, f"app.css has no {header!r} block"
    opening = css.index("{", at)
    depth = 0
    for index in range(opening, len(css)):
        if css[index] == "{":
            depth += 1
        elif css[index] == "}":
            depth -= 1
            if depth == 0:
                return css[opening + 1 : index], at, index + 1
    raise AssertionError(f"unbalanced braces after {header!r} in app.css")


def _declared_colours(block: str) -> dict[str, str]:
    return dict(re.findall(r"--([\w-]+):\s*(#[0-9a-fA-F]{6})\s*;", block))


def _read_stylesheet() -> tuple[dict[str, dict[str, str]], str]:
    """The token values per colour scheme, and everything that is not a token block, of every file.

    The dark scheme is expressed as an override of the light one, which is how it
    is authored and how a browser resolves it — so it is read the same way here
    rather than as a second complete set that would silently pass while missing
    half its tokens.
    """
    css = TOKENS.read_text(encoding="utf-8")
    light_block, light_from, light_to = _balanced_block(css, ":root")
    dark_media, dark_from, dark_to = _balanced_block(css, "@media (prefers-color-scheme: dark)")
    dark_block, _, _ = _balanced_block(dark_media, ":root")

    light = _declared_colours(light_block)
    schemes = {"light": light, "dark": {**light, **_declared_colours(dark_block)}}
    # Cut the later span first, so removing it cannot shift the earlier one.
    first, second = sorted([(light_from, light_to), (dark_from, dark_to)])
    remainder = css[: first[0]] + css[first[1] : second[0]] + css[second[1] :]
    others = [path.read_text(encoding="utf-8") for path in stylesheets() if path != TOKENS]
    return schemes, "\n".join([remainder, *others])


def _luminance(hex_rgb: str) -> float:
    """Relative luminance, per WCAG 2.1's own definition."""
    value = hex_rgb.lstrip("#")
    channels = [int(value[index : index + 2], 16) / 255 for index in (0, 2, 4)]
    linear = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def _ratio(foreground: str, background: str) -> float:
    first, second = _luminance(foreground), _luminance(background)
    return (max(first, second) + 0.05) / (min(first, second) + 0.05)


SCHEMES, COMPONENT_RULES = _read_stylesheet()

TEXT_PAIRS = [(scheme, token, surface) for scheme in SCHEMES for token in TEXT_TOKENS for surface in SURFACES]
UI_PAIRS = [(scheme, "border-strong", surface) for scheme in SCHEMES for surface in SURFACES] + [
    (scheme, "focus", surface) for scheme in SCHEMES for surface in ("surface-0", "surface-1")
]


@pytest.mark.parametrize(("scheme", "token", "surface"), TEXT_PAIRS)
def test_every_text_colour_clears_aa_on_every_surface(scheme, token, surface):
    tokens = SCHEMES[scheme]
    ratio = _ratio(tokens[token], tokens[surface])
    assert ratio >= TEXT_CONTRAST_FLOOR, f"{scheme}: --{token} on --{surface} is {ratio:.2f}:1"


@pytest.mark.parametrize(("scheme", "token", "surface"), UI_PAIRS)
def test_every_control_boundary_clears_the_non_text_floor(scheme, token, surface):
    tokens = SCHEMES[scheme]
    ratio = _ratio(tokens[token], tokens[surface])
    assert ratio >= UI_CONTRAST_FLOOR, f"{scheme}: --{token} on --{surface} is {ratio:.2f}:1"


def _scrim(scheme: str) -> tuple[tuple[int, int, int], float]:
    """`--scrim` as authored, an RGB colour with an alpha, which the hex reader skips."""
    css = TOKENS.read_text(encoding="utf-8")
    light_block, _, _ = _balanced_block(css, ":root")
    dark_media, _, _ = _balanced_block(css, "@media (prefers-color-scheme: dark)")
    block = light_block if scheme == "light" else _balanced_block(dark_media, ":root")[0]
    found = re.search(r"--scrim:\s*rgb\((\d+)\s+(\d+)\s+(\d+)\s*/\s*(\d+)%\)\s*;", block)
    assert found, f"{scheme}: --scrim is not the rgb(r g b / a%) this test reads; has its form changed?"
    red, green, blue, alpha = (int(part) for part in found.groups())
    return (red, green, blue), alpha / 100


def _over(colour: tuple[int, int, int], alpha: float, ground: str) -> str:
    """The colour a translucent layer shows over an opaque ground, as hex."""
    under = [int(ground.lstrip("#")[index : index + 2], 16) for index in (0, 2, 4)]
    return "#" + "".join(f"{round(alpha * top + (1 - alpha) * bottom):02x}" for top, bottom in zip(colour, under, strict=True))


@pytest.mark.parametrize("scheme", ["light", "dark"])
@pytest.mark.parametrize("image", ["#ffffff", "#000000"])
def test_scrim_text_clears_aa_over_any_image(scheme, image):
    """Text laid on the scrim (a tile's caption over its artwork) reads over any picture.

    The scrim sits on an image nobody chose for contrast, so the pair is checked
    at the image's two extremes, the scrim composited over each, rather than over
    a surface token. The token pairs above never reached it, because the scrim is
    translucent and the token reader takes only opaque hex.
    """
    colour, alpha = _scrim(scheme)
    ground = _over(colour, alpha, image)
    ratio = _ratio(SCHEMES[scheme]["scrim-text"], ground)
    assert ratio >= TEXT_CONTRAST_FLOOR, f"{scheme}: --scrim-text on --scrim over {image} is {ratio:.2f}:1"


#: The semantic status tokens, each with the quiet ground it is read on.
#:
#: These landed with the palette and were consumed by nothing, so the pair
#: computation above — text tokens over surface tokens — never reached them and
#: `project-preferences.md` recorded them as hand-checked and ungoverned. The
#: masthead status indicator is the first component to read one, and this is what
#: closes that residue: `--good` on `--good-quiet` is a phrase a curator reads,
#: so it is held to the text floor like any other.
#:
#: `--crit` is here though nothing uses it yet, and deliberately. Its pair is a
#: fact about the palette rather than about the component, and the moment to find
#: out it does not clear is before something renders in it.
STATUS_PAIRS = [(scheme, token) for scheme in SCHEMES for token in ("good", "warn", "crit")]


@pytest.mark.parametrize(("scheme", "token"), STATUS_PAIRS)
def test_every_status_colour_clears_aa_on_its_own_quiet_ground(scheme, token):
    tokens = SCHEMES[scheme]
    ratio = _ratio(tokens[token], tokens[f"{token}-quiet"])
    assert ratio >= TEXT_CONTRAST_FLOOR, f"{scheme}: --{token} on --{token}-quiet is {ratio:.2f}:1"


@pytest.mark.parametrize(("scheme", "token"), STATUS_PAIRS)
def test_every_status_colour_clears_aa_on_the_page_ground(scheme, token):
    """The masthead's status is its words in the state's colour, straight on the
    page's ground, with no tinted box of its own to lean on."""
    tokens = SCHEMES[scheme]
    ratio = _ratio(tokens[token], tokens["surface-0"])
    assert ratio >= TEXT_CONTRAST_FLOOR, f"{scheme}: --{token} on --surface-0 is {ratio:.2f}:1"


#: What is written on the card beside a hung work, which is paper by day and dimmed
#: with the room by night, and is no surface of the app's own.
CARD_PAIRS = [(scheme, token) for scheme in SCHEMES for token in ("card-text", "card-muted")]


@pytest.mark.parametrize(("scheme", "token"), CARD_PAIRS)
def test_every_ink_on_the_wall_card_clears_aa(scheme, token):
    tokens = SCHEMES[scheme]
    ratio = _ratio(tokens[token], tokens["card"])
    assert ratio >= TEXT_CONTRAST_FLOOR, f"{scheme}: --{token} on --card is {ratio:.2f}:1"


def test_the_accent_is_legible_both_as_text_and_beneath_its_own_label():
    """The accent is read two ways — as a link, and as a button someone reads text on."""
    for scheme, tokens in SCHEMES.items():
        assert _ratio(tokens["accent"], tokens["surface-1"]) >= TEXT_CONTRAST_FLOOR, scheme
        assert _ratio(tokens["accent-text"], tokens["accent"]) >= TEXT_CONTRAST_FLOOR, scheme


def test_both_schemes_define_every_token_the_light_one_does():
    """A dark scheme missing a token inherits a light one, which is how a dark page grows a white card."""
    light, dark = SCHEMES["light"], SCHEMES["dark"]
    carried = {token for token in light if light[token] == dark[token]}
    assert not carried, f"these colours are not overridden for dark: {sorted(carried)}"


def test_the_client_names_no_colour_outside_the_token_set():
    """A literal colour in a component rule is a colour nobody can check.

    Every value the contrast tests read lives in the two token blocks, so a
    colour written directly into a component rule is invisible to them — which is
    exactly how an unreviewed colour reaches a page whose accessibility is
    "verified". Hex, `rgb()` and `hsl()` all count: the elevation tokens are
    authored as `rgb()` with alpha, so checking only hex would leave the one
    syntax already in use unguarded.
    """
    literals = re.findall(r"#[0-9a-fA-F]{3,8}\b|\b(?:rgba?|hsla?)\s*\(", COMPONENT_RULES)
    assert not literals, f"colours written outside the token blocks: {literals}"


def test_the_rules_that_check_was_run_against_are_most_of_the_stylesheet():
    """The check above is only as good as what it was pointed at.

    Its first version cut three quarters of the file away before looking and
    reported clean, which is indistinguishable from a real pass. So the span that
    survives the cut is asserted directly: the token blocks are a small part of
    this stylesheet, and every component rule must still be in what gets scanned.
    """
    css = TOKENS.read_text(encoding="utf-8")
    assert len(COMPONENT_RULES) > len(css) * 0.5, "the token-block cut removed most of the stylesheet"
    for selector in (".card-image", ".badge", ":is(button, a).action", "nav.sidebar a", ".skip-link", ":focus-visible"):
        assert selector in COMPONENT_RULES, f"{selector} is not in the text the colour check reads"
    others = [path for path in stylesheets() if path != TOKENS]
    assert others, "only app.css was found, so nothing in styles/ is being read"
    for path in others:
        assert path.read_text(encoding="utf-8") in COMPONENT_RULES, f"{path.name} is not in the text the colour check reads"


#: Every axis a badge expresses, as the states one badge slot chooses between.
#:
#: **Derived from the enums, not written out.** A hardcoded tuple is complete on
#: the day it is typed and cannot fail in the direction these tests exist to
#: catch: a state added to the client with no block of its own leaves the tuple
#: untouched and the suite green, because the guard's scope would be the tuple
#: rather than what the client can emit. Every enum here is closed by its own
#: docstring, so growing one is exactly the event that should turn this red.
#:
#: The ordinary case of an axis is excluded wherever the client draws no badge
#: for it — `accepted` on catalogue status, `proposed` on provenance, `pending`
#: on the verdict. The absence is how that case is shown, and a badge on every
#: card makes the states that matter harder to pick out rather than easier.
#:
#: Grouped by axis rather than pooled, because "no two look alike" is only true
#: *within* one.
BADGE_AXES = {
    #: `unknown` is the client's own state for a work with no fit verdict, and it
    #: belongs to no enum — which is why it is a literal. `meets_minimum` draws
    #: no badge at all (the owner's ruling, 2026-10-08), so it has no rule to need.
    "size": [str(fit) for fit in Fit if fit is not Fit.MEETS_MINIMUM] + ["unknown"],
    "catalogue status": [str(status) for status in ArtworkStatus if status is not ArtworkStatus.ACCEPTED],
    "provenance": [str(provenance) for provenance in WorkProvenance if provenance is not WorkProvenance.PROPOSED],
    #: `resolutionBadge` writes `badge-${resolution_status}`. Without this row a
    #: sixth `ResolutionStatus` is forced by `test_client_vocabulary.py` to supply
    #: a glyph and a sentence, gets no signal that a block is owed, and falls
    #: through to the base `.badge` — which is `border: 1px solid`, pixel-identical
    #: to `.badge-resolved`. Two states of one axis then paint alike.
    "resolution": [str(status) for status in ResolutionStatus],
    #: The axis the accessibility decision names outright: "accept/reject in a
    #: candidate grid needs a non-colour indicator".
    "verdict": [str(verdict) for verdict in Verdict if verdict is not Verdict.PENDING],
    #: States of an image instance rather than of a work, and the client's own —
    #: the scan a verdict would accept on, and one already turned down. They sit
    #: side by side on an alternate's row.
    "instance": ["on_offer", "refused"],
}


@pytest.mark.parametrize("axis", sorted(BADGE_AXES))
def test_every_state_a_badge_can_carry_has_a_block_of_its_own(axis):
    """Two states sharing a class paint identically and drift together.

    An archived work and a below-floor work are unrelated judgements — one is
    catalogue status, the other is display fit — so a colour change intended for
    one must not silently reach the other.
    """
    for state in BADGE_AXES[axis]:
        assert f".badge-{state}" in COMPONENT_RULES, f"the {state} badge has no block of its own"


@pytest.mark.parametrize("axis", sorted(BADGE_AXES))
def test_no_two_states_of_one_axis_are_pixel_identical(axis):
    """A block of its own is not the same thing as a look of its own.

    The guard above is satisfied by an empty rule, and an empty rule paints
    exactly like the base `.badge`. That is not hypothetical on this surface: the
    accessibility decision requires accept and reject to be told apart *without*
    colour, so the two must differ in border, weight or fill — and a block
    copy-pasted for a new verdict, with only the selector changed, would pass
    every other check here while making a rejection look like an acceptance in
    greyscale.

    **Every block for a state is read, in the order the stylesheet declares
    them**, and a later declaration of a property replaces an earlier one, as the
    cascade does for two rules of one selector. A state may be declared in more
    than one place (`.badge-wanted` is: once beside the other catalogue states,
    once beside the acquisition states), and comparing its first block alone
    compared part of what it paints.
    """
    seen = {}
    for state in BADGE_AXES[axis]:
        declarations = _painted(state, COMPONENT_RULES)
        assert declarations is not None, f".badge-{state} has no block"
        assert declarations, f".badge-{state} is an empty block, which paints as the base badge"
        clash = seen.get(declarations)
        assert clash is None, f"{axis}: .badge-{state} and .badge-{clash} are pixel-identical"
        seen[declarations] = state


def _painted(state: str, rules: str) -> frozenset[tuple[str, str]] | None:
    """What every `.badge-<state>` block in `rules` paints, later blocks winning; `None` when there is none.

    Declarations as a set, so reordering them is not a difference.
    """
    blocks = [match.group(1) for match in re.finditer(rf"\.badge-{re.escape(state)}\s*\{{([^}}]*)\}}", rules)]
    if not blocks:
        return None
    painted: dict[str, str] = {}
    for block in blocks:
        for part in block.split(";"):
            if part.strip():
                name, _, value = part.partition(":")
                painted[name.strip()] = value.strip()
    return frozenset(painted.items())


def test_a_state_declared_twice_is_read_as_the_cascade_paints_it():
    """The second block counts, and a property it repeats replaces the first block's."""
    rules = ".badge-x { border-style: dashed; border-color: red }\n.badge-y { }\n.badge-x { border-style: solid; }"

    assert _painted("x", rules) == {("border-style", "solid"), ("border-color", "red")}
    assert _painted("z", rules) is None


def test_the_stylesheet_the_test_read_is_the_one_the_server_serves():
    """Guards against this file quietly checking a stylesheet nothing sends.

    The pages module resolves the static directory that FastAPI mounts; reading
    through it rather than through a path spelled out here is what keeps the
    assertion pointed at the served file after someone moves it.
    """
    assert TOKENS.is_file()
    assert Path(__file__).parents[2] / "src" / "arrt" / "http" / "static" == STATIC_DIR
