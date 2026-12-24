"""A tile is a picture on a mat with its label beneath, and every row of tiles is the same height.

On the Artists index, which is the plain grid of tiles (`app.css` § tiles) that has the
most of them. Works hangs its pictures in rows of their own shapes instead, and its own
claims are in `test_the_ways_of_seeing.py`.

Uniform rows are `design-direction.md` § Component Patterns, Tiles: a grid of
art that reflows as its text varies is the opposite of the identity. One long
name must not make its row taller than a row of short ones, so the fixture
puts a long name in one row and short ones in the next.
"""

import pytest

pytest.importorskip(
    "playwright.sync_api",
    reason="the browser suite needs its own dependency group: uv sync --group browser",
)

LONG = "The Workshop of the Master of the Legend of Saint Ursula, and of Several Pupils Whose Names Are Lost to Us Now"

TILE = "#view li.card[data-artist]"


@pytest.fixture
def artists(service):
    """The long name sorts first, so it stands in the first row, and the rest fill another."""
    made = [service.add_artist(name=LONG, born=1480, died=1530)]
    made += [service.add_artist(name=f"Zo {number}", born=1900, died=1980) for number in range(9)]
    # The index lists the artists there is a work by.
    for artist in made:
        service.add_artwork(title="Sunset", artist_id=artist.id)
    return made


def tile_of(ui, artist):
    ui.open("#artist")
    tile = ui.page.locator(f"#view li.card[data-artist='{artist.id}']")
    tile.wait_for()
    return tile


def test_every_row_of_tiles_is_the_same_height(ui, artists):
    ui.page.set_viewport_size({"width": 1280, "height": 900})
    tile_of(ui, artists[-1])
    rows = ui.page.evaluate(
        """(tiles) => {
          const byTop = new Map();
          for (const tile of document.querySelectorAll(tiles)) {
            const box = tile.getBoundingClientRect();
            byTop.set(Math.round(box.top), Math.round(box.height));
          }
          return [...byTop.values()];
        }""",
        TILE,
    )
    assert len(rows) >= 2, "the fixture must fill more than one row, or this proves nothing"
    assert len(set(rows)) == 1, f"row heights differ: {rows}"


def test_a_long_name_is_clamped_to_two_lines(ui, artists):
    title = tile_of(ui, artists[0]).locator(".card-title")
    lines = title.evaluate(
        "(node) => Math.round(node.getBoundingClientRect().height / parseFloat(getComputedStyle(node).lineHeight))"
    )
    assert lines == 2


def test_a_tile_is_not_boxed_and_its_picture_sits_on_the_mat(ui, artists):
    look = tile_of(ui, artists[0]).evaluate("""(node) => {
          const probe = document.createElement('span');
          probe.style.backgroundColor = 'var(--surface-2)';
          document.body.append(probe);
          const mat = getComputedStyle(probe).backgroundColor;
          probe.remove();
          const s = getComputedStyle(node);
          return {
            border: s.borderTopStyle,
            shadow: s.boxShadow,
            background: s.backgroundColor,
            picture: getComputedStyle(node.querySelector('.card-image')).backgroundColor,
            mat,
          };
        }""")
    assert look["border"] == "none"
    assert look["shadow"] == "none"
    assert look["background"] == "rgba(0, 0, 0, 0)"
    assert look["picture"] == look["mat"]


@pytest.mark.parametrize(
    ("address", "lines"),
    [("#artist", f"{TILE} :is(.card-title, .card-meta)"), ("#collection", ".hang li :is(.hang-title, .hang-byline)")],
    ids=["artists", "works"],
)
def test_a_label_is_never_set_below_the_small_text_size(ui, seeded_service, address, lines):
    """The label under a picture is read at a distance from the art it names, so its
    smallest line stays at `--text-sm` or above, on a tile and on the wall."""
    ui.open(address)
    ui.page.locator(lines).first.wait_for()
    sizes, floor = ui.page.evaluate(
        """(selector) => {
          const probe = document.createElement('span');
          probe.style.fontSize = 'var(--text-sm)';
          document.body.append(probe);
          const floor = parseFloat(getComputedStyle(probe).fontSize);
          probe.remove();
          return [[...document.querySelectorAll(selector)].map((line) => parseFloat(getComputedStyle(line).fontSize)), floor];
        }""",
        lines,
    )
    assert len(sizes) >= 4, "the fixture drew too few labels, so this proves nothing"
    assert min(sizes) >= floor
