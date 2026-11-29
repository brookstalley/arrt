"""How the server hands every reader of museums and Wikidata the tap over one queue.

One queue per deployment (`Outbox.under(ART_ROOT)`), opened on first use and
shared by every tap, so every told document lands in one file in the order it
was read. Each plugin with a `tells` label gets a transport of its own, under its
own reader name (`TellingTransport`, `source`), and the Wikidata registry gets
one under `wikidata`, with its label (`arrt.library.heresay.registry`).
"""

from arrt.library.heresay import registry as registry_label
from arrt.library.heresay.tap import TellingTransport
from arrt.library.sources.plugin import Label, Tap
from arrt.persistence.heresay_outbox import Outbox

#: The source the registry's tells are queued under, and so its reader (`arrt-wikidata`).
REGISTRY_SOURCE = "wikidata"


def tap_over(outbox: Outbox) -> Tap:
    """What the loader asks for each plugin with a label: a transport of its own, telling `outbox`."""

    def tap(source: str, label: Label) -> TellingTransport:
        return TellingTransport(source=source, label=label, outbox=outbox)

    return tap


def registry_transport(outbox: Outbox) -> TellingTransport:
    """The transport the Wikidata registry asks on, telling `outbox` what its label marks."""
    return TellingTransport(source=REGISTRY_SOURCE, label=registry_label.tells, outbox=outbox)
