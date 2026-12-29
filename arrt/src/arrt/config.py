"""Deployment configuration for the server.

Every value here differs between the dev Mac and the Pi, so none of them may
be a literal in source. A fresh checkout runs by copying `.env.example` to
`.env` and filling it in — never by editing a module.

Resolution is a function rather than module-level constants, unlike the 2024
server's `config.py`, and the difference is deliberate: importing this module
must not require an environment, or the test suite and every tool that merely
wants to read a docstring would need one. Fail-fast is preserved by resolving
at process start, which is where a missing value should stop things.
"""

import os
import re
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Final

from dotenv import load_dotenv

from arrt.counting import agree
from arrt.defaults import (
    DEFAULT_MAT_CANDIDATES_ESTIMATE_USD,
    DEFAULT_PREVIEW_MAX_BYTES,
    DEFAULT_SOURCE_ORDER,
    DEFAULT_WALL_NAME,
    MANIFEST_V2_FILENAME_TEMPLATE,
    heartbeat_path_in,
    manifest_v2_path_in,
)
from arrt.library.discovery_settings import DiscoverySettings
from arrt.library.services.quality import QualityProfile
from arrt.library.setting_declarations import Limits, SettingRefused, from_environment

#: The catalogue's filename under `ART_ROOT`. Not configurable: the server, a Player
#: and the backup path need to agree on where the catalogue is, and a setting
#: is just a way for them to stop agreeing.
CATALOGUE_FILENAME: Final[str] = "catalogue.sqlite"

#: Where thumbnails are cached under `ART_ROOT`. Derived and device-independent:
#: regenerated on whatever machine needs them, never copied between machines.
THUMBNAILS_DIRNAME: Final[str] = "thumbs"

#: Where candidate previews were cached under `ART_ROOT` before the picture
#: store. Nothing writes here any more: at startup the import moves every file a
#: row names into `pictures/` and repoints the row, and the operator removes the
#: directory by hand once the import's log line reports `done`.
PREVIEWS_DIRNAME: Final[str] = "previews"

#: Where every picture Arrt fetches from outside is kept under `ART_ROOT`
#: (`library/services/pictures.py`). Kept forever, re-encoded as JPEG, and kept
#: apart from `thumbs/`: a thumbnail is derived from a master the catalogue
#: holds, a picture here was fetched from a source, and neither is transported
#: or backed up.
PICTURES_DIRNAME: Final[str] = "pictures"

#: Where acquired master images are written under `ART_ROOT`. Upstream and
#: expensive: this is the half of the tree rsync carries and nothing regenerates,
#: so it is never confused with the derived directories beside it.
ORIGINALS_DIRNAME: Final[str] = "raw"


#: The file answers from slow foreign sources are kept in under `ART_ROOT`
#: (`persistence/kept.py`). **Disposable**: deleting it costs the next visit to
#: each page one more question and loses nothing else, which is why it is a
#: file apart from the catalogue and the backup skips it.
KEPT_ANSWERS_FILENAME: Final[str] = "kept-answers.sqlite"

#: Where a tiled fetch stores tiles as it walks the grid. **Working space, not
#: storage**: it exists so a fetch that came back partial can be retried without
#: re-downloading what already arrived, and it is reclaimed per work as soon as
#: that work holds a complete image. Retained after a partial fetch, which is the
#: one case the tiles are worth what they cost.
TILE_CACHE_DIRNAME: Final[str] = "tile-cache"

#: Where source plugins keep files of their own, one directory each
#: (`SourceContext.data_dir`). **Reconstructible, not backed up**: a plugin keeps
#: here only what it can fetch again, such as a copy of a holder's open data.
SOURCE_DATA_DIRNAME: Final[str] = "sources"

#: How the loader names itself to the sites it fetches from.
#:
#: **Truthful by default, which is a change from the 2024 pipeline.** That code
#: sent a hardcoded Chrome-on-Windows string — a claim to be software it is not,
#: made to servers whose operators use it to decide how to treat traffic. The
#: same reasoning already governs `ARTIC_USER_AGENT` (read by the Art Institute
#: plugin, `library/sources/artic.py`), whose absence leaves the Art Institute
#: out rather than let this product misrepresent whoever runs it:
#: a default is acceptable here only because this one misrepresents nobody.
#: Deployments that want a contact address in it should set their own.
DEFAULT_ACQUISITION_USER_AGENT: Final[str] = "arrt (+https://github.com/brookstalley/arrt)"

#: The binary that walks a tile grid. A name rather than a path: it is resolved
#: off `PATH` at call time, which is why `deploy/` has to give the units a `PATH`
#: that contains it.
DEFAULT_TILE_BINARY: Final[str] = "dezoomify-rs"

#: The largest original to hold, per side, from either fetch route: the tiled
#: fetch assembles no more, and a direct fetch's image over it is reduced to it
#: if it is a JPEG and refused if not. It also sets how many pixels the process
#: decodes at all (`imaging.bound_decodes`: four times its square, and never
#: fewer than Pillow's default decodes, so held originals still open). Carried
#: forward from the 2024 pipeline, which ran the wall at this ceiling for two
#: years — a 4K canvas needs far less, and the headroom is what lets a future
#: panel or a crop use the same master rather than re-acquiring it. The name is
#: the tiled route's, from before it bounded both.
DEFAULT_TILE_MAX_PIXELS: Final[int] = 8192

#: How long one tiled fetch may run before it is abandoned. Generous because it
#: bounds a walk over hundreds of tiles against a throttled museum server, and the
#: throttle is deliberate — the alternative to waiting is hammering an institution
#: that asked us not to. It exists at all because the binary prompts interactively
#: in more than one situation, and a service with no ceiling would wait forever.
DEFAULT_TILE_TIMEOUT_SECONDS: Final[int] = 1800

#: The largest single image a `direct_http` source may serve. Enforced while
#: streaming rather than trusted from a header, because the ceiling exists to
#: protect the disk and a header is the source's claim about itself.
DEFAULT_MAX_IMAGE_BYTES: Final[int] = 512 * 1024 * 1024

#: Free space that must remain after an acquisition, below which one is refused.
#:
#: **This guards the catalogue, not the fetch.** `catalogue.sqlite` sits on the
#: same device as the image tree, and a full disk during a write is the classic
#: SQLite corruption story on the consumer flash `operational-spec.md` § Risks
#: names as the top operational risk — so the floor is sized to leave the
#: irreplaceable asset room to work, not to predict how large any one work is.
#: Two gigabytes is comfortably more than the largest single work in flight
#: (tiles plus assembled master) and small enough not to refuse work on a card
#: with ordinary headroom.
DEFAULT_MIN_FREE_BYTES: Final[int] = 2 * 1024 * 1024 * 1024

#: Loopback unless a deployment says otherwise. On the Pi the server was reached
#: over the operator's network rather than published on it; in the NAS container
#: the image sets `CURATION_HOST=0.0.0.0` and the house's LAN-only reverse proxy
#: is the boundary (the owner's ruling of 2026-10-02, `security-model.md`
#: § Trust Boundary). A default that binds every interface would be a decision
#: no one made.
DEFAULT_HOST: Final[str] = "127.0.0.1"
DEFAULT_PORT: Final[int] = 8770

#: One DNS name as a `Host` header carries it without its port: labels of
#: letters, digits and hyphens, separated by dots.
_HOSTNAME: Final[re.Pattern[str]] = re.compile(r"[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?(\.[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)*")

#: What a wall that has chosen no pace of its own plays at. Carried
#: forward from the 2024 server, which ran the wall at three minutes on shuffle —
#: this is the behaviour on the wall today, and changing it silently at cutover
#: would be a regression nobody asked for.
DEFAULT_ROTATION_INTERVAL_SECONDS: Final[int] = 180
DEFAULT_ROTATION_SHUFFLE: Final[bool] = True
#: How often the catalogue is backed up when `BACKUP_DIR` is set: daily, as
#: `operational-spec.md` § Backup and Restore plans, plus once at every start.
DEFAULT_BACKUP_INTERVAL_SECONDS: Final[int] = 24 * 60 * 60
#: Generations kept. Two weeks of dailies: a backup that quietly stopped is
#: seen on the health panel long before the last good one ages out.
DEFAULT_BACKUP_KEEP: Final[int] = 14

#: The quality profile's minimum: the shortest long edge, in pixels, a picture
#: may have and still be chosen without a curator asking for it. Pictures below
#: it are shown, labelled and selectable; the minimum withholds nothing from a
#: curator. 1,000 px is the owner's figure (2026-10-06: "on a 1080p display with
#: a mat that's about right for a minimum").
DEFAULT_QUALITY_MINIMUM_PX: Final[int] = 1000

#: Settings this server no longer reads, and what replaced each. A deployment's
#: `.env` outlives the code that read it, and a key that silently stops working
#: looks exactly like one still in force, so startup names each one still set.
RETIRED_SETTINGS: Final[dict[str, str]] = {
    "RESOLUTION_FLOOR_INCHES": (
        "the floor is a quality profile in pixels now, which names no screen; set QUALITY_MINIMUM_PX "
        f"(default {DEFAULT_QUALITY_MINIMUM_PX}) and remove RESOLUTION_FLOOR_INCHES"
    ),
    # The intent-forming conversation was retired for Ask's agent, whose model is
    # ASK_MODEL and whose cost is read off each reply rather than estimated.
    **{
        key: "the conversation was retired for Ask, whose model is ASK_MODEL; remove " + key
        for key in (
            "CONVERSATION_MODEL",
            "CONVERSATION_MAX_OUTPUT_TOKENS",
            "CONVERSATION_INPUT_COST_USD_PER_MTOK",
            "CONVERSATION_OUTPUT_COST_USD_PER_MTOK",
            "CONVERSATION_INPUT_TOKENS",
        )
    },
}


def retired_settings_in(environ: dict[str, str] | os._Environ[str]) -> list[str]:
    """One sentence for each retired setting `environ` still sets, in the order they are listed."""
    return [f"{key} is no longer read: {reason}." for key, reason in RETIRED_SETTINGS.items() if environ.get(key)]


#: How many works a run may offer from a wired collection, on top of the list it
#: proposed. A bound rather than everything held, because the collection's supply
#: dwarfs a work list — one real run's four artists have 69 offerable works
#: between them, and Ellsworth Kelly alone has 51.
#:
#: **At that ratio the bound is the selection mechanism, not a safety rail**, and
#: nothing else can be: the museum's relevance score survives a filter-only query
#: and cannot order the candidates (`artic-api-findings.md`). So the works kept
#: are taken round-robin across the artists the run named, and this number is how
#: many rounds that gets. Twelve is about half a typical run's twenty-odd works,
#: which keeps a supplement visibly secondary to the list the curator asked for
#: while still giving a four-artist run three works each.
DEFAULT_OFFERED_WORKS_PER_RUN: Final[int] = 12

#: How many web searches phase 1 may make. Flat, because phase 1's entire job is
#: to *produce* the work count that phase 2's allowance derives from — there is
#: nothing to derive from yet.
DEFAULT_PHASE1_SEARCH_ALLOWANCE: Final[int] = 10

#: How many web searches phase 2 may make for each work phase 1 proposed.
DEFAULT_PHASE2_SEARCHES_PER_WORK: Final[int] = 2

#: What one web search costs, in USD. Search bills as provider credits alongside
#: tokens rather than to a separate account, so one ceiling covers both.
#:
#: **This is a price for one back-end, not for searching in general**, and it has
#: to agree with `DEFAULT_DISCOVERY_SEARCH_ENGINE`. Parallel billed $0.005 a
#: request when it was last measured, on 2026-12-22, flat at one result and at
#: ten (`openrouter-api-findings.md` § The paid drift probes, by hand, which the
#: config tests read this figure from). Back-ends are priced apart, so a
#: deployment that changes the engine re-measures this rather than assuming the
#: same fee, or every pre-run estimate is priced for a back-end the run does not use.
DEFAULT_SEARCH_COST_USD: Final[str] = "0.005"

#: What the discovery model costs per million tokens, in USD.
DEFAULT_INPUT_COST_USD_PER_MTOK: Final[str] = "0.14"
DEFAULT_OUTPUT_COST_USD_PER_MTOK: Final[str] = "0.28"

#: What one phase-1 run may consume, as a bound rather than a typical figure.
#:
#: **Re-based 2026-08-02 against a measured run**, from 490,000 / 30,000. A real
#: run billed 3,453 input and 1,608 output tokens, because the web plugin injects
#: *excerpts* rather than whole pages — the old input figure was a cost analysis's
#: basis for a *whole* run being spent on phase 1 alone, and it made the estimate
#: shown to a curator about twenty times the actual.
#:
#: Bounds, not the measurement: an estimate a run may freely exceed is not one.
#: Input is roughly twice the measured consumption at the configured ten search
#: results, which is headroom for a long intent and long excerpts. Output is the
#: reservation itself (`DEFAULT_DISCOVERY_MAX_OUTPUT_TOKENS`) — a true physical
#: bound, since it is the ceiling the provider prices and refuses against.
#:
#: **They are near-equal even though real consumption is input-heavy**, and that
#: is a consequence worth knowing rather than an oversight: the old basis put
#: output at 6% of tokens, which made output price nearly irrelevant to model
#: choice. It is not irrelevant now, and a model billing $2.50/M output is priced
#: accordingly. `nonfunctional-requirements.md` § Cost Constraints carries the
#: reordered table; the chosen model is cheapest on either basis.
#:
#: Re-basing was safe to do here and not before **because phase 2 was measured at
#: the same time and consumes no tokens at all**: it queries museum APIs, which
#: are free, and establishes identity by local comparison. Before that was known,
#: correcting phase 1 alone would have traded a visible overstatement for an
#: invisible understatement of the run as a whole.
DEFAULT_PHASE1_INPUT_TOKENS: Final[int] = 8_000
DEFAULT_PHASE1_OUTPUT_TOKENS: Final[int] = 8_000

#: Which model phase 1 asks. A **floating** alias rather than a dated snapshot, so
#: a snapshot retirement cannot break the only paid path in a household product.
#: The dated pin is cheaper by about a third, which against a $20 ceiling does not
#: decide anything.
DEFAULT_DISCOVERY_MODEL: Final[str] = "deepseek/deepseek-v4-flash"

#: The output reservation, in tokens. **A correctness value, not a tuning knob.**
#: The provider prices the maximum output a request could produce and refuses the
#: call when that reservation exceeds the credit remaining — so leaving it unset
#: means the model's own ceiling is reserved, and a nearly empty key then refuses
#: everything at full credit. Large enough for a long work list, small enough that
#: the reservation is a rounding error against a monthly limit.
DEFAULT_DISCOVERY_MAX_OUTPUT_TOKENS: Final[int] = 8_000

#: How many pages one web search may return. **Breadth is free**: the fee is
#: charged per search request and was measured identical at one, three, five and
#: ten results, so a lower number saves nothing and sees less.
DEFAULT_DISCOVERY_SEARCH_RESULTS: Final[int] = 10

#: Which web-search back-end phase 1 pins. **Pinned so that a model change
#: cannot change how the product searches**: the provider's default follows the
#: *model*, so an unset engine makes the search back-end a side effect of
#: `DISCOVERY_MODEL`.
#:
#: Why this back-end: across sixteen "resolve a named work to the museum that
#: holds it" cases and a recency-bound intent (2026-08-02), Exa, Parallel and
#: Perplexity each found the holding institution every time and returned the
#: same share of in-period citations, and Parallel then cost a fifth as much a
#: request. On 2026-12-22 it billed $0.005, the fee the other two had billed in
#: August; theirs were not re-measured, and the same calls still cost less in
#: total through it than through Exa, by an amount nobody recorded. So its price
#: advantage per request is no longer measured.
DEFAULT_DISCOVERY_SEARCH_ENGINE: Final[str] = "parallel"

#: Which model chooses mat colours. A **floating** alias for the same reason
#: `DEFAULT_DISCOVERY_MODEL` is one: a dated snapshot can be retired out from
#: under a household product.
#:
#: **Chosen 2026-08-03 on cost, having first cleared the bar.** Across ten real
#: corpus images it was the only candidate to return a usable answer every time,
#: it is the cheapest of those that did at ~$0.000063 a call, and it never
#: proposed a mat lighter than the artwork — the one failure that glares on an
#: emissive panel, and the one both cheaper candidates committed.
#: `openrouter-api-findings.md` carries the measurements.
DEFAULT_MAT_MODEL: Final[str] = "qwen/qwen3.7-flash"

#: The mat call's output reservation, in tokens. **A correctness value, not a
#: tuning knob**, and far larger than a typical answer on purpose.
#:
#: The provider prices the maximum output a request could produce, and a
#: reservation that does not clear the model's *reasoning* budget produces a
#: billed call that returns empty content with `finish_reason='length'` — money
#: spent for nothing, and a work quietly matted by the mechanical fallback.
#: Measured: a reasoning model given 700 tokens answered nothing five times out of
#: five, and answered correctly five times out of five at 3,000.
#:
#: **Raised from 2,000 after a corpus run, and the reason is that the overrun is
#: intermittent.** The chosen model reasons in about 160 tokens on most works, and
#: on one Miró it exceeded 2,000 — then came in under it when the identical call
#: was repeated. So the failure is not a property of a work that could be
#: predicted from it, and sizing the reservation to typical consumption buys a
#: tail of silently-mechanical mats.
#:
#: **Headroom is close to free**, which is what makes this the easy call: the
#: provider bills the tokens actually emitted, not the reservation. The same work
#: cost $0.000064 at 2,000 and $0.000077 at 8,000. The reservation is priced only
#: when it is *refused* — a 402 against remaining credit — which is a different
#: failure with a different remedy.
DEFAULT_MAT_MAX_OUTPUT_TOKENS: Final[int] = 8_000

#: Which model answers in Ask. Chosen by measurement, not by price alone
#: (`ask-agent-findings.md`): it passed every Ask-shaped request in at most three
#: steps for about $0.003 a reply. The cheaper qwen was as reliable and three
#: times slower, and deepseek ran away on open requests.
DEFAULT_ASK_MODEL: Final[str] = "anthropic/claude-haiku-5.5"

#: How many times Ask's agent may ask its model in one reply before it is
#: stopped. Set from the measured maximum of the default model, 7 for "like Warhol,
#: but modern" (2026-12-29), with headroom for a harder request. A per-reply bound,
#: not the spending ceiling: that is the provider key's limit.
DEFAULT_ASK_STEP_LIMIT: Final[int] = 12

#: The longest edge, in pixels, of the copy of the artwork the mat model sees.
#: Images bill inside `prompt_tokens`, so this is the one dial on what a mat call
#: costs. 768 is enough for a model to read a palette and a composition, and a
#: master at gallery resolution would otherwise be sent whole.
DEFAULT_MAT_IMAGE_MAX_EDGE: Final[int] = 768

#: The highest TCP port number there is.
_HIGHEST_PORT: Final[int] = 65535

#: Settings fields that must never reach a log line, declared once here rather
#: than remembered at each site that logs. `Settings.redacted()` walks this set
#: and so does the guard over it, so declaring a secret is what gets it both
#: redacted and checked — a guard that only knows the secrets someone remembered
#: to add to it is the shape that silently stops covering the newest one.
_SECRET_FIELDS: Final[frozenset[str]] = frozenset({"openrouter_api_key"})


class ConfigError(RuntimeError):
    """A required deployment value is missing or unusable."""


#: The three variables that say where Heresay is and how Arrt is known to it:
#: all of them, or none.
HERESAY_VARIABLES: Final[tuple[str, ...]] = ("HERESAY_URL", "HERESAY_KEY_FILE", "HERESAY_ENVIRONMENT")


@dataclass(frozen=True, slots=True)
class HeresaySettings:
    """Where Heresay is, the file its key is in, the environment it must say it serves, and whether to send.

    The key is not held here: it is read from its file when sending starts
    (`read_key`), so no settings object, `redacted()` included, ever carries it.
    """

    url: str
    key_file: Path
    environment: str
    send: bool

    def read_key(self) -> str:
        """The key, from its file, stripped. Refused by name, never by its value, when it cannot be read or is empty."""
        try:
            key = self.key_file.read_text(encoding="utf-8").strip()
        except (OSError, UnicodeDecodeError) as exc:
            raise ConfigError(f"HERESAY_KEY_FILE names {self.key_file}, which cannot be read ({type(exc).__name__}).") from exc
        if not key:
            raise ConfigError(f"HERESAY_KEY_FILE names {self.key_file}, which holds no key.")
        return key


def _heresay() -> HeresaySettings | None:
    """Heresay's settings, or None when none of its variables is set; partial configuration is refused by name."""
    given = {name: os.environ.get(name, "").strip() for name in HERESAY_VARIABLES}
    send = _flag("HERESAY_SEND", default=False)
    missing = [name for name, value in given.items() if not value]
    if len(missing) == len(HERESAY_VARIABLES):
        if send:
            raise ConfigError(f"HERESAY_SEND is on, and {', '.join(missing)} are not set. Set all three, or turn sending off.")
        return None
    if missing:
        named = [name for name in HERESAY_VARIABLES if name not in missing]
        raise ConfigError(
            f"{', '.join(named)} {agree(len(named), 'is', 'are')} set, and {', '.join(missing)} "
            f"{agree(len(missing), 'is', 'are')} not: Heresay needs all three, or none. Check .env."
        )
    return HeresaySettings(
        url=given["HERESAY_URL"],
        key_file=Path(given["HERESAY_KEY_FILE"]),
        environment=given["HERESAY_ENVIRONMENT"],
        send=send,
    )


@dataclass(frozen=True, slots=True)
class Settings:
    """The resolved deployment values the server runs on."""

    art_root: Path
    catalogue_path: Path
    host: str
    port: int
    #: What this deployment's one wall is called, **used only when the catalogue
    #: has no wall yet**. Once a wall exists the name is the curator's and this
    #: value stops being consulted, so changing it later renames nothing — which
    #: is why it is not simply read wherever a wall's name is wanted.
    wall_name: str
    rotation_interval_seconds: int
    rotation_shuffle: bool
    #: The household settings the environment gives, by key, as text, each
    #: checked (`library/services/settings.py`). A setting given here is locked:
    #: the browser and MCP show it and cannot change it. `LABEL_UNITS` is one.
    environment_settings: Mapping[str, str]
    #: Where the catalogue's backups go, or None when this deployment takes none
    #: (the health panel then says no backup has been recorded). A directory on
    #: storage other than the art root's, so losing one does not lose the other.
    backup_dir: Path | None
    backup_interval_seconds: int
    backup_keep: int
    #: The quality profile's minimum, in pixels on the long edge.
    quality_minimum_px: int
    #: What acquisition may fetch, how, and what it refuses to risk. The free
    #: space floor is the one that is not about images at all — see its default.
    acquisition_user_agent: str
    tile_binary: str
    tile_max_pixels: int
    tile_timeout_seconds: int
    max_image_bytes: int
    min_free_bytes: int
    #: The memory ceiling on a preview body, distinct from the two disk ceilings
    #: above because it bounds a read that never reaches the filesystem.
    preview_max_bytes: int
    #: What discovery is allowed to do, and what a provider charges for doing it.
    #: Prices move — one recorded model price drifted 28% in twelve days — and the
    #: allowances are policy a household sets, so none of these may be a literal
    #: in source.
    phase1_search_allowance: int
    phase2_searches_per_work: int
    offered_works_per_run: int
    search_cost_usd: Decimal
    input_cost_usd_per_mtok: Decimal
    output_cost_usd_per_mtok: Decimal
    phase1_input_tokens: int
    phase1_output_tokens: int
    #: How phase 1 reaches its provider. Separate from the allowances above
    #: because these configure the *engine*, while those configure what the
    #: service layer may authorise — and only one of the two is a policy a
    #: household sets.
    discovery_model: str
    discovery_max_output_tokens: int
    discovery_search_results: int
    #: Which web-search back-end phase 1 pins. Never `None` in a resolved
    #: configuration: leaving it to the provider's default makes the back-end a
    #: side effect of `discovery_model`, because that default resolves to the
    #: model provider's native search where one exists and to Exa where none does.
    #: `DEFAULT_DISCOVERY_SEARCH_ENGINE` carries which one and why.
    discovery_search_engine: str = DEFAULT_DISCOVERY_SEARCH_ENGINE
    #: How the mat engine reaches its provider. Its own model rather than
    #: `discovery_model`, because the two ask for different things: discovery
    #: wants a text model that searches, and this one has to see a picture. A
    #: single setting would make either choice a constraint on the other.
    mat_model: str = DEFAULT_MAT_MODEL
    mat_max_output_tokens: int = DEFAULT_MAT_MAX_OUTPUT_TOKENS
    mat_image_max_edge: int = DEFAULT_MAT_IMAGE_MAX_EDGE
    #: What *Ask for three…* is shown to cost before it is pressed
    #: (`MAT_CANDIDATES_ESTIMATE_USD`): a bound for the configured mat model, shown
    #: as its tier, and never a limit (`DEFAULT_MAT_CANDIDATES_ESTIMATE_USD`).
    mat_candidates_estimate_usd: Decimal = Decimal(DEFAULT_MAT_CANDIDATES_ESTIMATE_USD)
    #: The key everything paid runs through. Optional: a deployment without one
    #: serves the whole catalogue and refuses only to *start* a discovery run,
    #: which is a far better failure than refusing to boot.
    openrouter_api_key: str | None = None
    #: The month's budget the sidebar measures spend against when the key has no
    #: limit of its own (`MONTHLY_BUDGET_USD`). Display only and never enforced:
    #: on a key with a monthly limit the provider's own figure is shown instead,
    #: and the provider's limit is the only thing that stops spending.
    monthly_budget_usd: Decimal | None = None
    #: Source plugins by name, most preferred first; plugins it does not name
    #: follow, by name. Order only breaks a tie between images ranked level,
    #: because every finder is asked at once. The default is the owner's ruling of
    #: 2026-10-01: Commons, then the Art Institute.
    source_order: tuple[str, ...] = DEFAULT_SOURCE_ORDER
    #: How this deployment identifies itself to Wikidata's query service, which
    #: refuses or blocks callers without a descriptive agent and contact details
    #: (`wikidata-findings.md`). **No default**: sending someone else's
    #: identifier, or a default pretending to be one, would misrepresent whoever
    #: runs this to a third party. Unset switches matching off, and the registry
    #: features say so.
    #: Wikipedia is asked under it too.
    wikidata_user_agent: str | None = None
    #: Which model Ask's agent runs on (`ASK_MODEL`).
    ask_model: str = DEFAULT_ASK_MODEL
    #: Model replies one Ask reply may take (`ASK_STEP_LIMIT`).
    ask_step_limit: int = DEFAULT_ASK_STEP_LIMIT
    #: A SearXNG instance for Ask's web search (`SEARXNG_URL`). Unset, Ask is
    #: offered no web search and reads only the library and Wikidata.
    searxng_url: str | None = None
    #: The names this server answers to besides `localhost` and an IP address
    #: (`arrt.http.hosts`). Empty unless a deployment reaches the server by name,
    #: which is when it must list the name or be refused by it.
    allowed_hosts: frozenset[str] = frozenset()
    #: Where Heresay is and whether to send to it, or None while this deployment
    #: names none. The queue fills either way; nothing is sent unless `send`.
    heresay: HeresaySettings | None = None

    @property
    def discovery_settings(self) -> DiscoverySettings:
        """The discovery allowances and prices, as the service layer wants them.

        Composed here because every input is a deployment value, and the
        service that reads them should take one object
        it can be handed in a test rather than eight it has to be given.
        """
        return DiscoverySettings(
            phase1_search_allowance=self.phase1_search_allowance,
            phase2_searches_per_work=self.phase2_searches_per_work,
            offered_works_per_run=self.offered_works_per_run,
            search_cost_usd=self.search_cost_usd,
            input_cost_usd_per_mtok=self.input_cost_usd_per_mtok,
            output_cost_usd_per_mtok=self.output_cost_usd_per_mtok,
            phase1_input_tokens=self.phase1_input_tokens,
            phase1_output_tokens=self.phase1_output_tokens,
        )

    def manifest_v2_path(self, wall_id: str) -> Path:
        """Where one wall's feed is published, the name `DisplaySettings` gives it too.

        **A method taking a wall rather than a field**, because there is no such
        thing as "the manifest path" any more: the file set is indexed by wall,
        and a settings object holding one path is what would let a second wall's theme
        overwrite the first wall's file.

        **Production reaches these paths through `DisplaySettings`, not here, and
        this pair stays anyway.** A review once flagged both as callerless
        and they were briefly deleted — wrongly. The concern a callerless read
        usually names is a second answer that can drift from the first, and there
        is no second answer: this and `DisplaySettings` both delegate to
        `manifest_v2_path_in`, which is the one derivation. What is left is a
        convenience on the object that owns `art_root`, which is where a reader
        asking "where would this wall's feed be" looks first.
        """
        return manifest_v2_path_in(self.art_root, wall_id)

    def heartbeat_path(self, wall_id: str) -> Path:
        """Where the display serving one wall reports. Read here, never written.

        Kept for the reason recorded on `manifest_v2_path` above.
        """
        return heartbeat_path_in(self.art_root, wall_id)

    @property
    def manifest_pattern(self) -> str:
        """What the walls' feeds are called, with the wall id left standing.

        For the startup line, which is read before any wall id is in anyone's
        hand. The resolved root with the placeholder still standing puts a wrong
        `ART_ROOT` one `journalctl` away without inventing a wall to name.
        """
        return str(self.art_root / MANIFEST_V2_FILENAME_TEMPLATE)

    @property
    def thumbnails_path(self) -> Path:
        """Where the browser surface's thumbnails are cached.

        Derived and device-independent, so it is regenerated rather than
        transported. Deliberately **not** `tv-thumbs/`, which holds images
        downloaded from the television keyed by its own content ids — per-device
        television state, the class this catalogue exists to keep out.
        """
        return self.art_root / THUMBNAILS_DIRNAME

    @property
    def originals_path(self) -> Path:
        """Where acquired master images live.

        Upstream rather than derived: nothing regenerates these. The backup
        carries the catalogue alone, so these are the storage's own snapshots'
        to keep; a master whose row survives its file is not re-fetched today.
        """
        return self.art_root / ORIGINALS_DIRNAME

    @property
    def kept_answers_path(self) -> Path:
        """Where answers from slow foreign sources are kept across restarts. Disposable."""
        return self.art_root / KEPT_ANSWERS_FILENAME

    @property
    def tile_cache_path(self) -> Path:
        """Working space for tiled fetches: reclaimed per work as each completes, and swept of tiles no retry will use."""
        return self.art_root / TILE_CACHE_DIRNAME

    @property
    def source_data_path(self) -> Path:
        """Where source plugins keep what they can fetch again, each in a directory named after it."""
        return self.art_root / SOURCE_DATA_DIRNAME

    @property
    def pictures_path(self) -> Path:
        """Where every picture fetched from outside is kept, for good.

        Inside `ART_ROOT` because every catalogue path is relative to it, and in
        its own directory because these files were fetched from a source rather
        than derived from anything the catalogue holds.
        """
        return self.art_root / PICTURES_DIRNAME

    @property
    def quality_profile(self) -> QualityProfile:
        """What the Library chooses without being asked, judged in pixels and naming no screen."""
        return QualityProfile(minimum_long_edge_px=self.quality_minimum_px)

    @classmethod
    def from_env(cls) -> Settings:
        """Resolve from the environment, failing on anything missing.

        `ART_ROOT` has no default on purpose. A plausible-looking one would
        write the catalogue somewhere unintended and look like it had worked.

        **`.env` supplies defaults and the process environment wins**, which is
        what `load_dotenv()` without `override` means. The inverse would make
        `ART_ROOT=/tmp/scratch uv run python -m arrt` boot against the real
        catalogue instead: the exported value would be ignored rather than refused. Note that dotenv resolves its file
        upward from *this module's* directory and never from the cwd, so
        `cd`-ing into a scratch tree isolates nothing either way — the
        environment is the only lever, and it works.
        """
        load_dotenv()
        art_root = Path(_require("ART_ROOT"))
        # Read before the household settings, which an allowance is held to.
        monthly_budget_usd = _priced("MONTHLY_BUDGET_USD", "0") if os.environ.get("MONTHLY_BUDGET_USD") else None
        return cls(
            art_root=art_root,
            catalogue_path=art_root / CATALOGUE_FILENAME,
            # Loopback by default; see `DEFAULT_HOST`.
            host=os.environ.get("CURATION_HOST") or DEFAULT_HOST,
            port=_port("CURATION_PORT", DEFAULT_PORT),
            allowed_hosts=_hostnames("CURATION_ALLOWED_HOSTS"),
            wall_name=os.environ.get("WALL_NAME") or DEFAULT_WALL_NAME,
            rotation_interval_seconds=_positive_int("ROTATION_INTERVAL_SECONDS", DEFAULT_ROTATION_INTERVAL_SECONDS),
            rotation_shuffle=_flag("ROTATION_SHUFFLE", default=DEFAULT_ROTATION_SHUFFLE),
            environment_settings=_environment_settings(Limits(monthly_budget_usd=monthly_budget_usd)),
            backup_dir=Path(os.environ["BACKUP_DIR"]) if os.environ.get("BACKUP_DIR") else None,
            backup_interval_seconds=_positive_int("BACKUP_INTERVAL_SECONDS", DEFAULT_BACKUP_INTERVAL_SECONDS),
            backup_keep=_positive_int("BACKUP_KEEP", DEFAULT_BACKUP_KEEP),
            quality_minimum_px=_positive_int("QUALITY_MINIMUM_PX", DEFAULT_QUALITY_MINIMUM_PX),
            acquisition_user_agent=os.environ.get("ACQUISITION_USER_AGENT") or DEFAULT_ACQUISITION_USER_AGENT,
            # Resolved off `PATH` by name, and configurable because it is the one
            # dependency the server does not install: a deployment that built it
            # from source or keeps it outside `PATH` sets the path here rather
            # than editing a module.
            tile_binary=os.environ.get("DEZOOMIFY_PATH") or DEFAULT_TILE_BINARY,
            tile_max_pixels=_positive_int("TILE_MAX_PIXELS", DEFAULT_TILE_MAX_PIXELS),
            tile_timeout_seconds=_positive_int("TILE_TIMEOUT_SECONDS", DEFAULT_TILE_TIMEOUT_SECONDS),
            max_image_bytes=_positive_int("MAX_IMAGE_BYTES", DEFAULT_MAX_IMAGE_BYTES),
            # Positive rather than counted: a floor of zero is not a cautious
            # deployment's choice, it is the guard switched off — and the thing it
            # guards is the one file in this product that cannot be re-derived.
            min_free_bytes=_positive_int("MIN_FREE_BYTES", DEFAULT_MIN_FREE_BYTES),
            preview_max_bytes=_positive_int("PREVIEW_MAX_BYTES", DEFAULT_PREVIEW_MAX_BYTES),
            # Zero is allowed rather than refused: an allowance of zero forbids
            # searching, a coherent setting for a cautious deployment, and
            # refusing it would be this module inventing a policy nobody wrote.
            phase1_search_allowance=_counted("DISCOVERY_PHASE1_SEARCH_ALLOWANCE", DEFAULT_PHASE1_SEARCH_ALLOWANCE),
            phase2_searches_per_work=_counted("DISCOVERY_PHASE2_SEARCHES_PER_WORK", DEFAULT_PHASE2_SEARCHES_PER_WORK),
            # Zero is a coherent setting here too: a deployment that wants only
            # what the model named turns the supplement off without unwiring it.
            offered_works_per_run=_counted("DISCOVERY_OFFERED_WORKS_PER_RUN", DEFAULT_OFFERED_WORKS_PER_RUN),
            search_cost_usd=_priced("DISCOVERY_SEARCH_COST_USD", DEFAULT_SEARCH_COST_USD),
            input_cost_usd_per_mtok=_priced("DISCOVERY_INPUT_COST_USD_PER_MTOK", DEFAULT_INPUT_COST_USD_PER_MTOK),
            output_cost_usd_per_mtok=_priced("DISCOVERY_OUTPUT_COST_USD_PER_MTOK", DEFAULT_OUTPUT_COST_USD_PER_MTOK),
            phase1_input_tokens=_counted("DISCOVERY_PHASE1_INPUT_TOKENS", DEFAULT_PHASE1_INPUT_TOKENS),
            phase1_output_tokens=_counted("DISCOVERY_PHASE1_OUTPUT_TOKENS", DEFAULT_PHASE1_OUTPUT_TOKENS),
            discovery_model=os.environ.get("DISCOVERY_MODEL") or DEFAULT_DISCOVERY_MODEL,
            # Positive rather than merely counted: zero is not a coherent output
            # reservation, and a request reserving nothing is refused by the
            # provider rather than run cheaply.
            discovery_max_output_tokens=_positive_int("DISCOVERY_MAX_OUTPUT_TOKENS", DEFAULT_DISCOVERY_MAX_OUTPUT_TOKENS),
            discovery_search_results=_counted("DISCOVERY_SEARCH_RESULTS", DEFAULT_DISCOVERY_SEARCH_RESULTS),
            discovery_search_engine=os.environ.get("DISCOVERY_SEARCH_ENGINE") or DEFAULT_DISCOVERY_SEARCH_ENGINE,
            mat_model=os.environ.get("MAT_MODEL") or DEFAULT_MAT_MODEL,
            # Positive for the same reason the discovery reservation is: a
            # request reserving nothing is refused by the provider, not run free.
            mat_max_output_tokens=_positive_int("MAT_MAX_OUTPUT_TOKENS", DEFAULT_MAT_MAX_OUTPUT_TOKENS),
            mat_image_max_edge=_positive_int("MAT_IMAGE_MAX_EDGE", DEFAULT_MAT_IMAGE_MAX_EDGE),
            mat_candidates_estimate_usd=_priced("MAT_CANDIDATES_ESTIMATE_USD", DEFAULT_MAT_CANDIDATES_ESTIMATE_USD),
            openrouter_api_key=os.environ.get("OPENROUTER_API_KEY") or None,
            monthly_budget_usd=monthly_budget_usd,
            source_order=_names("SOURCE_ORDER", DEFAULT_SOURCE_ORDER),
            wikidata_user_agent=os.environ.get("WIKIDATA_USER_AGENT") or None,
            ask_model=os.environ.get("ASK_MODEL") or DEFAULT_ASK_MODEL,
            # Positive: a limit of zero would refuse every reply after charging for nothing.
            ask_step_limit=_positive_int("ASK_STEP_LIMIT", DEFAULT_ASK_STEP_LIMIT),
            searxng_url=os.environ.get("SEARXNG_URL") or None,
            heresay=_heresay(),
        )

    def redacted(self) -> dict[str, object]:
        """Every resolved value, with secrets reported as present rather than shown.

        The repository is public and the journal gets read over someone's
        shoulder during a failure — which is exactly when logging is turned up.
        Presence is still reported, because "is the key even set" is the first
        question a misconfiguration raises and answering it costs nothing.
        """
        return {
            name: ("<set>" if getattr(self, name) else "<unset>") if name in _SECRET_FIELDS else getattr(self, name)
            for name in self.__dataclass_fields__
        }


def _names(name: str, default: tuple[str, ...]) -> tuple[str, ...]:
    """A comma-separated list of names, blanks dropped; the default when unset or empty."""
    raw = os.environ.get(name, "")
    names = tuple(part.strip() for part in raw.split(",") if part.strip())
    return names or default


def _hostnames(name: str) -> frozenset[str]:
    """Comma-separated host names, lowercased; a URL, a port or a path among them is refused.

    Refused rather than reduced to its name, because `http://arrt.lan` or
    `arrt.lan:8770` is a sign the operator meant something this setting does not
    do, and quietly keeping half of it would hide that.
    """
    names = frozenset(part.rstrip(".").lower() for part in _names(name, ()))
    for host in names:
        if not _HOSTNAME.fullmatch(host):
            raise ConfigError(
                f"{name} lists names only, as in arrt.lan,arrt.example.com; got {host!r}, which is not one. Check .env."
            )
    return names


def _require(name: str) -> str:
    value = os.environ.get(name)
    if not value:
        raise ConfigError(f"{name} is not set. Copy .env.example to .env and set {name}.")
    return value


def _port(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if not raw:
        return default
    try:
        port = int(raw)
    except ValueError as exc:
        raise ConfigError(f"{name} must be a whole number, got {raw!r}. Check .env.") from exc
    if not 1 <= port <= _HIGHEST_PORT:
        raise ConfigError(f"{name} must be between 1 and {_HIGHEST_PORT}, got {port}. Check .env.")
    return port


def _positive_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ConfigError(f"{name} must be a whole number, got {raw!r}. Check .env.") from exc
    if value <= 0:
        raise ConfigError(f"{name} must be greater than zero, got {value}. Check .env.")
    return value


def _positive_float(name: str, default: float) -> float:
    raw = os.environ.get(name)
    if not raw:
        return default
    try:
        value = float(raw)
    except ValueError as exc:
        raise ConfigError(f"{name} must be a number, got {raw!r}. Check .env.") from exc
    if value <= 0:
        raise ConfigError(f"{name} must be greater than zero, got {value}. Check .env.")
    return value


def _counted(name: str, default: int) -> int:
    """Read a whole number that may be zero.

    Distinct from `_positive_int`, which refuses zero because a rotation interval
    or a panel dimension of zero is a broken deployment. Zero is a real answer
    for a count of things a run is *allowed* to do: no searches, or a gate on
    every run.
    """
    raw = os.environ.get(name)
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ConfigError(f"{name} must be a whole number, got {raw!r}. Check .env.") from exc
    if value < 0:
        raise ConfigError(f"{name} counts things and cannot be negative, got {value}. Check .env.")
    return value


def _priced(name: str, default: str) -> Decimal:
    """Read a price as `Decimal`, never through `float`.

    The default is a string for the same reason: `Decimal(0.005)` carries the
    binary approximation of a tenth of a cent into every figure derived from it,
    and the figures here are what a curator authorises spending against.
    """
    raw = os.environ.get(name) or default
    try:
        value = Decimal(raw)
    except InvalidOperation as exc:
        raise ConfigError(f"{name} must be a decimal number of US dollars, got {raw!r}. Check .env.") from exc
    if not value.is_finite():
        raise ConfigError(f"{name} must be a decimal number of US dollars, got {raw!r}. Check .env.")
    if value < 0:
        raise ConfigError(f"{name} is a price and cannot be negative, got {value}. Check .env.")
    return value


def _environment_settings(limits: Limits) -> dict[str, str]:
    """The household settings the environment gives, refusing a value one cannot take, by name."""
    try:
        return from_environment(os.environ, limits)
    except SettingRefused as exc:
        raise ConfigError(f"{exc} Check .env.") from exc


def _flag(name: str, *, default: bool) -> bool:
    """Read a boolean, refusing anything that is not unmistakably one.

    Python's `bool("false")` is True, so a lenient reader turns a deliberate
    "off" into "on" and reports nothing. Every accepted spelling is listed.
    """
    raw = os.environ.get(name)
    if not raw:
        return default
    text = raw.strip().lower()
    if text in {"1", "true", "yes", "on"}:
        return True
    if text in {"0", "false", "no", "off"}:
        return False
    raise ConfigError(f"{name} must be true or false, got {raw!r}. Check .env.")
