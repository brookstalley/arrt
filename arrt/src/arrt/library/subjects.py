"""Which subjects are what a picture is of, and so a reason to go from one picture to another.

The registry says of a work both what it depicts and its genre, and lists a
painting's every curtain and earring beside its saint. Said as a reason, most of
them are untrue the way a person hears them: *Same subject: landscape* led from
Monet's *The Magpie* to Botticelli's *Annunciation*, which has one behind it, and
*Same subject: earring* from Vermeer to a beheading. So a subject is a reason
unless it is one of these:

- **A genre** (`_GENRES`): portrait, still life, landscape painting. It says what
  kind of picture this is, and a third of all paintings are portraits. Everything
  a work of visual art is given as its genre ten times or more, and any name
  shaped like one ("winter landscape", "aviation art").
- **A word too broad** (`_BROAD`): what more than fifteen hundred works of art
  depict. Measured 2026-12-24 over the paintings, drawings, prints, watercolours
  and works of art Wikidata lists: *man* 36,667, *woman* 31,261, *tree* 9,271,
  *horse* 4,931, *landscape* 4,860, *flower* 3,787, *river* 2,421. Below the line
  stand *bridge* 1,432, *sea* 1,282, *snow* 1,047, *winter* 370 and *sunset* 339,
  each of which brings a person to pictures of it. A named person or scene is one
  thing however often it was painted, so *John the Baptist* stands, and only past
  five thousand (Mary, the Christ Child, Jesus) is even that no reason.
- **A thing in a picture, and not what it is of** (`_THINGS`): judged by hand over
  the seven hundred subjects a hundred works or more depict. Parts of the body,
  hair, clothes and jewellery; furniture, vessels and parts of a building; a
  posture, and what kind of person a sitter was.

A subject fewer than a hundred works depict is a reason, being rare enough to mean
something, unless it is one more thing of the same kinds (`_MORE_THINGS`): *scarf*
led from Vermeer to Hopper's *Chop Suey*. The facts themselves are kept and searched
whatever is here; this decides only what is said as a *reason*.

Pure words and numbers in, a yes or no out. Every item id was read off Wikidata's
own answer on that day (`wikidata-findings.md` § What makes a reason).
"""

import re
from collections.abc import Callable, Iterable
from typing import Final

from arrt.persistence.folding import search_fold

# Each table is `item name` pairs: the name is what a museum's own subject, which has no item, is known by.

_GENRES: Final[str] = """
Q134307 portrait; Q2864737 religious art; Q191163 landscape painting; Q170571 still life; Q1047337 genre art; Q192110
self-portrait; Q158607 marine art; Q3374376 mythological painting; Q3381576 black-and-white photography; Q50488927 fan
painting; Q742333 history painting; Q1935974 cityscape; Q2839016 allegory; Q40446 nude; Q557141 public art; Q16875712
animal art; Q482919 caricature; Q182956 portrait photography; Q128115 abstract art; Q188456 bookplate; Q282129
miniature; Q12303833 floral painting; Q116457653 ink and color painting; Q3374389 watercolor paint; Q1622217
figurative art; Q93184 drawing; Q1551015 group portrait; Q18822288 architectural view; Q18353841 architectural
painting; Q615498 documentary photography; Q18811686 interior view; Q19547247 family portrait; Q21074330 church
interior; Q214127 genre painting; Q5448026 figure painting; Q130457796 type C artwork by Witkacy; Q19968941 double
portrait; Q166030 Veduta; Q756712 ink wash painting; Q3399515 equestrian portrait; Q173095 digital photography;
Q682010 video art; Q119426678 Multiple-Figure Composition; Q166509 color photography; Q130453765 type B portrait by
Witkacy; Q6791777 pencil drawing; Q131466254 type E portrait by Witkacy; Q3374353 battle painting; Q179700 statue;
Q30303254 historiated portrait; Q1851397 street photography; Q2278308 capriccio; Q335261 ornament; Q131521054 type B+E
portrait by Witkacy; Q217106 croquis; Q383898 military art; Q733095 vanitas; Q18822303 poster art; Q1433099 tronie;
Q790192 experimental film; Q78392415 hunting; Q1168168 erotic art; Q1353984 landscape photography; Q1421557 light art;
Q213156 performance art; Q1726794 Percent for Art; Q635309 architectural photography; Q241045 bust; Q185905 ukiyo-e;
Q4382010 profile; Q2415378 schutterstuk; Q61409754 fruit still life; Q7046534 nocturne; Q1147263 lyrical abstraction;
Q468930 trompe-l'œil; Q1744327 sound art; Q3374349 Christian painting; Q281108 naïve art; Q860861 sculpture; Q3631050
Pahari painting; Q203209 conceptual art; Q131531531 type B+d portrait by Witkacy; Q390001 pastoral; Q80578552 heraldic
art; Q326478 land art; Q558875 Wu School; Q128758 satire; Q22925400 sport art; Q42865 Orientalism; Q1153484 folk art;
Q28173212 Deccan painting; Q742530 idyll; Q47909472 lunar art; Q116691808 Miniature painting; Q131534715 type E+d
portrait by Witkacy; Q131468128 type D portrait by Witkacy; Q24205322 catafalque portrait; Q3304751 meisho-e;
Q61747235 pronk still life; Q212431 installation art; Q1049336 Mughal painting; Q60853744 French School; Q17516 street
art; Q15146165 Regents group portrait; Q1569950 internet art; Q919348 Chinese painting; Q11087750 Four Masters of the
Ming Dynasty; Q38166 modern art; Q33162389 byōbu-e; Q2647254 study; Q378604 new media art; Q7532771 Six Masters of the
early Qing period; Q7766995 street scene; Q2988788 Rajput painting; Q3376676 Shanghai School; Q2414609 religious
painting; Q131534872 type B+A portrait by Witkacy; Q1989975 Nihonga; Q919982 digital poetry; Q506858 photojournalism;
Q131534897 type B+E+d portrait by Witkacy; Q141399995 historical landscape; Q116457664 ink and light color painting;
Q1400853 portrait painting; Q2394336 interactive art; Q7375860 rubbing; Q2740415 site-specific art; Q7251595 protest
art; Q93204 documentary film; Q115574326 mythological art; Q3099098 Four Wangs; Q17514 graffiti; Q29018234 Four Monks;
Q95739264 Crowned nuns; Q186030 contemporary art; Q56199405 inverted still-life; Q125951363 portrait at bust length;
Q3305213 painting; Q131534919 type B+D portrait by Witkacy; Q29969011 urban landscape; Q10857409 realism; Q3373687
winter landscape; Q4006 map; Q594150 art brut; Q164800 Symbolism; Q7572566 space art; Q24862 short film; Q1757923
carte de visite; Q115754536 video performance; Q2302151 animal painting; Q2561815 bioart; Q173167 electronic
literature; Q1436786 figure drawing; Q202866 animated film; Q2578278 visual poetry; Q105763581 experimental electronic
music; Q11633 photography; Q765606 Orientalist painting; Q26263265 Western art; Q13581293 participatory art; Q550484
video installation; Q21088117 Haerlempjes; Q131450562 type A portrait by Witkacy; Q1027879 graphics; Q184784
architectural drawing; Q131199326 narrative painting; Q1683337 nishiki-e; Q1666094 interior painting; Q11634 art of
sculpture; Q516583 shan shui; Q3347103 neo-pop; Q939654 conversation piece; Q860372 digital art; Q3341836
nikuhitsu-ga; Q189458 academic art; Q80113 Expressionism; Q605789 war photography; Q588951 overdoor; Q1004 comic;
Q1542239 coffin portrait; Q6362867 Kangra painting; Q12012994 art gallery painting; Q2882220 adventure comic;
Q107308149 graphite on paper; Q219423 mural; Q1185399 Fête galante; Q57941195 Nine Friends of Painting; Q382056
Pont-Aven School; Q61743839 Banquet piece; Q17004687 astronomical art; Q193977 music video; Q122960 Rococo; Q18761202
watercolor painting; Q11629 painting; Q862761 interior; Q214334 cave painting; Q61686009 atelier scene; Q1136545
Costumbrismo; Q1808721 sound poetry; Q482 poetry; Q107196379 documentary painting; Q200034 pointillism; Q3111286 Dutch
School; Q2590782 film poetry; Q39427 surrealism; Q134147 pop art
"""

_BROAD: Final[str] = """
Q8441 man; Q467 woman; Q746628 studio; Q345 Mary; Q942467 Christ Child; Q10884 tree; Q302 Jesus Christ; Q726 horse;
Q3947 house; Q107425 landscape; Q7569 child; Q506 flower; Q3010 boy; Q37017 face; Q144 dog; Q8502 mountain; Q527 sky;
Q3031 girl; Q8074 cloud; Q35872 boat; Q571 book; Q2259532 cleric; Q4022 river; Q235113 angel; Q80151 hat; Q14748
table; Q109607 ruins; Q10791 nudity; Q15026 Chair; Q4991371 soldier; Q1144593 sitting; Q5 human
"""

_THINGS: Final[str] = """
Q35473 window; Q10301381 scientific illustration; Q79007 street; Q42804 beard; Q4817 column; Q162150 abstraction;
Q170984 crown; Q163446 carpet; Q441 botany; Q201097 basket; Q998 infant; Q16334295 group of humans; Q485027 body
armor; Q43471 arm; Q14130 waist-length hair; Q756 plant; Q188869 field; Q11460 clothing; Q191089 old age; Q838811
peasant; Q219160 couple; Q1986098 standing; Q3039121 drapery; Q9103 breast; Q536168 tablecloth; Q175185 rural area;
Q22808839 naked woman; Q42177 bed; Q42948 wall; Q19983456 gaze towards the viewer; Q5004679 path; Q5937779 human
figure; Q82955 politician; Q231250 lace; Q8063 rock; Q1404150 rock; Q14659 coat of arms; Q32489 knife; Q12271
architecture; Q193220 hand fan; Q184303 gift; Q12518 tower; Q1092993 bark; Q1028181 painter; Q1196123 military
uniform; Q16560 palace; Q328703 hug; Q148571 fence; Q15179 moustache; Q189299 necklace; Q123592266 unidentified woman;
Q44475 spear; Q234668 cart; Q12511 stairs; Q11285759 armchair; Q22731 stone; Q355304 watercourse; Q2998430 interior;
Q35197 mirror; Q36794 door; Q6927 20th century; Q54128 domestic worker; Q49757 poet; Q3253281 artificial pond; Q173603
helmet; Q830 cattle; Q4767951 cattle; Q3575260 bijou; Q43115 saint; Q134737 nobility; Q13430821 crowd; Q7777019
meadow; Q14660 flag; Q483453 fountain; Q235356 carriage; Q12888135 candle; Q3957 town; Q33971 leaf; Q43801 navel;
Q699405 dwelling; Q235155 white people; Q643352 grass; Q1286517 natural landscape; Q47064 military personnel; Q7163
politics; Q39816 valley; Q11755880 residential building; Q256020 inn; Q6453403 rummer; Q48422 corpse; Q189233 throne;
Q169031 glove; Q2367101 brown hair; Q131596 farm; Q76768 shirt; Q174782 square; Q168456 earring; Q131559 shield;
Q425548 palette; Q42603 priest; Q80228 bottle; Q468756 shore; Q268378 work; Q36180 writer; Q15324 body of water;
Q104526 pipe; Q202466 blond hair; Q29182 bishop; Q34379 musical instrument; Q2730732 equestrian; Q2413314 jug;
Q2207370 seat; Q808132 barefoot; Q939611 easel; Q170544 tent; Q37501 glasses; Q73273453 young adult woman; Q109933504
Ciociaro costume; Q1531435 wine glass; Q187947 sheet music; Q662860 smoking; Q170552 balcony; Q1922956 black hair;
Q497903 collar; Q5783996 cottage; Q1347864 walking stick; Q46311 bow; Q47521 stream; Q487 smile; Q83437 gemstone;
Q12097 king; Q503958 streetlight; Q165848 wind wave; Q44539 temple; Q105507 wig; Q3172759 traditional costume; Q39631
physician; Q108325 chapel; Q101687 altar; Q12277 arch; Q3399907 crock (dishware); Q133492 letter; Q43748 eyebrow;
Q187997 vegetation; Q170477 chimney; Q193897 paintbrush; Q2460567 turban; Q1716875 young adult man; Q483501 artist;
Q188641 nipple; Q1279269 chignon; Q2591173 Gouda clay pipe; Q729 animal; Q756600 garland; Q728 weapon; Q859281 wagon;
Q204776 bench; Q337481 overcoat; Q57216 plate; Q123598100 unidentified man; Q44416 necktie; Q201664 bracelet; Q851782
tableware; Q6933946 white hair; Q4063215 quill; Q197204 fur; Q6460735 meal; Q2268776 lying; Q133279 back; Q1112950
horse-drawn vehicle; Q57821 fortification; Q43436 pearl; Q1965056 Kraak porcelain; Q213441 shop; Q43483 water well;
Q12684 fashion; Q733786 monk; Q81103 cannon; Q45922 arrow; Q83772 toplessness; Q132397 pitcher; Q981009 fauteuil;
Q6497446 veil; Q987767 container; Q152574 coat; Q96630806 old man; Q210723 chalice; Q628179 trail; Q53060 gate;
Q130768 smoke; Q12059906 herder; Q489357 farmhouse; Q653053 ruff; Q132151 ethnography; Q46847 ring; Q283 water; Q10289
barrel; Q11410 game; Q223930 game; Q116 monarch; Q373017 basketry; Q23640 head; Q6918773 ribbon; Q2191986 elderly
people; Q131512 farmer; Q15978441 coif; Q81025 feather; Q193818 hip; Q13464614 ceramic art; Q3409626 human head;
Q820889 berkemeyer; Q1932496 tazza; Q27686 hotel; Q327496 hairstyle; Q52643 daytime; Q282 wine; Q18535 allegory;
Q4989906 monument; Q22676 shoe; Q189290 military officer; Q5633897 tourist; Q7434 uniform; Q2095 food; Q324708
cassock; Q2472587 people; Q152357 red hair; Q843533 areola; Q154425 toe; Q197811 horse-drawn wagon; Q200538 party;
Q327055 worker; Q152065 sceptre; Q886167 flowering plant; Q1714828 hunter; Q876776 drinking; Q14080 Arecaceae; Q47883
playing card; Q37226 teacher; Q1544759 pubic hair removal; Q188669 fireplace; Q8338 trumpet; Q506894 littoral zone;
Q47848 sacred architecture; Q236232 waist; Q21263223 doorway; Q201788 historian; Q376 clock; Q5094009 chestnut hair;
Q193837 bedroom; Q116887 décolletage; Q33999 actor; Q10551472 church interior; Q133792 globe; Q11886611 armor;
Q3579211 combat helmet; Q789783 balustrade; Q1299240 interior space; Q3354532 shawl; Q1138737 lamp; Q14952 headgear;
Q817393 Black people; Q81727 cup; Q16884952 country house; Q160091 plain; Q153126 part; Q8866546 kneeling; Q43412
apostle; Q191808 nun; Q153988 bowl; Q168639 ladder; Q33767 hand; Q83180 roof; Q1065579 fashion accessory; Q1064858
desk; Q219477 missionary; Q52943 conversation; Q11722446 mons pubis; Q182731 cuirass; Q11796413 decoration; Q22809550
old woman; Q209542 herd; Q2159907 criminal; Q42165 buttocks; Q6147804 cap; Q47107 bucket; Q1764975 Painel; Q849964
jacket; Q178885 deity; Q131647 medal; Q193472 trunk; Q161524 mask; Q3314483 fruit; Q1364 fruit; Q5135552 clothed male,
naked female; Q309250 courtyard; Q3245189 cravat; Q131514 couch; Q11472 paper; Q43261 horizon; Q15880515 pearl
necklace; Q45199 sailor; Q374192 aureola; Q21167379 drinking glass; Q222560 quiver; Q20826540 scholar; Q99895 pillow;
Q177749 sidewalk; Q1079524 specular reflection; Q1160546 inkwell; Q655686 commercial building; Q14745 furniture;
Q12796 firearm; Q46696569 millstone collar; Q193666 tambourine; Q3391771 platter; Q40843 cross; Q21550515 cross;
Q11032 newspaper; Q6578319 malleolus; Q40357 prison; Q3914 school; Q124072 rifle; Q11004 vegetable; Q6581072 female;
Q499 armpit; Q41363 panorama; Q151771 candlestick; Q211718 beret; Q1640824 inscription; Q860792 frame; Q2044369
intergluteal cleft; Q822620 urban forestry; Q650711 combat; Q392371 Christian cross; Q20460 crucifix; Q381885 tomb;
Q1348059 panel; Q54050 hill; Q148993 broad-leaved tree; Q191851 vase; Q41176 building; Q200539 dress; Q12791 sword;
Q49005 curtain; Q34442 road
"""


#: Things of those kinds too rare to have been measured, by name alone.
_MORE_THINGS: Final[str] = """
scarf; headscarf; kerchief; bonnet; blouse; skirt; apron; cloak; cape; belt; button; sleeve; corset; petticoat; gown; robe;
sandal; boot; stocking; sock; trousers; breeches; waistcoat; vest; handkerchief; shoelace; hairpin; brooch; pendant; tiara;
diadem; jewellery; jewelry; eye; nose; mouth; lip; ear; neck; shoulder; chest; knee; leg; foot; finger; thumb; cheek; chin;
forehead; hair; braid; ponytail; skin; body; posture; gaze; facial expression; floor; ceiling; tile; brick; pillar; arcade;
shelf; cupboard; cabinet; stool; cushion; blanket; rug; tapestry; jar; pot; pan; basin; tray; spoon; fork; napkin; cloth;
textile; fabric; silk; velvet; satin; linen; beauty; colour; color; red; blue; green; yellow; black; white; light; shadow
"""


def _read(*tables: str) -> tuple[frozenset[str], frozenset[str]]:
    pairs = [entry.split(maxsplit=1) for table in tables for entry in " ".join(table.split()).split("; ")]
    return frozenset(qid for qid, _ in pairs), frozenset(search_fold(name) for _, name in pairs)


_ITEMS, _MEASURED = _read(_GENRES, _BROAD, _THINGS)
_NAMES: Final[frozenset[str]] = _MEASURED | {search_fold(name) for name in " ".join(_MORE_THINGS.split()).split("; ")}

#: The plurals a museum writes that no final "s" makes.
_PLURALS: Final[dict[str, str]] = {"men": "man", "women": "woman", "children": "child", "bodies": "body", "feet": "foot"}

#: A name shaped like a genre's, for the many too rare to have been measured.
_A_GENRE: Final[re.Pattern[str]] = re.compile(
    r"(^|\s)(art|arts|painting|paintings|portrait|portraits|portraiture|photography|photograph|landscape|landscapes"
    r"|still life|still lifes|seascape|cityscape|nude|nudes|genre|genre scene)$"
)


def is_what_a_picture_is_of(name: str, qid: str | None = None) -> bool:
    """Whether a shared subject is worth saying; by its item where it has one, and by its name, in the plural too."""
    if qid is not None and qid in _ITEMS:
        return False
    folded = search_fold(name)
    folded = _PLURALS.get(folded, folded)
    return folded not in _NAMES and folded.removesuffix("s") not in _NAMES and _A_GENRE.search(folded) is None


def telling_first[T](subjects: Iterable[T], *, title: str, name: Callable[[T], str], rare: Callable[[T], int]) -> list[T]:
    """These subjects, the ones that say most of the picture first.

    One its title names is what it is of. Then a person, a place or a scene with a
    name of its own, which its capital tells. Then what fewer of the library's works
    share, `rare`, and between equals the first by name, so the answer is always the same.
    """
    said = f" {search_fold(title)} "

    def place(subject: T) -> tuple[bool, bool, int, str]:
        words = name(subject)
        return f" {search_fold(words)} " not in said, not words[:1].isupper(), rare(subject), search_fold(words)

    return sorted(subjects, key=place)


__all__ = ["is_what_a_picture_is_of", "telling_first"]
