"""Which of the Wikidata registry's requests Heresay is told of: its label, kept here rather than beside it.

The registry is not a plugin, and a source may read the registry, never the
reverse, so the registry knows nothing of the plugin interface the label's
answers belong to. The host builds the registry on a tap with this label.
"""

from urllib.parse import parse_qs, urlsplit

from arrt.library.registry.wikidata import COMMONS_API
from arrt.library.sources.plugin import OutgoingRequest, TellFetch


def tells(request: OutgoingRequest) -> TellFetch | None:
    """What Commons says about one file, and nothing else.

    - **A GET of Commons' `imageinfo` for a file** is Commons' own record of the
      file (`world`): the file's name is the one a Wikidata item gave.
    - **The query service is not told.** The registry sends each query as a POST,
      with the query in its body, since a batch of identifiers runs past what a
      URL holds (`arrt.library.registry.wikidata.BATCH`). A told fetch carries
      only the address it was asked at, so the answer would reach Heresay without
      the query it answers. It waits until Heresay can keep a request's body with
      its answer.
    """
    if request.method != "GET":
        return None
    try:
        parts = urlsplit(request.url)
    except ValueError:
        return None
    if f"{parts.scheme}://{parts.netloc}{parts.path}" != COMMONS_API:
        return None
    params = parse_qs(parts.query)
    asks_imageinfo = params.get("action") == ["query"] and params.get("prop") == ["imageinfo"] and "titles" in params
    return TellFetch(audience="world") if asks_imageinfo else None
