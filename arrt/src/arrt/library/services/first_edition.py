"""The works Today offers a library with nothing in it, before any registry has been asked.

A person opens Arrt for the first time and there is art on the page. Everything
else Today offers waits on Wikidata, which takes most of a minute to answer for a
new library and sometimes does not answer at all, so these are written down here,
three days of eight, dealt by the date.

**Where each picture is, and never the picture.** An entry names a Wikidata item
and the file on Wikimedia Commons that shows it, as the registry's own answers do,
so a find from here is kept, turned down and wandered on from like any other.

**What was chosen, and how it is dealt.** Well known works by as many makers,
from the eleventh century to 1935: ink and silk, woodcut, watercolour and oil,
from China, Japan, India, Turkey, Brazil and Australia as well as Europe and the
United States, seven of them by women. Each day's eight mix them, so the first
page is not one place or one century. All were made to hang.

**Checked on 2026-12-24**, each against Wikidata and Commons and by looking at the
picture: the item is that work by that maker, and the year is the one it gives; the
file is one the item names as its picture, shows the whole work, is in the public
domain by Commons' own account, and is at least 2,000 px on its long side. Its size
is the one Commons gives.
`tests/live/test_the_first_edition_is_still_real.py` asks both again.
"""

from datetime import date
from typing import Final

from arrt.library.forms import WorkForm
from arrt.library.reasons import Reason, ReasonKind
from arrt.library.registry import ItemId, RegistryText
from arrt.library.registry.wikidata import commons_file_named
from arrt.library.services.offers import OfferedWork

type _Pixels = tuple[int, int]


def _work(
    qid: str, title: str, artist: str, artist_qid: str, year: int, file: str, width: int, height: int
) -> tuple[OfferedWork, _Pixels]:
    """One entry. `file` is its name on Commons, written into the address as the registry writes one, with its size."""
    work = OfferedWork(
        qid=ItemId(qid),
        title=RegistryText(title),
        artist=RegistryText(artist),
        artist_qid=ItemId(artist_qid),
        year=year,
        image=commons_file_named(file),
        # Nobody has or loves anything here yet, so the date is all that chose it.
        reasons=(Reason(ReasonKind.CHOSEN),),
        form=WorkForm.PICTURE,
    )
    return work, (width, height)


# fmt: off
_CARRIED: Final[tuple[tuple[OfferedWork, _Pixels], ...]] = (
    _work("Q252485", "The Great Wave off Kanagawa", "Katsushika Hokusai", "Q5586", 1830,
          "Katsushika Hokusai - The Great Wave off the Coast of Kanagawa LCCN2008660568.jpg", 8561, 6037),
    _work("Q3630745", "Self-Portrait as the Allegory of Painting", "Artemisia Gentileschi", "Q212657", 1638,
          "Self-Portrait as the Allegory of Painting (La Pittura) - Artemisia Gentileschi.jpg", 34035, 44945),
    _work("Q15461864", "The Large Blue Horses", "Franz Marc", "Q44054", 1911,
          "Franz Marc 005.jpg", 2048, 1171),
    _work("Q18683416", "Jahangir Preferring a Sufi Shaikh to Kings", "Bichitr", "Q856754", 1615,
          "Bichitr - Jahangir Preferring a Sufi Shaikh to Kings, from the St. Petersburg album - Google Art Project.jpg",
          2474, 3600),
    _work("Q500985", "The Hunters in the Snow", "Pieter Bruegel the Elder", "Q43270", 1565,
          "Pieter Bruegel the Elder - Hunters in the Snow (Winter) - Google Art Project.jpg", 6819, 4853),
    _work("Q20180595", "The Banjo Lesson", "Henry Ossawa Tanner", "Q1374436", 1893,
          "Henry Ossawa Tanner, The Banjo Lesson (darker).jpg", 2000, 2838),
    _work("Q28418167", "Haboku sansui", "Sesshū Tōyō", "Q48514", 1495,
          "Sesshu - Haboku-Sansui.jpg", 6976, 10784),
    _work("Q5966403", "The Cradle", "Berthe Morisot", "Q105320", 1872,
          "Berthe Morisot - Le berceau.jpg", 4104, 5000),

    _work("Q45585", "The Starry Night", "Vincent van Gogh", "Q5582", 1889,
          "Van Gogh - Starry Night - Google Art Project.jpg", 30000, 23756),
    _work("Q7797494", "Three Girls", "Amrita Sher-Gil", "Q150312", 1935,
          "Amrita Sher-Gil Group of Three Girls.jpg", 2184, 3007),
    _work("Q28154824", "Red and White Plum Blossoms", "Ogata Kōrin", "Q952938", 1715,
          "Ogata Kōrin - Red and White Plum Blossoms.jpg", 2077, 925),
    _work("Q40432", "The Horse Fair", "Rosa Bonheur", "Q241732", 1853,
          "Rosa Bonheur, The Horse Fair, 1852–55.jpg", 6324, 2995),
    _work("Q7769644", "The Tortoise Trainer", "Osman Hamdi Bey", "Q1190012", 1906,
          "Osman Hamdi Bey - The Tortoise Trainer - Google Art Project.jpg", 9492, 17758),
    _work("Q23008305", "Portrait of the Artist's Sisters Playing Chess", "Sofonisba Anguissola", "Q236038", 1555,
          "The Chess Game (Sofonisba Anguissola) 1555 (4096x3236px).jpg", 4096, 3236),
    _work("Q60497141", "Senecio", "Paul Klee", "Q44007", 1922,
          "Paul Klee, 1922, Senecio, oil on gauze, 40.3 × 37.4 cm, Kunstmuseum Basel.jpg", 3712, 4046),
    _work("Q7487097", "Shakuntala", "Raja Ravi Varma", "Q333453", 1898,
          "Raja Ravi Varma - Mahabharata - Shakuntala.jpg", 2598, 4256),

    _work("Q5826309", "Sudden Shower over Shin-Ōhashi Bridge and Atake", "Utagawa Hiroshige", "Q200798", 1857,
          "Hiroshige, Sudden shower over Shin-Ōhashi bridge and Atake, 1857.jpg", 5357, 8117),
    _work("Q3172226", "The Child's Bath", "Mary Cassatt", "Q173223", 1893,
          "Mary Cassatt - The Child's Bath - Google Art Project.jpg", 3219, 4912),
    _work("Q5136665", "Early Spring", "Guo Xi", "Q536645", 1072,
          "早春图轴.北宋.郭熙绘.绢本浅设色.宋神宗熙宁五年.台北故宫博物院藏.tif", 4283, 6225),
    _work("Q19318363", "Still Life with Cheeses, Almonds and Pretzels", "Clara Peeters", "Q265398", 1615,
          "Clara Peeters - Still Life with Cheeses, Almonds and Pretzels.jpg", 2500, 1757),
    _work("Q699388", "Young Hare", "Albrecht Dürer", "Q5580", 1502,
          "Albrecht Dürer - Hare, 1502 - Google Art Project.jpg", 3731, 4123),
    _work("Q185372", "Girl with a Pearl Earring", "Johannes Vermeer", "Q41264", 1665,
          "1665 Girl with a Pearl Earring.jpg", 12285, 14550),
    _work("Q19860104", "Interrupted Whetting", "José Ferraz de Almeida Júnior", "Q569859", 1894,
          "Almeida Júnior - Interrupted Whetting - Google Art Project.jpg", 4001, 5766),
    _work("Q7492201", "Shearing the Rams", "Tom Roberts", "Q1291901", 1890,
          "Tom Roberts - Shearing the rams - Google Art Project.jpg", 6065, 4034),
)
# fmt: on

#: The works, a day after a day.
FIRST_EDITION: Final[tuple[OfferedWork, ...]] = tuple(work for work, _ in _CARRIED)

#: How large each file is, by its address: another picture of the same work is another size.
_PIXELS: Final[dict[str, _Pixels]] = {work.image: pixels for work, pixels in _CARRIED}


def pixels_of(work: OfferedWork) -> _Pixels | None:
    """The width and height of a carried picture's file, so a page can give it its place before it arrives; else None."""
    return _PIXELS.get(work.image)


def dealt_on(day: date, each_day: int) -> tuple[OfferedWork, ...]:
    """The whole list with `day`'s first, another `each_day` the day after; the rest stand in for any turned down."""
    first = day.toordinal() * each_day % len(FIRST_EDITION)
    return FIRST_EDITION[first:] + FIRST_EDITION[:first]


__all__ = ["FIRST_EDITION", "dealt_on", "pixels_of"]
