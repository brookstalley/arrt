"""The works, artists and topics a reply offers, read off what its tools returned.

A card is an item **the answer names that a tool returned**. A registry search
returns dozens of items and the answer is where the agent chose among them, so
the answer decides which become cards; the tool payloads decide what each card
says. A QID the answer names that no tool returned gets no card, so an item a
model invented is never offered for Get.

**A proposed arrangement is offered beside them** (`proposals_in`): each order the
agent proposed, as the last proposal of it had it. It names no item, so the answer
is not asked whether it means it; the last one made is what its words describe.

**So are the works it looked for bigger scans of** (`scans_in`), for the page to say
what is found as it comes.

The eval's scorer reads tool payloads through `items_in` too, so what it counts
as a work, an artist or a topic is what a curator is shown.
"""

import re
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from typing import Any, Literal, TypeIs

_QID = re.compile(r"\bQ[1-9][0-9]*\b")

Kind = Literal["work", "artist", "topic"]


@dataclass(frozen=True)
class Item:
    """One thing a tool returned, in the fields a card shows."""

    kind: Kind
    qid: str
    #: A work's title, an artist's name, a topic's label.
    label: str
    #: A work's makers, an artist's years, a topic's kinds: one line under the label.
    detail: str
    #: The library's own id when it holds this: an artwork id for a work, an artist id for an artist.
    held: str | None = None
    #: A topic's kinds as the registry gives them (`period`, `movement`, …); empty otherwise.
    kinds: tuple[str, ...] = ()
    image: str | None = None

    def card(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "qid": self.qid,
            "label": self.label,
            "detail": self.detail,
            "held": self.held,
            "kinds": list(self.kinds),
            "image": self.image,
        }


def qids_named(text: str) -> list[str]:
    """Every QID in `text`, once each, in the order it first appears."""
    return list(dict.fromkeys(_QID.findall(text)))


def items_in(payload: object) -> dict[str, Item]:
    """Every work, artist and topic anywhere in one tool payload, by QID.

    Read by shape, not by which action answered, because the same work comes
    back from a search, an artist's page and a topic's works in the same
    fields. What does not take one of the three shapes is not an item:
    museums (`holdings`, `holders`) carry a name and a QID but neither years
    nor an artist id.
    """
    found: dict[str, Item] = {}
    for node in _dicts(payload):
        item = _item(node)
        if item is not None:
            _keep(found, item)
    return found


def cards_for(answer: str, payloads: Iterable[object]) -> list[dict[str, Any]]:
    """The cards a reply offers: each item the answer names that some payload returned, in the answer's order."""
    known: dict[str, Item] = {}
    for payload in payloads:
        for item in items_in(payload).values():
            _keep(known, item)
    return [known[qid].card() for qid in qids_named(answer) if qid in known]


def proposals_in(payloads: Iterable[object]) -> list[dict[str, Any]]:
    """The arrangements a reply proposes (`art_theme(action='propose')`), the last of each order, as they were last made.

    Of each order rather than of all, because one request can ask for several
    ("by date, or by school?"), and the earlier proposals of one order are its
    drafts: the works still to be placed are placed by proposing again.
    """
    last: dict[str, dict[str, Any]] = {}
    for payload in payloads:
        proposal = payload.get("proposal") if isinstance(payload, Mapping) else None
        if isinstance(proposal, dict) and isinstance(by := proposal.get("arranged_by"), str):
            last.pop(by, None)
            last[by] = proposal
    return list(last.values())


def scans_in(payloads: Iterable[object]) -> list[dict[str, Any]]:
    """The works a reply looked for bigger scans of (`art_scans`' `look` and `status`), once each, in the order asked.

    Only which works: the search goes on after the reply has ended, so the page asks
    how each stands (`GET /api/better-scans`) rather than being told how it stood.
    """
    asked: dict[str, dict[str, Any]] = {}
    for payload in payloads:
        known = payload.get("better_scans") if isinstance(payload, Mapping) else None
        for work in known if isinstance(known, list) else ():
            if isinstance(work, Mapping) and isinstance(artwork_id := work.get("artwork_id"), str):
                asked.setdefault(artwork_id, {"artwork_id": artwork_id, "title": work.get("title")})
    return list(asked.values())


def _keep(known: dict[str, Item], item: Item) -> None:
    """Add `item` to `known`, where the same item seen twice, once marked held, keeps the library's answer."""
    standing = known.get(item.qid)
    if standing is None or (standing.held is None and item.held is not None):
        known[item.qid] = item


def _item(node: Mapping[str, Any]) -> Item | None:
    return _held_work(node) or _registry_item(node)


def _held_work(node: Mapping[str, Any]) -> Item | None:
    """A work the library holds, as `art_catalogue(action='get')` gives it: its item is `wikidata_qid`."""
    if not (_is_qid(node.get("wikidata_qid")) and isinstance(node.get("artwork_id"), str) and isinstance(node.get("title"), str)):
        return None
    artist = node.get("artist")
    maker = _text(artist.get("name")) if isinstance(artist, Mapping) else _text(artist)
    return Item("work", node["wikidata_qid"], node["title"], maker or "", held=node["artwork_id"])


def _registry_item(node: Mapping[str, Any]) -> Item | None:
    """A work, artist or topic as the registry actions give one: its item is `qid`."""
    qid = node.get("qid")
    if not _is_qid(qid):
        return None
    if "title" in node:
        title = node.get("title")
        if not isinstance(title, str):
            return None
        held = node.get("held_artwork_ids") or ()
        return Item("work", qid, title, _makers(node), held=held[0] if held else None, image=_text(node.get("image")))
    name = node.get("name")
    if isinstance(name, str) and ("artist_id" in node or "born" in node):
        return Item("artist", qid, name, _years(node), held=_text(node.get("artist_id")))
    label = node.get("label")
    if isinstance(label, str):
        kinds = tuple(str(kind) for kind in node.get("kinds") or ())
        return Item("topic", qid, label, ", ".join(kinds), kinds=kinds)
    return None


def _is_qid(value: object) -> TypeIs[str]:
    return isinstance(value, str) and _QID.fullmatch(value) is not None


def _makers(work: Mapping[str, Any]) -> str:
    creators = work.get("creators") or ([work["creator"]] if work.get("creator") else [])
    return ", ".join(str(creator.get("name")) for creator in creators if isinstance(creator, Mapping) and creator.get("name"))


def _years(person: Mapping[str, Any]) -> str:
    born, died = person.get("born"), person.get("died")
    if born is not None and died is not None:
        return f"{born}–{died}"
    if born is not None:
        return f"born {born}"
    return "" if died is None else f"died {died}"


def _text(value: object) -> str | None:
    return value if isinstance(value, str) and value else None


def _dicts(value: object) -> Iterator[Mapping[str, Any]]:
    if isinstance(value, Mapping):
        yield value
        for child in value.values():
            yield from _dicts(child)
    elif isinstance(value, list):
        for child in value:
            yield from _dicts(child)
