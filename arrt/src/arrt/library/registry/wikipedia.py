"""The English Wikipedia's opening paragraph about a work, asked for by the article its Wikidata item names.

Asked only when nobody else has a description (`fact_sweep.py`): a museum's own
paragraph is about the picture in front of it, and this one is what is left.

**One host, written here, and no redirect followed.** The article's title comes
from the registry, which anyone can edit, so it is only ever a parameter of a
request to `_API`, never part of an address asked. An HTTP redirect is refused as
`wikidata.py` refuses one, and a wiki redirect is not resolved either: the article
of a work is the one its item links, and a title that has since become a redirect
leads to a page about something wider.

**The article must say it is about this work.** The answer carries the item its
page belongs to, and any other than the one asked about is no answer: a title can
be reused after an article is moved.

**What it wrote is text.** `extracts` with `explaintext` gives plain text, which
the caller escapes before it is kept as a description, so a `<` someone typed is a
`<`. The page's own address is built here from its title.

Every request names the deployment as Wikidata's do (`WIKIDATA_USER_AGENT`): one
Wikimedia policy covers both. Nothing about the library is in it but the title.
"""

import json
import re
import time
from dataclasses import dataclass
from typing import Any, Final, Protocol
from urllib.parse import quote

import httpx

from arrt.library.registry import QID, RegistryText, RegistryUnavailable

#: The one address asked.
_API: Final[str] = "https://en.wikipedia.org/w/api.php"

#: Where an article is read, before its title.
_ARTICLE: Final[str] = "https://en.wikipedia.org/wiki/"

#: Who a page credits, and the licence every article's text is under
#: (https://en.wikipedia.org/wiki/Wikipedia:Copyrights).
SOURCE: Final[str] = "Wikipedia"
LICENCE: Final[str] = "CC BY-SA 4.0"

#: How long one answer may take in all, and how much of it is read. An opening
#: is a few kilobytes; a body past this is not one.
TIMEOUT_SECONDS: Final[float] = 10.0
MAX_BYTES: Final[int] = 256 * 1024

#: The longest title MediaWiki allows, in bytes, and the longest paragraph kept
#: whole. Nothing is cut: half a sentence is not what the article says.
_MAX_TITLE_BYTES: Final[int] = 255
_MAX_PARAGRAPH_CHARS: Final[int] = 4_000

#: What cannot be in an article's title, so a value holding one is not a title:
#: `|` would ask for several, and `#` for a section.
_NOT_A_TITLE: Final[re.Pattern[str]] = re.compile(r"[\x00-\x1f\x7f#<>\[\]|{}]")

#: Brackets left holding nothing but punctuation when the extract drops a
#: pronunciation or a translation: "( ; )", "()".
_EMPTIED_BRACKETS: Final[re.Pattern[str]] = re.compile(r"\s*\([\s,;:]*\)")

#: Punctuation such an omission strands at the head of a bracket: "(; 1889)".
_STRANDED: Final[re.Pattern[str]] = re.compile(r"\(\s*[,;:]\s*")


@dataclass(frozen=True, slots=True)
class ArticleOpening:
    """The first paragraph of an article, as plain text, and the page it stands on."""

    text: RegistryText
    #: Built here from the article's title, on the one host this module names.
    url: str


class Encyclopedia(Protocol):
    """Where a work's description is read when no museum gives one."""

    def opening(self, article: str, *, about: str) -> ArticleOpening | None:
        """The opening paragraph of the article of this title, or None when it is not about the item `about`, or says nothing.

        Raises `RegistryUnavailable` when it could not be asked.
        """
        ...


class WikipediaClient:
    """The `Encyclopedia` over the English Wikipedia's API."""

    def __init__(self, *, user_agent: str, transport: httpx.BaseTransport | None = None) -> None:
        self._http = httpx.Client(
            headers={"User-Agent": user_agent, "Accept": "application/json"},
            transport=transport,
            timeout=TIMEOUT_SECONDS,
            follow_redirects=False,
        )

    def opening(self, article: str, *, about: str) -> ArticleOpening | None:
        if not QID.match(about):
            raise ValueError(f"{about!r} is not a Wikidata item id.")
        title = article.strip()
        if not title or _NOT_A_TITLE.search(title) or len(title.encode()) > _MAX_TITLE_BYTES:
            return None
        page = self._page(title)
        properties = page.get("pageprops")
        if not isinstance(properties, dict) or properties.get("wikibase_item") != about or "disambiguation" in properties:
            return None
        named, extract = page.get("title"), page.get("extract")
        if not isinstance(named, str) or not isinstance(extract, str):
            return None
        text = _first_paragraph(extract)
        if text is None:
            return None
        return ArticleOpening(text=RegistryText(text), url=_ARTICLE + quote(named.replace(" ", "_"), safe=":@!$*(),/~"))

    def close(self) -> None:
        self._http.close()

    def _page(self, title: str) -> dict[str, Any]:
        """The one page the API answers about, or an empty one where it has none by that title."""
        params = {
            "action": "query",
            "format": "json",
            "formatversion": "2",
            "prop": "extracts|pageprops",
            "ppprop": "wikibase_item|disambiguation",
            "exintro": "1",
            "explaintext": "1",
            "titles": title,
        }
        try:
            answer = json.loads(self._read(params))
        except ValueError as exc:
            raise RegistryUnavailable("Wikipedia's answer was not JSON.") from exc
        # An error is answered with HTTP 200 and an `error` in place of `query`.
        try:
            pages = answer["query"]["pages"]
        except (KeyError, TypeError) as exc:
            raise RegistryUnavailable("Wikipedia's answer was not the shape it documents.") from exc
        if not isinstance(pages, list) or len(pages) != 1 or not isinstance(pages[0], dict):
            raise RegistryUnavailable("Wikipedia did not answer about one page.")
        return pages[0]

    def _read(self, params: dict[str, str]) -> bytes:
        """The answer's body, given up on past `MAX_BYTES` or `TIMEOUT_SECONDS`, the second counted over the whole of it."""
        started = time.monotonic()
        body = bytearray()
        try:
            with self._http.stream("GET", _API, params=params) as response:
                if response.status_code != httpx.codes.OK:
                    # A redirect lands here too: see the module docstring.
                    raise RegistryUnavailable(f"Wikipedia answered HTTP {response.status_code}.")
                for chunk in response.iter_bytes():
                    body += chunk
                    if len(body) > MAX_BYTES:
                        raise RegistryUnavailable(f"Wikipedia's answer ran past {MAX_BYTES:,} bytes.")
                    if time.monotonic() - started > TIMEOUT_SECONDS:
                        raise RegistryUnavailable(f"Wikipedia's answer took longer than {TIMEOUT_SECONDS:g} seconds.")
        except httpx.HTTPError as exc:
            raise RegistryUnavailable(f"Wikipedia could not be reached: {exc}") from exc
        return bytes(body)


def _first_paragraph(extract: str) -> str | None:
    """The first paragraph of a plain-text opening, tidied of what the extract left behind; None where it is not one."""
    first = next((line for line in (line.strip() for line in extract.split("\n")) if line), "")
    text = " ".join(_STRANDED.sub("(", _EMPTIED_BRACKETS.sub("", first)).split())
    # A lead that ends on a colon introduces a list the extract dropped.
    if not text or text.endswith(":") or len(text) > _MAX_PARAGRAPH_CHARS:
        return None
    return text
