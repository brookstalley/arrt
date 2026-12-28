"""When a movement may be said of a work, and so of two works together.

The registry says a movement of artists far more than of works, and says every one
an artist ever touched. Handed on to each of the artist's works it made *Also Color
Field* of a Klee of 1930 beside a Newman of 1961, *Also Bauhaus* of a Kandinsky of
1912, and stood Waterhouse's *The Lady of Shalott* for Impressionism. So:

1. **A work's own movements decide**, where the registry says any of the work itself.
2. **Otherwise its maker's, and only those they are known for**: of the maker's
   movements, each is counted by how many of the maker's own works are said to be in
   it, and one said of fewer than half as many as another is not what they are known
   for. Measured 2026-12-24: Waterhouse has 115 works said to be Pre-Raphaelite and
   none Impressionist; Gauguin 16 Post-Impressionist and 3 Impressionist; Klee none
   in Color Field or the Bauhaus. Where no work of theirs says anything, every
   movement of theirs is taken at its word.
3. **Either way only in the movement's years** (`_YEARS`), where both they and the
   work's are known: a work made over several years was in it if any of them were.
   Generous at both ends: they are for telling a work of 1912 from the Bauhaus, and
   not for ruling on when Impressionism ended.

4. **And with it the wider one it is part of** (`_PART_OF`): the registry has
   Magritte in Belgian surrealism alone, and a person would say surrealism.

The same rule chooses the works that stand for a movement on its own page and
wherever one is followed (`registry/wikidata.py` § `topic_works`).

**Some of what the registry calls a movement is not one two pictures share**
(`_SAYS_NOTHING`): modern art, abstract art, the avant-garde, a genre, a craft. They
stay on the work, where they are true, and are never given as a reason.

Pure numbers and names. The years are written here because the registry's are too
patchy to use: Impressionism has a start and no end, the Pre-Raphaelites a start.
"""

from collections.abc import Sequence
from typing import Final

from arrt.library.registry import ItemId, RegistryText, RegistryTopicRef, TopicKind
from arrt.persistence.folding import search_fold

#: The years in which a work of each movement may have been made; None for one that has not ended.
_YEARS: Final[dict[str, tuple[int, int | None]]] = {
    "Q46825": (1140, 1520),  # Gothic art
    "Q979160": (1250, 1400),  # Proto-Renaissance
    "Q1332178": (1250, 1550),  # Sienese School
    "Q3357314": (1280, 1600),  # Florentine School
    "Q1404472": (1300, 1620),  # Italian Renaissance
    "Q4692": (1300, 1620),  # Renaissance
    "Q678664": (1300, 1750),  # Persian miniature
    "Q867769": (1360, 1460),  # International Gothic
    "Q1472236": (1400, 1500),  # Early Renaissance
    "Q443153": (1400, 1550),  # Early Netherlandish painting
    "Q2632089": (1400, 1600),  # Dutch and Flemish Renaissance painting
    "Q2915215": (1400, 1870),  # Tosa school
    "Q610877": (1430, 1600),  # Northern Renaissance
    "Q1420751": (1430, 1600),  # Venetian Renaissance
    "Q610687": (1430, 1800),  # Venetian school
    "Q252801": (1450, 1890),  # Kanō school
    "Q2455000": (1470, 1600),  # German Renaissance
    "Q1474884": (1480, 1530),  # High Renaissance
    "Q587691": (1490, 1550),  # Danube school
    "Q131808": (1515, 1620),  # Mannerism
    "Q584084": (1530, 1620),  # School of Fontainebleau
    "Q891532": (1550, 1700),  # Bolognese School
    "Q1049336": (1550, 1860),  # Mughal painting
    "Q3818926": (1560, 1640),  # Northern Mannerism
    "Q2352880": (1580, 1710),  # Dutch Golden Age painting
    "Q37853": (1580, 1760),  # Baroque
    "Q808561": (1580, 1760),  # Baroque painting
    "Q13581485": (1580, 1760),  # Italian Baroque
    "Q1994273": (1585, 1700),  # Flemish Baroque painting
    "Q1464842": (1590, 1700),  # tenebrism
    "Q62506": (1595, 1650),  # Caravaggisti
    "Q3179819": (1600, 1920),  # Rinpa
    "Q1628039": (1605, 1655),  # Utrecht Caravaggism
    "Q189458": (1650, 1925),  # academic art
    "Q185905": (1660, 1920),  # ukiyo-e
    "Q122960": (1700, 1795),  # Rococo
    "Q14378": (1750, 1850),  # Neoclassicism
    "Q2297646": (1760, 1920),  # Utagawa school
    "Q37068": (1770, 1870),  # Romanticism
    "Q3577704": (1770, 1910),  # Shijō school
    "Q2477112": (1790, 1850),  # German Romanticism
    "Q1136545": (1800, 1925),  # costumbrismo
    "Q42865": (1800, 1930),  # Orientalism
    "Q422681": (1805, 1860),  # Nazarene movement
    "Q154432": (1810, 1855),  # Biedermeier
    "Q680559": (1819, 1918),  # Düsseldorf school of painting
    "Q143357": (1825, 1885),  # Barbizon school
    "Q943853": (1825, 1890),  # Hudson River School
    "Q2642826": (1840, 1895),  # French Realism
    "Q10857409": (1840, 1900),  # realism
    "Q9485200": (1840, 1900),  # realism
    "Q1159870": (1845, 1880),  # Luminism
    "Q184814": (1848, 1920),  # Pre-Raphaelite Brotherhood
    "Q574985": (1850, 1890),  # Macchiaioli
    "Q1232633": (1855, 1905),  # Hague School
    "Q256922": (1860, 1905),  # Aestheticism
    "Q751880": (1860, 1915),  # Japonisme
    "Q330369": (1860, 1925),  # Arts and Crafts movement
    "Q40415": (1860, 1930),  # Impressionism
    "Q109260": (1863, 1923),  # Peredvizhniki
    "Q726483": (1870, 1915),  # Skagen Painters
    "Q164800": (1870, 1920),  # Symbolism
    "Q1786363": (1875, 1920),  # Tonalism
    "Q3032335": (1880, 1910),  # Heidelberg School
    "Q478717": (1880, 1915),  # Amsterdam Impressionism
    "Q166713": (1880, 1920),  # Post-Impressionism
    "Q2477787": (1880, 1935),  # American Impressionism
    "Q1989975": (1880, None),  # Nihonga
    "Q2487023": (1884, 1925),  # divisionism
    "Q150091": (1884, 1935),  # Neo-Impressionism
    "Q200034": (1884, 1935),  # pointillism
    "Q34636": (1885, 1918),  # Art Nouveau
    "Q851869": (1885, 1945),  # pictorialism
    "Q281108": (1885, None),  # naïve art
    "Q382056": (1886, 1900),  # Pont-Aven School
    "Q889525": (1886, 1900),  # cloisonnism
    "Q847847": (1886, 1900),  # synthetism
    "Q503708": (1888, 1915),  # Les Nabis
    "Q1294605": (1890, 1915),  # Jugendstil
    "Q1401605": (1890, 1935),  # Russian avant-garde
    "Q24312": (1892, 1938),  # Munich Secession
    "Q724976": (1895, 1930),  # Ashcan School
    "Q208208": (1897, 1925),  # Vienna Secession
    "Q1425138": (1898, 1927),  # Mir iskusstva
    "Q700347": (1898, 1933),  # Berlin Secession
    "Q80113": (1900, 1945),  # Expressionism
    "Q948504": (1900, 1950),  # Bengal School of Art
    "Q273506": (1900, 1965),  # School of Paris
    "Q540807": (1902, 1917),  # Photo-Secession
    "Q166593": (1904, 1912),  # Fauvism
    "Q1518145": (1904, 1970),  # sōsaku-hanga
    "Q675329": (1905, 1920),  # Camden Town Group
    "Q152778": (1905, 1920),  # Die Brücke
    "Q160476": (1905, 1935),  # German Expressionism
    "Q603529": (1905, 1945),  # Bloomsbury Group
    "Q4745501": (1905, 1960),  # American modernism
    "Q842183": (1905, 1965),  # shin-hanga
    "Q42934": (1907, 1930),  # cubism
    "Q117035": (1908, 1918),  # Der Blaue Reiter
    "Q753683": (1909, 1925),  # metaphysical painting
    "Q131221": (1909, 1944),  # Futurism
    "Q941875": (1910, 1920),  # Rayonism
    "Q519443": (1910, 1930),  # Orphism
    "Q1547741": (1910, 1935),  # Group of Seven
    "Q173782": (1910, 1945),  # Art Deco
    "Q2316866": (1910, None),  # geometric abstraction
    "Q1400843": (1911, 1920),  # Cubo-Futurism
    "Q915841": (1912, 1922),  # vorticism
    "Q2615798": (1912, 1930),  # Synchromism
    "Q191970": (1913, 1935),  # Suprematism
    "Q207103": (1913, 1940),  # Constructivism
    "Q6034": (1915, 1925),  # Dada
    "Q1578378": (1915, 1955),  # Precisionism
    "Q207445": (1917, 1935),  # De Stijl
    "Q845421": (1917, 1945),  # neoplasticism
    "Q478774": (1918, 1930),  # purism
    "Q160218": (1918, 1935),  # New Objectivity
    "Q829895": (1918, 1945),  # Harlem Renaissance
    "Q124354": (1919, 1933),  # Bauhaus
    "Q469913": (1920, 1950),  # American scene painting
    "Q938864": (1920, 1975),  # Mexican muralism
    "Q39427": (1920, 1975),  # surrealism
    "Q147516": (1920, 2000),  # magic realism
    "Q466521": (1920, None),  # kinetic art
    "Q933661": (1922, 1945),  # Novecento Italiano
    "Q180902": (1922, 1991),  # socialist realism
    "Q15838173": (1925, 1950),  # regionalism
    "Q837024": (1925, 1965),  # social realism
    "Q10822316": (1930, 1980),  # concrete art
    "Q333316": (1931, 1936),  # Abstraction-Création
    "Q309961": (1932, 1945),  # Group f/64
    "Q1972942": (1940, 1970),  # New York School
    "Q177725": (1940, 1970),  # abstract expressionism
    "Q372600": (1943, 1965),  # Tachisme
    "Q1054254": (1943, 1970),  # Art Informel
    "Q217213": (1943, 1975),  # action painting
    "Q3577822": (1945, 1970),  # Bay Area Figurative Movement
    "Q1164982": (1945, 1985),  # Color Field
    "Q1147263": (1945, 1985),  # lyrical abstraction
    "Q212611": (1948, 1955),  # COBRA
    "Q935292": (1950, 1975),  # Neo-Dada
    "Q134147": (1952, 1990),  # pop art
    "Q1028956": (1954, 1972),  # Gutai group
    "Q276308": (1955, 1975),  # Nouveau réalisme
    "Q369418": (1955, 1985),  # hard-edge painting
    "Q182331": (1955, 1985),  # op art
    "Q136046": (1957, 1968),  # Zero
    "Q173436": (1958, 1990),  # Minimalism
    "Q6865348": (1958, 1990),  # minimalism
    "Q108908": (1959, 1985),  # Fluxus
    "Q203209": (1960, None),  # conceptual art
    "Q576913": (1962, 1985),  # Arte Povera
    "Q3321083": (1965, 1980),  # Mono-ha
    "Q2394116": (1965, 1990),  # postminimalism
    "Q326478": (1965, None),  # land art
    "Q939559": (1965, None),  # photorealism
    "Q589655": (1975, 2000),  # neo-expressionism
    "Q224885": (1978, 2000),  # Transavantgarde
    "Q516316": (1988, 2015),  # Young British Artists
    "Q211884": (330, 1460),  # Byzantine art
    "Q46805": (950, 1250),  # Romanesque art
}

#: A movement and the wider one its works are as truly in, with that one's name:
#: chosen by hand among what the registry calls a part or a kind of another
#: (2026-12-24), which also has pointillism as Impressionism and abstract
#: expressionism as Expressionism. Nobody looking at the two would say so.
_PART_OF: Final[dict[str, tuple[str, str]]] = {
    "Q3505455": ("Q39427", "surrealism"),  # Belgian surrealism
    "Q2477787": ("Q40415", "Impressionism"),  # American Impressionism
    "Q5020754": ("Q40415", "Impressionism"),  # California Impressionism
    "Q478717": ("Q40415", "Impressionism"),  # Amsterdam Impressionism
    "Q160476": ("Q80113", "Expressionism"),  # German Expressionism
    "Q152778": ("Q80113", "Expressionism"),  # Die Brücke
    "Q117035": ("Q80113", "Expressionism"),  # Der Blaue Reiter
    "Q1920546": ("Q42934", "cubism"),  # Czech Cubism
    "Q1294605": ("Q34636", "Art Nouveau"),  # Jugendstil
    "Q2477112": ("Q37068", "Romanticism"),  # German Romanticism
    "Q808561": ("Q37853", "Baroque"),  # Baroque painting
    "Q1994273": ("Q37853", "Baroque"),  # Flemish Baroque painting
    "Q13581485": ("Q37853", "Baroque"),  # Italian Baroque
    "Q1404472": ("Q4692", "Renaissance"),  # Italian Renaissance
    "Q1472236": ("Q4692", "Renaissance"),  # Early Renaissance
    "Q1474884": ("Q4692", "Renaissance"),  # High Renaissance
}

#: What is called a movement and says nothing of two pictures, by item and by name.
_SAYS_NOTHING: Final[dict[str, str]] = {
    "Q38166": "modern art",
    "Q186030": "contemporary art",
    "Q878985": "modernism",
    "Q128115": "abstract art",
    "Q333357": "abstract painting",
    "Q1622217": "figurative art",
    "Q102932": "avant-garde",
    "Q3756540": "Western painting",
    "Q7252": "feminism",
    "Q1246516": "feminist art",
    "Q105679168": "Official Salon of Painting and Sculpture",
    "Q742333": "history painting",
    "Q134307": "portrait",
    "Q191163": "landscape painting",
    "Q170571": "still life",
    "Q1047337": "genre art",
    "Q214127": "genre painting",
    "Q2864737": "religious art",
    "Q158607": "marine art",
    "Q17516": "street art",
    "Q11633": "photography",
    "Q848365": "primitivism",
    "Q170292": "Classicism",
    "Q192068": "eclecticism",
    "Q460501": "historicism",
    "Q277466": "historicism",
    "Q245188": "modern architecture",
    "Q162324": "International Style",
    "Q212431": "installation art",
    "Q682010": "video art",
    "Q213156": "performance art",
    "Q93184": "drawing",
    "Q17514": "graffiti",
    "Q16875701": "animal painter",
    "Q16875712": "animal art",
    "Q860372": "digital art",
    "Q473743": "environmental art",
    "Q40446": "nude",
    "Q1192525": "woodblock printing in Japan",
    "Q3656684": "Kasei culture",
    "Q2185042": "Flemish painting",
    "Q661566": "Dutch Golden Age",
}
_NAMES_SAYING_NOTHING: Final[frozenset[str]] = frozenset(search_fold(name) for name in _SAYS_NOTHING.values())


#: The first and last year a work was made in; None where nobody says.
type Made = tuple[int, int] | None


def in_its_years(movement_qid: str, made: Made) -> bool:
    """Whether a work made then may be in the movement; yes where either's years are not known."""
    known = _YEARS.get(movement_qid)
    if known is None or made is None:
        return True
    start, end = known
    first, last = made
    return start <= last and (end is None or first <= end)


def is_a_reason(name: str, qid: str | None = None) -> bool:
    """Whether two works in it have something in common worth saying."""
    return qid not in _SAYS_NOTHING and search_fold(name) not in _NAMES_SAYING_NOTHING


def parts_of(movement_qid: str) -> tuple[str, ...]:
    """The movements whose works are this one's too."""
    return tuple(narrower for narrower, (wider, _) in _PART_OF.items() if wider == movement_qid)


def topics_of_a_work(
    own: Sequence[RegistryTopicRef], makers: Sequence[RegistryTopicRef], *, made: Made
) -> tuple[RegistryTopicRef, ...]:
    """Every topic that may be said of a work: `own` as the registry gives them, and its movements by the rule above."""
    movements = [ref for ref in own if ref.kind is TopicKind.MOVEMENT]
    return (*(ref for ref in own if ref.kind is not TopicKind.MOVEMENT), *of_a_work(movements, makers, made=made))


def of_a_work(own: Sequence[RegistryTopicRef], makers: Sequence[RegistryTopicRef], *, made: Made) -> tuple[RegistryTopicRef, ...]:
    """The movements that may be said of a work: its `own`, else those its maker is known for, in their years, and the wider ones.

    Each of `makers` carries in `works` how many of the maker's works are said to be in it.
    """
    if own:
        return _with_the_wider([ref for ref in own if in_its_years(ref.qid, made)], made)
    # The years first: what a maker was known for in the 1920s is not weighed
    # against what they did in the 1890s.
    then = [ref for ref in makers if in_its_years(ref.qid, made)]
    if not any(ref.works for ref in makers):
        return _with_the_wider(then, made)
    said = [ref for ref in then if ref.works]
    most = max((ref.works for ref in said), default=0)
    return _with_the_wider([ref for ref in said if ref.works * 2 >= most], made)


def _with_the_wider(refs: Sequence[RegistryTopicRef], made: Made) -> tuple[RegistryTopicRef, ...]:
    said = {ref.qid: ref for ref in refs}
    for ref in refs:
        qid, name = _PART_OF.get(ref.qid, (None, ""))
        if qid is not None and in_its_years(qid, made):
            said.setdefault(ItemId(qid), RegistryTopicRef(qid=ItemId(qid), label=RegistryText(name), kind=TopicKind.MOVEMENT))
    return tuple(said.values())


__all__ = ["Made", "in_its_years", "is_a_reason", "of_a_work", "parts_of", "topics_of_a_work"]
