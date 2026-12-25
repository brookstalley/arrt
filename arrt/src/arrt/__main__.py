"""Run the server: `uv run python -m arrt`."""

import argparse
import logging
import os
import shutil
import sys
import time
from collections.abc import Callable, Sequence

import uvicorn
from heresay_client import HeresayClient
from langchain_core.language_models import BaseChatModel
from langchain_core.tools import BaseTool

from arrt import art_root, logs
from arrt.app import create_app
from arrt.config import Settings, retired_settings_in
from arrt.library.acquisition.mat import MatEngine
from arrt.library.acquisition.preparation import PreparationSettings
from arrt.library.acquisition.service import AcquisitionSettings
from arrt.library.acquisition.transport import http_stream
from arrt.library.discovery.engine import DiscoveryEngine, unavailable_engine
from arrt.library.discovery.images import offers_images
from arrt.library.discovery.openrouter import KeyStatus, OpenRouterClient
from arrt.library.discovery.phase_one import build_engine
from arrt.library.heresay import command as heresay_command
from arrt.library.heresay.backfill import Backfill, source_pages
from arrt.library.heresay.backfill import describe as describe_backfill
from arrt.library.heresay.sender import CLIENT_RETRIES, Sender
from arrt.library.heresay.sender import OFF as HERESAY_OFF
from arrt.library.heresay.wiring import registry_transport, tap_over
from arrt.library.registry import Registry
from arrt.library.registry.pictures import CommonsPictures
from arrt.library.registry.remembering import RememberingRegistry
from arrt.library.registry.wikidata import INTERACTIVE_TIMEOUT_SECONDS, WikidataRegistry
from arrt.library.registry.wikipedia import WikipediaClient
from arrt.library.services.imaging import bound_decodes, decodes_at_most
from arrt.library.services.thumbnails import ThumbnailSettings
from arrt.library.sources import SourceContext
from arrt.library.sources.loading import SourceRoster, environment_of, load_sources
from arrt.persistence.backup import CatalogueBackup, receipt_path
from arrt.persistence.file import open_configured_catalogue
from arrt.persistence.heresay_outbox import Outbox
from arrt.persistence.kept import KeptAnswers
from arrt.persistence.sqlite import SqliteCatalogue
from arrt.persistence.sqlite_discovery import SqliteDiscovery
from arrt.programming.display import DisplaySettings
from arrt.services.container import Services

#: What a deployment with no key is told when it tries to discover. Written for
#: the curator or agent who reads it back off a refusal, and it names the one
#: thing that fixes it rather than describing the internals that noticed.
NO_KEY: str = (
    "Discovery cannot start: this deployment has no OPENROUTER_API_KEY set, and phase 1 needs a model "
    "to turn an intent into a list of works. Set it in .env — the spend ceiling is that key's own credit "
    "limit. Every other art_discovery action works on runs that already exist."
)


def _engine(settings: Settings) -> DiscoveryEngine:
    """The real engine when a key is configured, and an honest refusal when not.

    Deliberately not a stand-in. A convincing double reachable from a deployment
    is one somebody eventually wires up, and the result would be invented works
    written into a real catalogue with nothing to distinguish them from found
    ones — the curator's evidence that discovery worked would be the product
    fabricating it.
    """
    if not settings.openrouter_api_key:
        return unavailable_engine(NO_KEY)
    return build_engine(
        settings.openrouter_api_key,
        model=settings.discovery_model,
        max_output_tokens=settings.discovery_max_output_tokens,
        search_results=settings.discovery_search_results,
        search_engine=settings.discovery_search_engine,
    )


def _mat_engine(settings: Settings) -> MatEngine:
    """The mat engine, asking a vision model when there is a key to ask with.

    **Unlike `_engine` above, no key is not a refusal here.** Discovery with no
    key must refuse, because a stand-in would write invented works into a real
    catalogue. A mat has an honest mechanical producer — the work's own dominant
    colour, darkened — and `MatColor.method` records which one chose it, so the
    keyless deployment gets real mats that say what they are rather than works
    that cannot be rendered.
    """
    client = None
    if settings.openrouter_api_key:
        client = OpenRouterClient(
            settings.openrouter_api_key,
            model=settings.mat_model,
            max_output_tokens=settings.mat_max_output_tokens,
        )
    return MatEngine(client, image_max_edge=settings.mat_image_max_edge)


def _key_status(settings: Settings) -> Callable[[], KeyStatus] | None:
    """How the budget asks the provider what is left of the month, or None with no key.

    Its own client rather than an engine's: reading `/key` is free, takes no
    model, and must not wait behind a run's completion on one session.
    """
    if not settings.openrouter_api_key:
        return None
    client = OpenRouterClient(
        settings.openrouter_api_key,
        model=settings.discovery_model,
        max_output_tokens=settings.discovery_max_output_tokens,
    )
    return client.key_status


def _ask_model(settings: Settings) -> BaseChatModel | None:
    """The model Ask's agent runs on, or None when there is no key and Ask answers nothing."""
    if not settings.openrouter_api_key:
        return None
    from threetears.models import create_chat_model

    return create_chat_model(settings.ask_model, api_key=settings.openrouter_api_key, provider="openrouter")


def _ask_tools(settings: Settings) -> list[BaseTool]:
    """Web search through 3tears when a SearXNG instance is configured, and nothing otherwise."""
    if not settings.searxng_url:
        return []
    from threetears.agent.tools.builtin.web_search import create_web_search_tool

    return [create_web_search_tool({"base_url": settings.searxng_url}, "Search the web. Returns titles, addresses and snippets.")]


def _sources(settings: Settings, registry: Registry | None, outbox: Outbox) -> SourceRoster:
    """Every installed source plugin, loaded against this deployment, in its order of preference.

    Nothing here names a plugin: the Art Institute and Commons register as entry
    points like any other (`arrt/pyproject.toml`), so this is the same path a
    plugin from outside this repository takes. Each plugin reads its own settings
    from the environment, because a plugin nobody here has written cannot have a
    field in `Settings`.

    **Called after `Settings.from_env`**, which is what loads `.env` into the
    process environment. A plugin's variable set in `.env` reaches it only
    because of that order.
    """
    return load_sources(
        SourceContext(
            environ=environment_of(os.environ),
            user_agent=settings.acquisition_user_agent,
            preview_max_bytes=settings.preview_max_bytes,
            registry=registry,
        ),
        order=settings.source_order,
        data_root=settings.source_data_path,
        # Each plugin with a label reads through a tap of its own over the one
        # queue, so what it reads is queued for Heresay; nothing is sent from here.
        tap=tap_over(outbox),
    )


def _no_finder(sources: SourceRoster) -> str:
    """Why no finder loaded, from each plugin's own answer, for the startup line.

    A loaded plugin that finds no image (one that only reads, only offers a
    collection, or only finds pages) is named as such, so the line never says
    nothing is installed while something is.
    """
    reasons = [f"{reading.name}: {reading.reason or 'loaded, and finds no image'}" for reading in sources.observe()]
    return f"none ({'; '.join(reasons)})" if reasons else "none (no source plugin is installed)"


def _registry(settings: Settings, outbox: Outbox) -> Registry | None:
    """Wikidata, or nothing while this deployment has not named itself to it.

    Remembering each work's pages (`RememberingRegistry`), because every finder
    asks them at once for every work, and this one registry is what the plugins
    and phase 2 are both handed.
    """
    if not settings.wikidata_user_agent:
        return None
    # The pages' timeout, not the matcher's: see INTERACTIVE_TIMEOUT_SECONDS.
    return RememberingRegistry(
        WikidataRegistry(
            user_agent=settings.wikidata_user_agent,
            timeout=INTERACTIVE_TIMEOUT_SECONDS,
            transport=registry_transport(outbox),
        )
    )


#: Where the image records the commit it was built from (`ARG ARRT_COMMIT` in `arrt/Dockerfile`).
BUILD_COMMIT_VARIABLE = "ARRT_COMMIT"

#: The one command beside the server: what is queued for Heresay (`arrt.library.heresay.command`).
HERESAY_COMMAND = "heresay"


def _heresay_sender(settings: Settings, outbox: Outbox) -> Sender | None:
    """The sender, when the owner has turned sending on; otherwise none, and nothing leaves the machine.

    The key is read from its file here, at start, so a key that cannot be read
    refuses the start by name; it is handed to the client and never logged.
    """
    heresay = settings.heresay
    if heresay is None or not heresay.send:
        return None
    key = heresay.read_key()
    return Sender(
        outbox,
        client=lambda: HeresayClient(heresay.url, key, environment=heresay.environment, retry=CLIENT_RETRIES),
    )


def _heresay_line(settings: Settings) -> str:
    """Whether anything is sent to Heresay, for the startup line: never its address or its key."""
    heresay = settings.heresay
    if heresay is None:
        return "heresay sending=off (HERESAY_URL, HERESAY_KEY_FILE and HERESAY_ENVIRONMENT are unset); the queue still fills"
    if not heresay.send:
        return f"heresay sending=off (HERESAY_SEND is not on) environment={heresay.environment}; the queue still fills"
    return f"heresay sending=on environment={heresay.environment}"


def _heresay(arguments: Sequence[str]) -> int:
    """`python -m arrt heresay`: the deployment's queue, read through the command's own binding."""
    if list(arguments[:1]) == ["backfill"]:
        return _backfill(arguments[1:])
    settings = Settings.from_env()
    outbox = Outbox.under(settings.art_root)
    try:
        return heresay_command.run(arguments, outbox=outbox, out=sys.stdout)
    finally:
        outbox.close()


def _backfill(arguments: Sequence[str]) -> int:
    """`python -m arrt heresay backfill`: every source page read once more, through the plugins loaded as the server loads them.

    Only the pace and the dry run are the operator's to set. What the readers
    queue goes where the server's reads go, and whether it is sent is
    `HERESAY_SEND`'s, which this never reads.
    """
    options = heresay_command.backfill_options(arguments)
    settings = Settings.from_env()
    logs.configure(level=logging.INFO)
    if not settings.catalogue_path.exists():
        sys.stdout.write(f"There is no catalogue at {settings.catalogue_path}, so there are no source pages to read.\n")
        return 1
    outbox = Outbox.under(settings.art_root)
    catalogue_file = open_configured_catalogue(settings)
    try:
        sources = _sources(settings, _registry(settings, outbox), outbox)
        report = Backfill(
            outbox,
            route=sources.route,
            sleep=time.sleep,
            monotonic=time.monotonic,
            pace_seconds=options.pace_seconds,
            limit=options.limit,
            dry_run=options.dry_run,
        ).run(source_pages(SqliteCatalogue(catalogue_file)))
        describe_backfill(report, dry_run=options.dry_run, out=sys.stdout)
        return 1 if report.stopped is not None else 0
    finally:
        catalogue_file.close()
        outbox.close()


def main(argv: Sequence[str] = ()) -> None:
    """Resolve configuration, open the catalogue, and serve.

    **Arguments are passed in rather than read off `sys.argv`.** The default is
    "no arguments", so calling `main()` from a test parses nothing instead of
    parsing pytest's own command line — which is what it did for one commit, and
    it turned seven startup tests into `SystemExit: 2`. The process entry point
    below supplies the real ones.
    """
    if list(argv[:1]) == [HERESAY_COMMAND]:
        raise SystemExit(_heresay(argv[1:]))
    parser = argparse.ArgumentParser(
        prog="python -m arrt",
        description="Run the Arrt server.",
        epilog=(
            f"python -m arrt {HERESAY_COMMAND} [replay] [--show N]: what is queued for Heresay, what a send would make, "
            "and, after Heresay's store was reset, every sent item marked to go again. "
            f"python -m arrt {HERESAY_COMMAND} backfill [--dry-run] [--limit N] [--pace SECONDS]: read each museum record "
            "the Library holds once more, so the queue holds it."
        ),
    )
    parser.add_argument(
        "--init",
        action="store_true",
        help=(
            "Create ART_ROOT as a new, empty art root if it is not one already. "
            "Needed once per deployment; without it a directory that is not an art root is refused, "
            "so a mistyped ART_ROOT reports an error instead of quietly becoming a second collection."
        ),
    )
    arguments = parser.parse_args(argv)

    logs.configure(level=logging.INFO)
    settings = Settings.from_env()
    log = logging.getLogger(__name__)
    log.info("catalogue=%s bind=%s:%s", settings.catalogue_path, settings.host, settings.port)
    # The resolved root and where each wall's feed is written, on one line, so
    # a misconfiguration is a journal read rather than a mystery. No screen's
    # geometry: each Player knows its own and draws its own mat. The quality
    # minimum beside it, because a wrong one is otherwise only visible as scans
    # labelled oddly in the grid.
    log.info(
        "art_root=%s feeds=%s rotation=%ds shuffle=%s quality_minimum=%dpx",
        settings.art_root,
        settings.manifest_pattern,
        settings.rotation_interval_seconds,
        settings.rotation_shuffle,
        settings.quality_minimum_px,
    )
    # A setting this server no longer reads is named, once each, rather than
    # left to look like one still in force.
    for retired in retired_settings_in(os.environ):
        log.warning(retired, extra={"event": "config.retired_setting"})
    # What discovery may spend and what it is priced at, on one line, because a
    # bounded estimate a curator authorises against is only as good as the
    # numbers behind it — and those are the ones most likely to be stale.
    discovery = settings.discovery_settings
    # The engine and its per-request price on the same line as the estimate they
    # produce. They are one decision: each back-end bills its own fee (parallel
    # billed $0.005 when measured on 2026-12-22, and the others were last
    # measured in August), so a deployment that pins the price without the engine
    # can put a wrong figure into the only one a curator authorises against.
    # Nothing refuses to boot over it: two optional settings disagreeing is not
    # worth failing a household product to start. But it is not silent either,
    # because the test that reads as the guard here deliberately cannot see a
    # deployment's own `.env` — see `test_the_search_price_matches_the_engine_that_is_pinned`.
    log.info(
        "discovery phase1_searches=%d phase2_searches_per_work=%d offered_works_per_run=%s "
        "search_engine=%s search_price=$%s phase1_estimate=$%s",
        discovery.phase1_search_allowance,
        discovery.phase2_searches_per_work,
        # Named rather than left at 0, because this is the setting whose "off" is
        # otherwise invisible: a run that offers nothing because the supplement is
        # disabled looks exactly like one whose collection held nothing.
        "disabled" if discovery.offered_works_per_run <= 0 else discovery.offered_works_per_run,
        settings.discovery_search_engine,
        discovery.search_cost_usd,
        discovery.phase1_estimate_usd,
    )
    # Which model spends the money and whether there is a key to spend it with —
    # the key's *presence*, never its value. "Is the key even set" is the first
    # question a discovery misconfiguration raises, and answering it costs
    # nothing; the repository is public and journals are read over shoulders.
    log.info(
        "discovery model=%s max_output_tokens=%d search_results=%d openrouter_key=%s",
        settings.discovery_model,
        settings.discovery_max_output_tokens,
        settings.discovery_search_results,
        settings.redacted()["openrouter_api_key"],
    )

    # The one queue of what Heresay is told, shared by every tap; opened on first use.
    outbox = Outbox.under(settings.art_root)
    # Whether anything leaves the machine for Heresay, on one line: the queue
    # fills either way, and with sending off this is where the operator learns so.
    heresay_sender = _heresay_sender(settings, outbox)
    log.info(_heresay_line(settings))
    registry = _registry(settings, outbox)
    sources = _sources(settings, registry, outbox)
    # Which museum phase 2 asks, and whether it can be asked at all. Logged for
    # the same reason the key's presence is: "is it even configured" is the first
    # question a run stuck at `resolving_images` raises.
    log.info(
        "phase2 image_sources=%s pictures=%s fetching=%s",
        ",".join(source.provider for source in sources.finders if offers_images(source)) or _no_finder(sources),
        # Where every fetched picture is kept, printed whatever the sources: the
        # store answers review from what it keeps whether or not anything here
        # can fetch, and `fetching` says which.
        settings.pictures_path,
        "on" if sources.finds_images else "off",
    )

    # Whether tiled acquisition can run at all, and where the master images go.
    # Logged for the same reason the key's presence and the image provider are: the
    # binary is the one dependency the server does not install, it is resolved off
    # PATH at call time, and a deployment missing it fails every tiled fetch at
    # once — a state worth reading at startup rather than discovering per work.
    tile_binary = shutil.which(settings.tile_binary)
    # Before anything decodes an image: Pillow's guard is read by every decode in
    # the process, so it is set here, once, from the ceiling both fetch routes
    # hold originals to (`imaging.bound_decodes`), and logged beside it.
    bound_decodes(settings.tile_max_pixels)
    log.info(
        "acquisition originals=%s tile_cache=%s tile_binary=%s min_free=%.1fGiB max_side=%dpx decode_limit=%spx",
        settings.originals_path,
        settings.tile_cache_path,
        tile_binary or f"MISSING ({settings.tile_binary} is not on PATH; tiled acquisition will refuse)",
        settings.min_free_bytes / (1024**3),
        settings.tile_max_pixels,
        decodes_at_most(),
    )

    # Which model chooses mat colours, and where the composed canvases go. Worth
    # its own line for the reason the discovery model's is: a deployment with no
    # key still renders, using the mechanical fallback, and "every mat on this
    # machine says dominant_color_fallback" is a question best answered at
    # startup rather than by reading forty rows.
    log.info(
        "mat model=%s max_output_tokens=%d image_max_edge=%d",
        settings.mat_model if settings.openrouter_api_key else "none (no key; every mat comes from the dominant colour)",
        settings.mat_max_output_tokens,
        settings.mat_image_max_edge,
    )

    # Ask's agent: which model, how many steps a reply may take, and whether it
    # can search the web. Not the SearXNG address itself, which is the operator's.
    log.info(
        "ask model=%s step_limit=%d web_search=%s",
        settings.ask_model if settings.openrouter_api_key else "none (no key; Ask answers nothing)",
        settings.ask_step_limit,
        "on" if settings.searxng_url else "off (SEARXNG_URL is not set)",
    )

    log.info(
        "registry=%s",
        "wikidata" if settings.wikidata_user_agent else "none (WIKIDATA_USER_AGENT unset; works and artists are not matched)",
    )

    # Before anything is created, and before the catalogue is opened. The two
    # steps this replaces were individually reasonable and silent together: a
    # `mkdir(exist_ok=True)` followed by `CREATE TABLE IF NOT EXISTS` turned a
    # typo in ART_ROOT into a fresh empty collection that started cleanly.
    art_root.prepare(settings.art_root, settings.catalogue_path, initialise=arguments.init)
    # One connection behind both halves of the model: acceptance promotes a
    # candidate's image instances into a work's sources, and that has to commit
    # once or not at all.
    # A migration that would drop anything copies the file first, into the
    # backup directory when there is one, so the copy sits beside the
    # generations a restore is taken from (beside the catalogue otherwise).
    catalogue_file = open_configured_catalogue(settings)
    # After `prepare`, so a mistyped root refuses before anything is written to it.
    kept = KeptAnswers(settings.kept_answers_path)
    try:
        services = Services.bind(
            catalogue=SqliteCatalogue(catalogue_file),
            discovery=SqliteDiscovery(catalogue_file),
            display_settings=DisplaySettings(
                art_root=settings.art_root,
                rotation_interval_seconds=settings.rotation_interval_seconds,
                shuffle=settings.rotation_shuffle,
            ),
            settings_environment=settings.environment_settings,
            thumbnails=ThumbnailSettings(art_root=settings.art_root, directory=settings.thumbnails_path),
            quality_profile=settings.quality_profile,
            engine=_engine(settings),
            discovery_settings=settings.discovery_settings,
            key_status=_key_status(settings),
            monthly_budget_usd=settings.monthly_budget_usd,
            sources=sources,
            acquisition=AcquisitionSettings(
                art_root=settings.art_root,
                originals_path=settings.originals_path,
                tile_cache_path=settings.tile_cache_path,
                user_agent=settings.acquisition_user_agent,
                tile_binary=settings.tile_binary,
                tile_max_pixels=settings.tile_max_pixels,
                tile_timeout_seconds=settings.tile_timeout_seconds,
                max_image_bytes=settings.max_image_bytes,
                min_free_bytes=settings.min_free_bytes,
            ),
            # The one place a live transport is wired. Everything below the seam
            # takes it as an argument, so this line is what separates a process
            # that can fetch from a suite that cannot.
            open_stream=http_stream(settings.acquisition_user_agent),
            preparation=PreparationSettings(
                art_root=settings.art_root, mat_candidates_estimate_usd=settings.mat_candidates_estimate_usd
            ),
            mat_engine=_mat_engine(settings),
            registry=registry,
            # Under the same name as Wikidata's requests, and with it: an
            # article is only ever found from a work's item.
            encyclopedia=(WikipediaClient(user_agent=settings.wikidata_user_agent) if settings.wikidata_user_agent else None),
            # And so is a small copy of its picture, for the colour its page stands it in.
            small_pictures=CommonsPictures(user_agent=settings.wikidata_user_agent) if settings.wikidata_user_agent else None,
            kept=kept,
            heresay=outbox,
            heresay_sending=(lambda: HERESAY_OFF) if heresay_sender is None else heresay_sender.status,
            # The image's build argument, for About: a fact about the build,
            # not a setting, so it is read here rather than by `Settings`.
            build_commit=os.environ.get(BUILD_COMMIT_VARIABLE),
        )
        # The catalogue file outlives any single version of this code, so rules
        # added since it was written are brought to it here rather than assumed
        # of it. Before serving, because a surface must not answer from a
        # catalogue still in a state its own rules forbid.
        services.reconcile()
        # `log_config=None` so uvicorn installs nothing of its own. Its default
        # config attaches plain-text handlers to `uvicorn` and `uvicorn.access`
        # with `propagate: False`, which would put the startup banner, every
        # access line and every unhandled ASGI traceback into the journal as
        # multi-line text — beside the server's JSON. One non-JSON line aborts
        # `journalctl | jq 'select(.run_id == …)'`, which is the whole reason the
        # log shape exists, so the failure would be the documented way of
        # reconstructing a run quietly not working. With no config of its own,
        # uvicorn's loggers propagate to the root handler installed above.
        uvicorn.run(
            create_app(
                services,
                sweep_topics=True,
                fill_facts=True,
                gather_finds=True,
                acquire_queue=True,
                schedule=True,
                backup=(
                    None
                    if settings.backup_dir is None
                    else CatalogueBackup(
                        catalogue_path=settings.catalogue_path,
                        directory=settings.backup_dir,
                        receipt_path=receipt_path(settings.art_root),
                        keep=settings.backup_keep,
                    )
                ),
                backup_interval_seconds=settings.backup_interval_seconds,
                allowed_hosts=settings.allowed_hosts,
                ask_model=_ask_model(settings),
                ask_step_limit=settings.ask_step_limit,
                ask_tools=_ask_tools(settings),
                heresay_sender=heresay_sender,
            ),
            host=settings.host,
            port=settings.port,
            log_config=None,
        )
    finally:
        kept.close()
        catalogue_file.close()
        outbox.close()


if __name__ == "__main__":
    main(sys.argv[1:])
