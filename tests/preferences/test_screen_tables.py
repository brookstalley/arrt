"""`information-architecture.md`'s per-screen tables describe the screens that exist.

The artifact describes the browser's screens in three per-screen tables —
§ Screen Inventory, § Information Hierarchy and § Screen States — plus a
one-sentence enumeration of the contextual screens in § Navigation Structure.
All four are supposed to agree with `app.js`'s route table, which is the surface's
own list of every screen it can show.

**This file exists because the rule that was supposed to hold them together is a
rule asking a human to read two lists against each other, and it has failed
three times in the same artifact.** § Information Hierarchy states it outright —
"One row here per screen in § Screen Inventory, and the agreement is the check" —
and the agreement was once restored only after the screens had shipped, when a
review put the two side by side; later a Run screen was routed and in none of the
three tables, and a § Screen States table claimed to assess every screen while
carrying seven of ten.

The drift is invisible in any one change. A change that adds a screen adds it where
the work is, and the artifact's tables are three scrolls away in a different
project's directory; nothing about that change's diff looks wrong. That is the class of
failure a test catches and a reading does not, which is why the rule keeps its
sentence — it still says what agreement *means* — and loses its job to this file.

It reads both sources rather than importing either, the technique
`test_plane_isolation.py` already uses, and it
lives in the root suite because the two files it compares are in two different
projects: `.prawduct/artifacts/` is the repository's and `app.js` is the
server's, and neither project's suite spans both.

The guard is proven able to fail below, in both directions, because a check
nobody has watched go red is a check nobody knows is wired up — and shipping an
unwatched check *here*, in the file whose whole subject is an unenforced rule,
would be the sharpest possible way to repeat the defect.
"""

import pathlib
import re
import sys

import pytest

REPOSITORY_ROOT = pathlib.Path(__file__).resolve().parent.parent.parent
ROUTE_TABLE = REPOSITORY_ROOT / "arrt" / "src" / "arrt" / "http" / "static" / "app.js"
ARTIFACT = REPOSITORY_ROOT / ".prawduct" / "artifacts" / "information-architecture.md"

#: The three tables, by the section heading each lives under. Every one of them
#: carries one row per screen, and the first column is the screen's name.
TABLE_SECTIONS = ("Screen Inventory", "Information Hierarchy", "Screen States")

#: What each route key is called in the artifact's prose.
#:
#: The two lists cannot be compared without it: the route table keys on
#: `collection` and the artifact writes "Works", because one is an address
#: that outlived a rename and the other is the name a curator reads. Declared
#: here rather than derived from the table's `page` labels, because contextual
#: screens carry no label to derive from.
#:
#: **A route with no entry here fails `test_every_route_has_a_name`**, so this
#: mapping cannot silently fall behind the route table the way the tables it
#: exists to check did. Adding a screen means adding a line here, and the test
#: says so when you have not.
SCREEN_NAMES = {
    "today": "Today",
    "discover": "Wander",
    "ask": "Ask",
    "walls": "Walls",
    "to_review": "New arrivals",
    "queue": "Queue",
    "history": "History",
    "wanted": "Wanted",
    "collection": "Works",
    "work": "Work",
    "search": "Search results",
    "get": "Get",
    "review": "Review",
    "theme": "Themes",
    "artist": "Artists",
    "topics": "Topics",
    "topic": "Topic",
    "settings": "Settings",
    "clients": "Players",
    "sources": "Sources",
    "watches": "Watches",
    "general": "General",
    "taste": "Taste",
    "health": "Status",
    "spend": "Spend",
    "tasks": "Tasks",
    "logs": "Logs",
}


def _without_comments(source: str) -> str:
    """`/* … */` and `//…` gone, their newlines kept so brace matching still works."""
    source = re.sub(r"/\*.*?\*/", lambda match: "\n" * match.group().count("\n"), source, flags=re.DOTALL)
    return re.sub(r"//[^\n]*", "", source)


def routes() -> dict[str, str]:
    """Every entry in `app.js`'s `ROUTES`, as `{key: its literal body}`.

    Brace-matched rather than line-matched: the entries carry comments between
    them and object literals inside them, and a regex over lines would either
    miss a key whose value wrapped or invent one from a comment. Only depth-1
    keys count, which is what makes a nested `{ … }` in an entry's body
    invisible here.

    Parsed rather than executed. Running the client's module to ask it would
    need a browser — `app.js` imports ten screens and calls `install()` at
    import time — and the point is to read what the file says.

    **Comments are stripped before anything is read, and that is load-bearing.**
    The table is heavily commented and the prose discusses the very keys this
    parses: a note once called `conversation` "contextual rather than a fourth
    destination:", which read as a field and made a contextual screen parse as a
    navigation entry. The note above it now says "rather than a page:", which
    would do the same to the `page:` key this file reads today.
    """
    source = _without_comments(ROUTE_TABLE.read_text(encoding="utf-8"))
    start = source.index("const ROUTES = {") + len("const ROUTES = ")
    depth = 0
    for offset in range(start, len(source)):
        if source[offset] == "{":
            depth += 1
        elif source[offset] == "}":
            depth -= 1
            if depth == 0:
                body = source[start + 1 : offset]
                break
    else:  # pragma: no cover - an unbalanced literal is a syntax error upstream
        raise AssertionError(f"{_relative(ROUTE_TABLE)} has an unbalanced ROUTES literal")

    found: dict[str, str] = {}
    depth = 0
    key = None
    entry_start = 0
    for offset, character in enumerate(body):
        if character == "{":
            if depth == 0:
                head = body[entry_start:offset]
                match = re.search(r"(\w+)\s*:\s*$", head)
                key = match.group(1) if match else None
            depth += 1
        elif character == "}":
            depth -= 1
            if depth == 0:
                if key is not None:
                    found[key] = body[entry_start:offset]
                entry_start = offset + 1
                key = None
    return found


def section(heading: str) -> str:
    """One `##` section's body, up to the next heading of the same level."""
    source = ARTIFACT.read_text(encoding="utf-8")
    match = re.search(rf"^## {re.escape(heading)}\s*$(.*?)(?=^## )", source, re.MULTILINE | re.DOTALL)
    assert match is not None, f"{_relative(ARTIFACT)} has no '## {heading}' section"
    return match.group(1)


def screens_in_table(heading: str) -> list[str]:
    """The first column of every data row of the table in a section.

    The header row and its `|---|` rule are dropped, and so is any emphasis the
    name carries: § Screen Inventory bolds its names and marks two of them
    `*(new)*`, and none of that is part of the screen's identity.
    """
    names = []
    for line in section(heading).splitlines():
        line = line.strip()
        if not line.startswith("|"):
            continue
        cell = line.split("|")[1].strip()
        if not cell or set(cell) <= {"-", ":"} or cell == "Screen":
            continue
        cell = re.sub(r"\*\([^)]*\)\*", "", cell)
        names.append(cell.replace("*", "").strip())
    return names


def contextual_screens() -> set[str]:
    """The names § Navigation Structure's `**Contextual:**` bullet enumerates.

    The sentence's shape is the contract this parses — a bullet beginning
    `- **Contextual:**` whose names run up to "are reached". Stated here because
    a rewrite that keeps the meaning and loses the shape turns this check off,
    and a check that silently stops checking is worse than the reading it
    replaced.
    """
    # Whitespace is collapsed before matching because the bullet wraps, and it
    # wraps *inside* the phrase being matched — "are\n  reached" is one span to
    # a reader and two lines to a regex.
    body = " ".join(section("Navigation Structure").split())
    match = re.search(r"- \*\*Contextual:\*\*(.*?)are reached", body)
    assert match is not None, "§ Navigation Structure has no '- **Contextual:** … are reached' sentence"
    # Drop the lead-in clause before the enumeration proper ("everything else.").
    sentence = match.group(1).rsplit(".", 1)[-1]
    return {name.strip() for name in re.split(r",|\band\b", sentence) if name.strip()}


def _relative(path: pathlib.Path) -> str:
    return str(path.relative_to(REPOSITORY_ROOT))


def test_both_sources_exist_to_be_compared():
    """The vacuity check: every assertion below passes trivially over a typo'd path."""
    assert ROUTE_TABLE.is_file(), f"nothing at {_relative(ROUTE_TABLE)} to read the routes from"
    assert ARTIFACT.is_file(), f"nothing at {_relative(ARTIFACT)} to read the tables from"


def test_the_route_table_parses():
    """A parser that silently matched nothing would make every check below green.

    Pinned against the sections' pages, in order, rather than a count: they are
    `information-architecture.md` § The *arr layout, the first of them is the
    product's home, and it is the part of this table that is not free to change
    quietly.
    """
    found = routes()
    assert {"walls", "collection", "discover"} <= set(found), (
        f"{_relative(ROUTE_TABLE)} parsed as {sorted(found)}, which is missing a page — " "the parser is reading the wrong thing"
    )
    pages = [key for key, body in found.items() if "page:" in body]
    assert pages == [
        "today",
        "discover",
        "ask",
        "topics",
        "collection",
        "artist",
        "theme",
        "to_review",
        "walls",
        "queue",
        "history",
        "wanted",
        "settings",
        "clients",
        "sources",
        "watches",
        "general",
        "taste",
        "health",
        "spend",
        "tasks",
        "logs",
    ], (
        f"the sections' pages are {pages}. § The *arr layout places each: the front of the house first, "
        "opening on Today, then what is behind Manage"
    )


def test_every_route_has_a_name():
    """`SCREEN_NAMES` covers the route table, so no screen falls out of the comparison."""
    unnamed = sorted(set(routes()) - set(SCREEN_NAMES))
    assert not unnamed, (
        f"{unnamed} are routed in {_relative(ROUTE_TABLE)} and have no entry in SCREEN_NAMES. "
        "Add one per screen — without it the screen is invisible to every check in this file"
    )
    unrouted = sorted(set(SCREEN_NAMES) - set(routes()))
    assert not unrouted, f"SCREEN_NAMES carries {unrouted}, which {_relative(ROUTE_TABLE)} does not route"


def test_every_page_is_named_as_the_sidebar_labels_it():
    """A section page's name here is the label the route table gives it.

    `SCREEN_NAMES` is written by hand, because contextual screens carry no label,
    so a page renamed in the route table kept its old name here and in the tables:
    Add New became Ask with every check in this file green. For a page, the label
    is the source of truth, so this reads it.
    """
    labelled = {
        key: match.group(1) for key, body in routes().items() if (match := re.search(r'page:\s*"([^"]+)"', body)) is not None
    }
    assert labelled, f"no page labels parsed from {_relative(ROUTE_TABLE)}; this check would pass vacuously"
    stale = {key: (SCREEN_NAMES.get(key), label) for key, label in labelled.items() if SCREEN_NAMES.get(key) != label}
    assert not stale, f"SCREEN_NAMES disagrees with the pages' labels (name here, label there): {stale}"


@pytest.mark.parametrize("heading", TABLE_SECTIONS)
def test_every_screen_has_a_row(heading: str):
    expected = {SCREEN_NAMES[key] for key in routes()}
    listed = set(screens_in_table(heading))

    missing = sorted(expected - listed)
    assert not missing, (
        f"§ {heading} has no row for {missing}, which {_relative(ROUTE_TABLE)} routes. "
        "A screen with no row is a screen the design does not describe"
    )


@pytest.mark.parametrize("heading", TABLE_SECTIONS)
def test_every_row_is_a_screen(heading: str):
    """The other direction: a row describing a screen that no longer exists.

    Its failure is quieter than the missing-row one and worse to read — prose
    describing a screen nobody can reach looks exactly like prose describing a
    screen you have not found yet.
    """
    expected = {SCREEN_NAMES[key] for key in routes()}
    extra = sorted(set(screens_in_table(heading)) - expected)
    assert not extra, (
        f"§ {heading} has rows for {extra}, which {_relative(ROUTE_TABLE)} does not route. "
        "Either the screen was removed and its row outlived it, or the row names it differently than SCREEN_NAMES does"
    )


def section_labels() -> dict[str, str]:
    """`app.js`'s `SECTIONS`, as `{key: the label the masthead or the sidebar shows}`."""
    source = _without_comments(ROUTE_TABLE.read_text(encoding="utf-8"))
    start = source.index("const SECTIONS = [")
    literal = source[start : source.index("];", start)]
    return dict(re.findall(r'\{\s*key:\s*"(\w+)",\s*label:\s*"([^"]+)"', literal))


def sidebar_pages() -> set[tuple[str, str]]:
    """Every page a section lists, as `(its section's label, its own label)`."""
    labels = section_labels()
    pages = set()
    for body in routes().values():
        section_key = re.search(r'section:\s*"(\w+)"', body)
        page = re.search(r'page:\s*"([^"]+)"', body)
        if section_key is not None and page is not None:
            pages.add((labels.get(section_key.group(1), section_key.group(1)), page.group(1)))
    return pages


def layout_rows() -> set[tuple[str, str]]:
    """The pages § The *arr layout's table places, as `(section, page)`.

    A page inside a section is written `| Section › **Page** |`; a section's own
    page, `| **Section** |`, sometimes with a note after it (`(home)`,
    `(its index)`), which is the section and the page at once.
    """
    source = ARTIFACT.read_text(encoding="utf-8")
    match = re.search(r"^## The \*arr layout\b[^\n]*$(.*?)(?=^## )", source, re.MULTILINE | re.DOTALL)
    assert match is not None, f"{_relative(ARTIFACT)} has no '## The *arr layout' section"
    rows = set()
    in_table = False
    for line in match.group(1).splitlines():
        if line.startswith("| Place |"):
            in_table = True
            continue
        if not in_table:
            continue
        if not line.startswith("|"):
            break
        cell = line.split("|")[1].strip()
        if set(cell) <= {"-", ":"}:
            continue
        if (inside := re.fullmatch(r"(.+?) › \*\*([^*]+)\*\*", cell)) is not None:
            rows.add((inside.group(1), inside.group(2)))
        elif (own := re.fullmatch(r"\*\*([^*]+)\*\*(?: \([^)]*\))?", cell)) is not None:
            rows.add((own.group(1), own.group(1)))
        else:
            raise AssertionError(f"§ The *arr layout has a row this parser cannot read: {cell!r}")
    return rows


def test_the_layout_table_lists_every_page_the_sidebar_lists():
    """Both directions, over every section, each page under the section it sits in.

    The three per-screen tables are checked above by name; § The *arr layout's
    table is the one place that says where each page sits and what it follows, so
    a page added to a section and left out of it is a page whose placement was
    never stated, a row for a page no section lists is a placement of nothing,
    and a page the table puts in another section than the client does is a
    placement that is not the one built.
    """
    listed = sidebar_pages()
    assert {
        ("Today", "Today"),
        ("Collection", "Works"),
        ("System", "Status"),
        ("System", "Spend"),
    } <= listed, f"the sections parsed as {sorted(listed)}: the parser read the wrong thing"
    rows = layout_rows()
    assert rows == listed, (
        f"§ The *arr layout places {sorted(rows - listed)} where the client does not, "
        f"and {_relative(ROUTE_TABLE)} lists {sorted(listed - rows)} that it does not place"
    )


def test_the_contextual_enumeration_matches_the_route_table():
    """A contextual screen is one reached from a section's page, and returns to it.

    Derived from the route table's own shape — an `opensFrom` and no `page` —
    rather than from a second hand-kept list.
    """
    contextual = {SCREEN_NAMES[key] for key, body in routes().items() if "opensFrom:" in body and "page:" not in body}
    assert contextual_screens() == contextual, (
        f"§ Navigation Structure enumerates {sorted(contextual_screens())}; "
        f"the route table's contextual screens are {sorted(contextual)}"
    )


class TestTheGuardCanFail:
    """Planted violations, both directions, over the real parsers.

    The route table is replaced and the artifact is left real, so each plant
    fails for the reason it names rather than for the drift the rest of this
    file is about. `sys.modules[__name__]` rather than a dotted string: there is
    no `__init__.py` under `tests/preferences/`, so a string target imports a
    *second* copy of this module and patches that one — which leaves these three
    passing on the real check's own failure and proves nothing.
    """

    def test_it_catches_a_table_missing_a_screen(self, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.setitem(SCREEN_NAMES, "invented", "Invented")
        monkeypatch.setattr(sys.modules[__name__], "routes", lambda: {"invented": "{ render: viewInvented }"})
        with pytest.raises(AssertionError, match="has no row for"):
            test_every_screen_has_a_row("Screen Inventory")

    def test_it_catches_a_row_for_a_screen_that_is_not_routed(self, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.setattr(sys.modules[__name__], "routes", lambda: {"walls": "{ page: 'Walls' }"})
        with pytest.raises(AssertionError, match="has rows for"):
            test_every_row_is_a_screen("Screen Inventory")

    def test_it_catches_a_route_nobody_named(self, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.setattr(sys.modules[__name__], "routes", lambda: {"walls": "{}", "unnamed": "{}"})
        with pytest.raises(AssertionError, match="no entry in SCREEN_NAMES"):
            test_every_route_has_a_name()

    def test_it_catches_a_contextual_enumeration_that_drifted(self, monkeypatch: pytest.MonkeyPatch):
        """The fourth surface, which has drifted with the tables before."""
        monkeypatch.setattr(
            sys.modules[__name__],
            "routes",
            lambda: {"walls": "{ page: 'x' }", "work": "{ opensFrom: 'collection' }"},
        )
        with pytest.raises(AssertionError, match="enumerates"):
            test_the_contextual_enumeration_matches_the_route_table()

    def test_it_catches_a_page_the_layout_table_lacks(self, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.setattr(
            sys.modules[__name__],
            "sidebar_pages",
            lambda: {*layout_rows(), ("Settings", "Ledger")},
        )
        with pytest.raises(AssertionError, match=r"lists \[\('Settings', 'Ledger'\)\] that it does not place"):
            test_the_layout_table_lists_every_page_the_sidebar_lists()

    def test_it_catches_a_layout_row_for_a_page_the_sidebar_lacks(self, monkeypatch: pytest.MonkeyPatch):
        monkeypatch.setattr(sys.modules[__name__], "layout_rows", lambda: {*sidebar_pages(), ("System", "Ghost")})
        with pytest.raises(AssertionError, match=r"places \[\('System', 'Ghost'\)\] where the client does not"):
            test_the_layout_table_lists_every_page_the_sidebar_lists()

    def test_it_catches_a_page_placed_in_another_section(self, monkeypatch: pytest.MonkeyPatch):
        moved = (sidebar_pages() - {("Discover", "Topics")}) | {("Activity", "Topics")}
        monkeypatch.setattr(sys.modules[__name__], "sidebar_pages", lambda: moved)
        with pytest.raises(AssertionError, match="Topics"):
            test_the_layout_table_lists_every_page_the_sidebar_lists()

    def test_the_layout_parser_reads_both_row_shapes(self):
        """A section's own page and a page inside one, so neither shape is silently skipped."""
        rows = layout_rows()
        assert ("Today", "Today") in rows, f"a '**Section** (note)' row was not read: {sorted(rows)}"
        assert ("Settings", "Taste") in rows, f"a 'Section › **Page**' row was not read: {sorted(rows)}"

    def test_the_comment_stripper_does_not_eat_the_code(self):
        """It runs over every read of the route table, so its own failure is silent."""
        assert _without_comments("a: 1, // page: no\nb: 2\n") == "a: 1, \nb: 2\n"
        assert _without_comments("/* a\nfourth page: */\nkeep") == "\n\nkeep"

    def test_the_table_parser_reads_a_real_row(self):
        """So the row parsers are known to return something before they are trusted."""
        assert "Walls" in screens_in_table("Screen Inventory")
        assert "Screen" not in screens_in_table("Screen Inventory")

    def test_the_row_parser_strips_emphasis_and_notes(self):
        """§ Screen Inventory bolds every name and marks some of them `*(new)*`."""
        inventory = screens_in_table("Screen Inventory")
        assert "Taste" in inventory, f"emphasis or a note survived normalisation: {inventory}"
