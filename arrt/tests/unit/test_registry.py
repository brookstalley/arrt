"""Generation from the registry, and the errors it produces.

These are the tests that make "the schema, the validation, help, and the error
messages all come from one record" a fact rather than an intention.
"""

import pytest

from arrt.mcp import registry
from arrt.mcp.bindings import BINDINGS
from arrt.mcp.registry import HELP_ACTION, Action, ArgumentError, Param, RegistryError, ToolRecord
from arrt.mcp.tools import ART_CATALOGUE, ART_DISCOVERY, TOOLS


def _tool(**overrides) -> ToolRecord:
    defaults = {
        "name": "art_test",
        "title": "Test",
        "summary": "A tool that exists only in this test.",
        "read_only": True,
        "destructive": False,
        "open_world": False,
    }
    return ToolRecord(**{**defaults, **overrides})


#: A tool whose actions have not been built, which the shipped surface no longer
#: contains — `art_review` was the last one and its read actions landed with the
#: review surface. The mechanism outlives its subjects: tool names are claimed
#: all at once and stay frozen, so the next tool added is unbuilt on the day it
#: is named, and these tests are what say it behaves then. Declared here rather
#: than pointed at whichever real tool happens to be incomplete, so building one
#: never again silently retires the coverage for the other.
_UNBUILT = _tool(
    name="art_unbuilt",
    unavailable_note="Not available yet: this tool answers action='help' and returns an error naming that for anything else.",
)


# -- generation ---------------------------------------------------------------


def test_every_tool_answers_help_without_declaring_it():
    # Generated rather than declared, so help cannot drift from the schema it
    # documents.
    assert "help" in _tool().action_names


def test_the_schema_flattens_every_actions_parameters_onto_one_object():
    schema = registry.input_schema(ART_CATALOGUE)

    assert schema["required"] == ["action"]
    properties = schema["properties"]
    # `status` comes from `list`, `artwork_id` from `get`; both sit on the one
    # schema, and only `action` is required of the caller by the wire.
    assert {"action", "status", "limit", "offset", "artwork_id"} <= set(properties)


def test_the_schema_carries_each_parameters_valid_set():
    properties = registry.input_schema(ART_CATALOGUE)["properties"]

    assert properties["status"]["enum"] == ["accepted", "archived"]
    assert properties["limit"]["minimum"] == 1
    assert properties["action"]["enum"] == list(ART_CATALOGUE.action_names)


def _declared(tool: ToolRecord) -> dict[str, list[tuple[str, Param]]]:
    """Each parameter name a tool's actions declare, with each declaring action, read off the records."""
    declared: dict[str, list[tuple[str, Param]]] = {}
    for action_name in tool.action_names:
        for param in tool.action(action_name).params:
            declared.setdefault(param.name, []).append((action_name, param))
    return declared


#: Every parameter name every registered tool declares, walked from the registry
#: itself so a tool, action or parameter added later is covered the day it lands.
_DECLARED_NAMES = [(tool, name) for tool in TOOLS for name in _declared(tool)]


@pytest.mark.parametrize(("tool", "name"), _DECLARED_NAMES, ids=lambda value: getattr(value, "name", value))
def test_every_actions_wording_of_a_parameter_reaches_the_wire(tool, name):
    """The wire schema names each parameter once, for every action that takes it.

    So what it publishes has to carry each action's meaning: `history`'s
    `artwork_id` narrows a history and `get`'s names the work to fetch, and a
    model reading only one of them calls the other wrongly.
    """
    published = registry.input_schema(tool)["properties"][name]

    for action_name, param in _declared(tool)[name]:
        assert (
            param.description in published["description"]
        ), f"{tool.name}(action={action_name!r})'s {name!r} is not on the wire: {param.description!r}"
        published_constraints = {key: value for key, value in published.items() if key != "description"}
        assert published_constraints == {key: value for key, value in param.json_schema().items() if key != "description"}


def _worded(*wordings: tuple[str, str]) -> ToolRecord:
    """A tool whose actions each declare `n`, as (action, description) pairs say."""
    return _tool(
        actions=tuple(
            Action(
                name=action,
                description="",
                example="",
                params=(Param(name="n", type="integer", description=text, minimum=0),),
            )
            for action, text in wordings
        )
    )


def test_a_parameter_every_action_words_alike_keeps_its_one_sentence():
    tool = _worded(("a", "How many."), ("b", "How many."))

    assert registry.input_schema(tool)["properties"]["n"]["description"] == "How many."


def test_a_parameter_worded_two_ways_is_described_once_per_wording_naming_its_actions():
    tool = _worded(("a", "How many works."), ("b", "How many works."), ("c", "How many events."), ("d", "How many works."))

    assert registry.input_schema(tool)["properties"]["n"]["description"] == (
        "For action='a', 'b' or 'd': How many works. For action='c': How many events."
    )


def test_a_composed_parameter_keeps_its_constraints():
    published = registry.input_schema(_worded(("a", "One."), ("b", "Two.")))["properties"]["n"]

    assert {key: value for key, value in published.items() if key != "description"} == {"type": "integer", "minimum": 0}


def test_catalogue_artwork_id_is_two_clauses_for_its_ten_actions():
    published = registry.input_schema(ART_CATALOGUE)["properties"]["artwork_id"]["description"]

    assert published.count("For action=") == 2
    assert published.startswith("For action='get', ")


def test_history_pages_events_and_says_so():
    """`history` shares the listing's bounds, and pages events rather than works."""
    history = {param.name: param for param in ART_CATALOGUE.action("history").params}
    published = registry.input_schema(ART_CATALOGUE)["properties"]

    for name in ("limit", "offset"):
        assert "events" in history[name].description
        assert "works" not in history[name].description
        assert "For action='history': " + history[name].description in published[name]["description"]


def test_a_composed_parameter_description_never_reaches_the_budgeted_tool_description():
    """The 2 KB budget is on the tool description; parameter descriptions are in the input schema.

    So a description composed from many actions cannot cut the action menu
    short, however long it grows, and the schema carries it whole.
    """
    long_wording = "x" * (registry.DESCRIPTION_BUDGET_BYTES + 1)
    short, long = _worded(("a", "One."), ("b", "Two.")), _worded(("a", long_wording), ("b", "Two."))

    assert registry.description(long) == registry.description(short)
    assert long_wording in registry.input_schema(long)["properties"]["n"]["description"]


def test_the_description_lists_every_action():
    description = registry.description(ART_CATALOGUE)

    for action in ART_CATALOGUE.action_names:
        assert action in description


def test_an_unbuilt_tool_says_so_in_its_description():
    assert "Not available yet" in registry.description(_UNBUILT)


def test_help_reports_required_and_optional_parameters_separately():
    payload = registry.help_payload(ART_CATALOGUE)
    get = next(action for action in payload["actions"] if action["action"] == "get")

    assert [param["name"] for param in get["required_parameters"]] == ["artwork_id"]
    assert get["optional_parameters"] == []
    assert get["example"].startswith("art_catalogue(action='get'")


def test_help_reports_a_parameters_valid_values():
    payload = registry.help_payload(ART_CATALOGUE)
    listing = next(action for action in payload["actions"] if action["action"] == "list")
    status = next(param for param in listing["optional_parameters"] if param["name"] == "status")

    assert status["valid_values"] == ["accepted", "archived"]


# -- registry defects are caught at import, not at runtime --------------------


def test_a_tool_declaring_one_parameter_two_ways_is_refused():
    contradictory = (
        Action(name="a", description="", example="", params=(Param(name="n", type="integer", description=""),)),
        Action(name="b", description="", example="", params=(Param(name="n", type="string", description=""),)),
    )

    with pytest.raises(RegistryError, match="inconsistently"):
        _tool(actions=contradictory)


def test_a_tool_declaring_one_parameters_bounds_two_ways_is_refused():
    # The flattened wire schema publishes the first declaration it sees, so
    # divergent bounds would ship one action's ceiling as if it governed both
    # while per-action validation quietly enforced the other.
    contradictory = (
        Action(name="a", description="", example="", params=(Param(name="n", type="integer", description="", maximum=100),)),
        Action(name="b", description="", example="", params=(Param(name="n", type="integer", description="", maximum=500),)),
    )

    with pytest.raises(RegistryError, match="inconsistently"):
        _tool(actions=contradictory)


@pytest.mark.parametrize(
    "other",
    [
        Param(name="n", type="string", description=""),
        Param(name="n", type="integer", description="", minimum=1),
        Param(name="n", type="integer", description="", maximum=9),
        Param(name="n", type="integer", description="", choices=("1",)),
    ],
    ids=["type", "minimum", "maximum", "choices"],
)
def test_a_parameter_whose_constraints_differ_between_actions_is_refused_naming_both(other):
    contradictory = (
        Action(name="a", description="", example="", params=(Param(name="n", type="integer", description=""),)),
        Action(name="b", description="", example="", params=(other,)),
    )

    with pytest.raises(RegistryError, match=r"declares 'n' inconsistently: 'a' as .* and 'b' as "):
        _tool(actions=contradictory)


def test_an_array_parameter_whose_element_type_differs_between_actions_is_refused():
    contradictory = (
        Action(name="a", description="", example="", params=(Param(name="n", type="array", items="string", description=""),)),
        Action(name="b", description="", example="", params=(Param(name="n", type="array", items="integer", description=""),)),
    )

    with pytest.raises(RegistryError, match="inconsistently"):
        _tool(actions=contradictory)


def test_a_parameter_whose_actions_differ_only_in_wording_or_arity_is_accepted():
    """The wording is composed and whether it is required is checked per action, so neither is a contradiction."""
    tool = _tool(
        actions=(
            Action(name="a", description="", example="", params=(Param(name="n", type="integer", description="One."),)),
            Action(
                name="b", description="", example="", params=(Param(name="n", type="integer", description="Two.", required=True),)
            ),
        )
    )

    assert [action_name for action_name, _ in tool.declarations()["n"]] == ["a", "b"]


def test_a_tool_that_declares_actions_while_marked_unavailable_is_refused():
    # The half-finished state of flipping a tool from unbuilt to built: every
    # declared action would answer "not available yet" and no test would fail.
    with pytest.raises(RegistryError, match="still marked unavailable"):
        _tool(
            actions=(Action(name="a", description="", example=""),),
            unavailable_note="Not available yet.",
        )


def test_every_declared_action_is_bound_and_every_binding_is_declared():
    # Availability is otherwise reconstructed from three unreconciled signals.
    # An unbound action reaches a branch the code itself calls a defect; a
    # binding with no action is dead code that reads as a working feature.
    declared = {(tool.name, name) for tool in TOOLS for name in tool.action_names if name != HELP_ACTION}

    assert declared == set(BINDINGS)


def test_a_tool_declaring_the_same_action_twice_is_refused():
    duplicated = (
        Action(name="a", description="", example=""),
        Action(name="a", description="", example=""),
    )

    with pytest.raises(RegistryError, match="twice"):
        _tool(actions=duplicated)


def test_a_parameter_of_an_unsupported_type_is_refused():
    with pytest.raises(RegistryError, match="unsupported type"):
        Param(name="n", type="float", description="")


# -- validation ---------------------------------------------------------------


def test_a_missing_action_is_reported_with_the_valid_set():
    with pytest.raises(ArgumentError) as caught:
        registry.resolve_action(ART_CATALOGUE, {})

    assert caught.value.enumeration["valid_actions"] == list(ART_CATALOGUE.action_names)


def test_an_unknown_action_quotes_it_back_without_guessing_a_correction():
    with pytest.raises(ArgumentError) as caught:
        registry.resolve_action(ART_CATALOGUE, {"action": "lst"})

    assert caught.value.message == "Unknown action: 'lst'"
    # No nearest-match suggestion anywhere: the whole valid set is more useful
    # to a model than one guess, and cannot mislead.
    assert "did you mean" not in caught.value.message.lower()


def test_an_unbuilt_tool_refuses_every_action_but_help():
    # Checked before the action lookup, so a caller naming a real action of a
    # tool that is not serving it yet is told the tool is unbuilt — not that
    # their action does not exist, which is a different problem with a different
    # fix.
    with pytest.raises(ArgumentError, match="not available yet"):
        registry.resolve_action(_UNBUILT, {"action": "set_verdict"})

    assert registry.resolve_action(_UNBUILT, {"action": "help"}).name == "help"


def test_an_unbuilt_tools_help_reports_it_as_unavailable_and_offers_only_help():
    # Moved here from the integration suite when `art_review` was built: the
    # surface has no unbuilt tool left for a real server to serve, and the branch
    # is in the generator either way. Dispatch reaching this generator is still
    # covered by every other error test that goes over HTTP.
    payload = registry.help_payload(_UNBUILT)

    assert payload["available"] is False
    assert payload["note"] is not None
    assert [action["action"] for action in payload["actions"]] == ["help"]


def test_a_missing_required_parameter_is_named():
    action = ART_CATALOGUE.action("get")

    with pytest.raises(ArgumentError) as caught:
        registry.validate(ART_CATALOGUE, action, {"action": "get"})

    assert "requires 'artwork_id'" in caught.value.message
    assert caught.value.enumeration["required_parameters"] == ["artwork_id"]


def test_a_parameter_the_action_does_not_take_is_named():
    action = ART_CATALOGUE.action("list")

    with pytest.raises(ArgumentError) as caught:
        registry.validate(ART_CATALOGUE, action, {"action": "list", "artwork_id": "x"})

    assert "does not take 'artwork_id'" in caught.value.message


def test_a_value_outside_a_parameters_valid_set_is_reported_with_that_set():
    action = ART_CATALOGUE.action("list")

    with pytest.raises(ArgumentError) as caught:
        registry.validate(ART_CATALOGUE, action, {"action": "list", "status": "archive"})

    assert caught.value.enumeration["valid_values"] == {"status": ["accepted", "archived"]}


def test_a_value_of_the_wrong_type_is_refused_rather_than_coerced():
    action = ART_CATALOGUE.action("list")

    with pytest.raises(ArgumentError, match="must be an integer"):
        registry.validate(ART_CATALOGUE, action, {"action": "list", "limit": "10"})


def test_a_boolean_is_not_accepted_as_an_integer():
    # bool subclasses int in Python, so an unguarded isinstance check would let
    # `limit=True` through and then behave as `limit=1`.
    action = ART_CATALOGUE.action("list")

    with pytest.raises(ArgumentError, match="must be an integer"):
        registry.validate(ART_CATALOGUE, action, {"action": "list", "limit": True})


def test_an_arrays_elements_are_checked_and_the_offending_one_is_named():
    """A list of forty ids with one integer in it has to say *which* one.

    Checking only that the value is a list would let the wrong element through
    to whatever consumes it, which then fails with a message phrased about what
    it was doing rather than about what the caller sent.
    """
    action = ART_DISCOVERY.action("resolve_images")

    with pytest.raises(ArgumentError) as caught:
        registry.validate(ART_DISCOVERY, action, {"action": "resolve_images", "work_ids": ["a-real-id", 7]})

    assert "must be an array of string" in caught.value.message
    assert "item 1 is 7" in caught.value.message
    assert caught.value.enumeration["parameter_types"] == {"work_ids": "array of string"}


def test_a_boolean_is_not_accepted_as_an_arrays_integer_element():
    """The same trap as the top-level check, one level down: bool subclasses int."""
    counts = Param(name="counts", type="array", items="integer", description="Some counts.", required=True)
    tool = _tool(actions=(Action(name="tally", description="Tally.", example="art_test(action='tally')", params=(counts,)),))

    with pytest.raises(ArgumentError, match="item 0 is true"):
        registry.validate(tool, tool.action("tally"), {"action": "tally", "counts": [True]})


def test_an_array_parameter_publishes_the_type_of_its_elements():
    """A bare `{"type": "array"}` tells a model nothing about what to put in the list."""
    schema = registry.input_schema(ART_DISCOVERY)["properties"]["work_ids"]

    assert schema["type"] == "array"
    assert schema["items"] == {"type": "string"}
    help_entry = next(
        param
        for action in registry.help_payload(ART_DISCOVERY)["actions"]
        if action["action"] == "resolve_images"
        for param in action["required_parameters"]
    )
    assert help_entry["items"] == "string"


def test_an_array_that_declares_no_element_type_is_refused_at_import():
    with pytest.raises(RegistryError, match="must declare items"):
        Param(name="ids", type="array", description="Some ids.")


def test_a_scalar_that_declares_an_element_type_is_refused_at_import():
    """Meaningless rather than harmless: it would publish an `items` nothing reads."""
    with pytest.raises(RegistryError, match="cannot declare items"):
        Param(name="name", type="string", description="A name.", items="string")


def test_a_value_outside_a_parameters_range_reports_the_bounds():
    action = ART_CATALOGUE.action("list")

    with pytest.raises(ArgumentError) as caught:
        registry.validate(ART_CATALOGUE, action, {"action": "list", "limit": 500})

    assert caught.value.enumeration["parameter_range"] == {"limit": {"minimum": 1, "maximum": 100}}
    assert "between 1 and 100" in caught.value.message


def test_a_one_sided_range_is_described_by_the_bound_it_has():
    # `offset` declares a minimum and no maximum. Rendering the absent bound
    # reads as a ceiling of null rather than as no ceiling at all — the same
    # reason `help` filters its bounds.
    action = ART_CATALOGUE.action("list")

    with pytest.raises(ArgumentError) as caught:
        registry.validate(ART_CATALOGUE, action, {"action": "list", "offset": -1})

    assert caught.value.enumeration["parameter_range"] == {"offset": {"minimum": 0}}
    assert "at least 0" in caught.value.message
    assert "None" not in caught.value.message


def test_validated_arguments_come_back_unchanged():
    action = ART_CATALOGUE.action("list")

    validated = registry.validate(ART_CATALOGUE, action, {"action": "list", "status": "accepted", "limit": 5})

    assert validated == {"status": "accepted", "limit": 5}


def test_an_explicit_null_is_treated_as_absent():
    # Clients routinely send every parameter with nulls for the ones they do
    # not mean; treating those as supplied would refuse valid calls.
    action = ART_CATALOGUE.action("list")

    assert registry.validate(ART_CATALOGUE, action, {"action": "list", "status": None}) == {}


def test_an_explicit_null_does_not_satisfy_a_required_parameter():
    action = ART_CATALOGUE.action("get")

    with pytest.raises(ArgumentError, match="requires 'artwork_id'"):
        registry.validate(ART_CATALOGUE, action, {"action": "get", "artwork_id": None})


def test_an_oversized_value_is_truncated_before_being_quoted_back():
    action = ART_CATALOGUE.action("list")

    with pytest.raises(ArgumentError) as caught:
        registry.validate(ART_CATALOGUE, action, {"action": "list", "limit": "x" * 5000})

    assert len(caught.value.message) < 200
