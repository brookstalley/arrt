"""Tool records, and everything generated from them.

One record per action carries its description, its parameters, a worked
example, and its tips. The wire schema, the argument validation, the `help`
output, and the error messages are all derived from that record — so they are
consistent by construction rather than by whoever edits them remembering to
edit all four. Hand-editing any generated artifact is the violation this
module exists to prevent.

The records are declarative and hold no logic. An action record that decides
something is in the wrong file: the decision belongs to a service method, and
the binding between the two lives in `bindings.py`.
"""

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Final

#: Claude Code truncates a tool description at 2 KB. Past that the action menu
#: is cut mid-word and the model is choosing from a list it cannot fully see.
DESCRIPTION_BUDGET_BYTES: Final[int] = 2048

#: The action every tool answers, generated rather than declared so it cannot
#: drift from the schema it documents.
HELP_ACTION: Final[str] = "help"

_JSON_TYPES: Final[Mapping[str, type | tuple[type, ...]]] = {
    "string": str,
    "integer": int,
    "boolean": bool,
    "array": list,
}

#: What an array's elements may be. Narrower than `_JSON_TYPES` on purpose: an
#: array of arrays has no describable element type in this scheme, and nothing
#: on this surface wants one.
_ELEMENT_TYPES: Final[tuple[str, ...]] = ("string", "integer")

#: The longest a caller's value is quoted back before it is cut short with an ellipsis.
_RENDERED_MAX: Final[int] = 60


class RegistryError(RuntimeError):
    """The registry itself is malformed — a defect in this package, not a caller error.

    Raised at import for the structural checks, and from a generator asked to
    describe a record that cannot be described. Never raised in response to
    anything a caller sent: those are `ArgumentError`.
    """


@dataclass(frozen=True, slots=True)
class Param:
    """One argument an action accepts.

    `choices`, `minimum`, and `maximum` are the valid set in machine-readable
    form: they become the JSON Schema constraint, the value the validator
    checks, and the enumeration an error message quotes back.

    `items` is the same idea one level down, and an array must carry it. A bare
    `{"type": "array"}` tells a model nothing about what to put in the list, and
    leaves the validator accepting `[1, 2]` for a list of ids — which then fails
    somewhere below with an error phrased about whatever the elements were used
    for rather than about what the caller sent.

    `refused_hint` is for the case where a rejected value is not a typo but a
    request for something this surface does elsewhere. The enumeration alone says
    what is allowed and not what to do instead, which is the difference between a
    caller retrying blind and a caller reaching the right action — so a parameter
    whose invalid values have a *destination* names it here and the refusal
    carries it.
    """

    name: str
    type: str
    description: str
    required: bool = False
    choices: tuple[str, ...] | None = None
    minimum: int | None = None
    maximum: int | None = None
    items: str | None = None
    refused_hint: str | None = None

    def __post_init__(self) -> None:
        if self.type not in _JSON_TYPES:
            raise RegistryError(f"Param {self.name!r} has unsupported type {self.type!r}.")
        if self.type == "array" and self.items not in _ELEMENT_TYPES:
            raise RegistryError(
                f"Array param {self.name!r} must declare items as one of {', '.join(_ELEMENT_TYPES)}, got {self.items!r}."
            )
        if self.type != "array" and self.items is not None:
            raise RegistryError(f"Param {self.name!r} is {_article(self.type)} and cannot declare items.")

    def json_schema(self) -> dict[str, object]:
        schema: dict[str, object] = {"type": self.type, "description": self.description}
        if self.choices is not None:
            schema["enum"] = list(self.choices)
        if self.minimum is not None:
            schema["minimum"] = self.minimum
        if self.maximum is not None:
            schema["maximum"] = self.maximum
        if self.items is not None:
            schema["items"] = {"type": self.items}
        return schema


@dataclass(frozen=True, slots=True)
class Action:
    """One operation a tool can be asked to perform.

    `retired` names arguments this action no longer takes, or never took under
    that name, each with what to send instead. A caller still sending one is
    refused with that sentence rather than with the bare "does not take": the
    surface broke once (the owner's ruling 3 of 2026-11-19), and an
    agent or a household's script written before it learns the new form from
    the refusal itself. Never a shim: the call is refused, not translated.
    """

    name: str
    description: str
    example: str
    params: tuple[Param, ...] = ()
    tips: tuple[str, ...] = ()
    retired: Mapping[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if clash := sorted(set(self.retired) & {param.name for param in self.params}):
            raise RegistryError(f"Action {self.name!r} both takes and retires {clash}.")

    @property
    def required_params(self) -> tuple[Param, ...]:
        return tuple(param for param in self.params if param.required)

    @property
    def optional_params(self) -> tuple[Param, ...]:
        return tuple(param for param in self.params if not param.required)


@dataclass(frozen=True, slots=True)
class ToolRecord:
    """One MCP tool: a noun, dispatching on a required `action` string.

    `unavailable_note` marks a tool whose name is registered but whose actions
    have not been built. Registering the name from the start is deliberate —
    tool names are a frozen contract, so they are all claimed at once rather
    than appearing one at a time and tempting a rename along the way.

    `moved` names actions this tool took once and another tool takes now, each
    with that tool's name. A call to one is refused naming where it went, never
    answered "unknown action" (which reads as "it does not exist") and never
    forwarded. `tools.py` checks at import that each destination declares it.
    """

    name: str
    title: str
    summary: str
    read_only: bool
    destructive: bool
    open_world: bool
    actions: tuple[Action, ...] = ()
    unavailable_note: str | None = None
    moved: Mapping[str, str] = field(default_factory=dict)
    _by_name: dict[str, Action] = field(default_factory=dict, repr=False, compare=False)

    def __post_init__(self) -> None:
        actions = (*self.actions, self._help_action())
        seen: dict[str, Action] = {}
        for action in actions:
            if action.name in seen:
                raise RegistryError(f"{self.name} declares action {action.name!r} twice.")
            seen[action.name] = action
        self._by_name.update(seen)
        if still_here := sorted(set(self.moved) & set(seen)):
            raise RegistryError(f"{self.name} declares {still_here} and records them as moved away.")
        if to_itself := sorted(name for name, tool in self.moved.items() if tool == self.name):
            raise RegistryError(f"{self.name} records {to_itself} as moved to itself.")
        # A tool marked unavailable refuses every action but `help`, so actions
        # declared alongside the note are unreachable — the half-finished state
        # of flipping a tool from unbuilt to built. Silent otherwise: the tool
        # answers "not available yet" to the very actions it advertises.
        if self.unavailable_note is not None and self.actions:
            raise RegistryError(
                f"{self.name} declares actions {sorted(a.name for a in self.actions)} but is still marked unavailable; "
                "clear unavailable_note when the actions are wired."
            )
        self._check_params_agree()

    def _help_action(self) -> Action:
        return Action(
            name=HELP_ACTION,
            description="List every action this tool takes, with its parameters, an example, and tips.",
            example=f"{self.name}(action='help')",
            tips=("help never reads the Library, so it works even when nothing has been curated yet.",),
        )

    def _check_params_agree(self) -> None:
        """Refuse a registry where one parameter name means two things.

        Every action's parameters are flattened onto a single wire schema, so
        two actions declaring `limit` as an integer and a string, or with
        different maxima, would produce a schema that lies about one of them
        while per-action validation quietly enforced the other. Everything a
        declaration publishes but its description must agree; the descriptions
        may differ, because the published one is composed from all of them.
        Caught at import because the alternative is a client discovering it.
        """
        for name, declarations in self.declarations().items():
            (first_action, first), *rest = declarations
            for action_name, param in rest:
                if _constraints(param) != _constraints(first):
                    raise RegistryError(
                        f"{self.name} declares {name!r} inconsistently: "
                        f"{first_action!r} as {_constraints(first)} and {action_name!r} as {_constraints(param)}."
                    )

    @property
    def action_names(self) -> tuple[str, ...]:
        return tuple(self._by_name)

    @property
    def available(self) -> bool:
        """False while the tool answers `help` and nothing else."""
        return self.unavailable_note is None

    def action(self, name: str) -> Action | None:
        return self._by_name.get(name)

    def declarations(self) -> dict[str, list[tuple[str, Param]]]:
        """Each parameter name, with every action that declares it and how, in declaration order."""
        declared: dict[str, list[tuple[str, Param]]] = {}
        for action in self._by_name.values():
            for param in action.params:
                declared.setdefault(param.name, []).append((action.name, param))
        return declared

    def all_params(self) -> tuple[Param, ...]:
        """Every parameter any action takes, each named once, as the wire schema publishes it.

        The constraints are the first declaration's, which `_check_params_agree`
        holds every other declaration to. The description is composed from
        every action's, so a name two actions use for different things says
        both, rather than one action's meaning standing for the other's.
        """
        return tuple(
            replace(declarations[0][1], description=_composed_description(declarations))
            for declarations in self.declarations().values()
        )


def _constraints(param: Param) -> dict[str, object]:
    """What a declaration publishes apart from its description: what every declaration of the name must agree on."""
    return {key: value for key, value in param.json_schema().items() if key != "description"}


def _composed_description(declarations: Sequence[tuple[str, Param]]) -> str:
    """One description for a name, saying what each action means by it.

    Actions are grouped by wording, so ten actions that share one sentence and
    one that words it differently give two clauses, not eleven; a name every
    action words alike keeps its sentence unchanged.
    """
    wordings: dict[str, list[str]] = {}
    for action_name, param in declarations:
        wordings.setdefault(param.description, []).append(action_name)
    if len(wordings) == 1:
        return next(iter(wordings))
    return " ".join(f"For action={_alternatives(names)}: {text}" for text, names in wordings.items())


def _alternatives(names: Sequence[str]) -> str:
    quoted = [f"{name!r}" for name in names]
    if len(quoted) == 1:
        return quoted[0]
    return f"{', '.join(quoted[:-1])} or {quoted[-1]}"


def description(tool: ToolRecord) -> str:
    """The tool description a client sees: a summary and the action menu.

    Depth lives behind `action='help'` rather than here, because this text is
    truncated at 2 KB by the client and a truncated menu is worse than a short
    one.
    """
    lines = [tool.summary, "", "Actions:"]
    lines.extend(f"  {name} — {tool.action(name).description}" for name in tool.action_names)  # type: ignore[union-attr]
    lines.append("")
    if tool.unavailable_note is None:
        lines.append(f"Call with action='<name>' plus that action's parameters. {tool.name}(action='help') shows them.")
    else:
        lines.append(tool.unavailable_note)
    return "\n".join(lines)


def input_schema(tool: ToolRecord) -> dict[str, object]:
    """The flattened wire schema: `action` required, everything else optional.

    A nested `params: {...}` envelope is hostile to a model writing the call,
    and a wire-level discriminated union would force callers to widen to a
    plain string anyway because the valid set is runtime data. So the union of
    every action's parameters is flattened here and checked per action at
    dispatch.
    """
    properties: dict[str, object] = {
        "action": {
            "type": "string",
            "enum": list(tool.action_names),
            "description": "Which operation to perform. Required.",
        }
    }
    for param in tool.all_params():
        properties[param.name] = param.json_schema()
    return {"type": "object", "properties": properties, "required": ["action"]}


def help_payload(tool: ToolRecord) -> dict[str, object]:
    """The `help` result: the same records the schema was generated from."""
    return {
        "tool": tool.name,
        "title": tool.title,
        "summary": tool.summary,
        "available": tool.available,
        "note": tool.unavailable_note,
        "actions": [_action_help(tool.action(name)) for name in tool.action_names],  # type: ignore[arg-type]
        # Where each action this tool no longer takes went, so a caller reading
        # help after a refusal finds it here too.
        "moved": dict(tool.moved),
    }


def _action_help(action: Action) -> dict[str, object]:
    return {
        "action": action.name,
        "description": action.description,
        "required_parameters": [_param_help(param) for param in action.required_params],
        "optional_parameters": [_param_help(param) for param in action.optional_params],
        "example": action.example,
        "tips": list(action.tips),
    }


def _param_help(param: Param) -> dict[str, object]:
    described: dict[str, object] = {
        "name": param.name,
        "type": param.type,
        "description": param.description,
    }
    if param.choices is not None:
        described["valid_values"] = list(param.choices)
    if param.items is not None:
        described["items"] = param.items
    bounds = _bounds(param)
    if bounds:
        described["range"] = bounds
    return described


def _bounds(param: Param) -> dict[str, int]:
    """Only the bounds that exist.

    A one-sided range reported as `{"minimum": 0, "maximum": null}` reads as a
    bound of null rather than as no upper bound at all. Shared by `help` and by
    the range error, so the two cannot describe the same parameter differently.
    """
    return {name: value for name, value in (("minimum", param.minimum), ("maximum", param.maximum)) if value is not None}


def _bounds_phrase(param: Param) -> str:
    """The range in words, for whichever bounds the parameter actually has.

    Refuses the no-bounds case rather than falling through to it: the fall-through
    would render "at most None", which is the exact string this helper exists to
    prevent, and it would come back the first time anything but the range check
    calls this.
    """
    if param.minimum is not None and param.maximum is not None:
        return f"between {param.minimum} and {param.maximum}"
    if param.minimum is not None:
        return f"at least {param.minimum}"
    if param.maximum is not None:
        return f"at most {param.maximum}"
    raise RegistryError(f"Param {param.name!r} has no bounds to describe.")


class ArgumentError(Exception):
    """Arguments that do not fit the action, described so a caller can fix it.

    Carries the enumerated valid set alongside the message: every error on
    this surface names what was wrong *and* what would have been right, and
    the only way to guarantee that is to make the valid set part of the
    exception rather than something each call site remembers to add.
    """

    def __init__(self, message: str, *, enumeration: Mapping[str, object] | None = None, example: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.enumeration: Mapping[str, object] = dict(enumeration or {})
        self.example = example


def resolve_action(tool: ToolRecord, arguments: Mapping[str, object]) -> Action:
    """Pick the action named by the arguments, or explain why none matched."""
    raw = arguments.get("action")
    valid = {"valid_actions": list(tool.action_names)}
    help_example = f"{tool.name}(action='help')"

    if raw is None:
        raise ArgumentError(f"{tool.name} requires an 'action' parameter.", enumeration=valid, example=help_example)
    if not isinstance(raw, str):
        raise ArgumentError(f"'action' must be a string, got {_render(raw)}.", enumeration=valid, example=help_example)

    # Checked before the action lookup, not after. An unbuilt tool declares no
    # actions, so every real action name would otherwise come back as "unknown
    # action" — telling a caller the action does not exist when the truth is
    # that the tool does not serve it yet.
    if not tool.available and raw != HELP_ACTION:
        raise ArgumentError(
            f"{tool.name}(action={raw!r}) is not available yet — this tool answers only action='help'.",
            enumeration=valid,
            example=help_example,
        )

    moved_to = tool.moved.get(raw)
    if moved_to is not None:
        raise ArgumentError(
            f"{tool.name}(action={raw!r}) has moved: call {moved_to}(action={raw!r}) instead. "
            f"{moved_to}(action='help') shows its parameters.",
            enumeration={**valid, "moved_to": {raw: moved_to}},
            example=f"{moved_to}(action='help')",
        )

    action = tool.action(raw)
    if action is None:
        raise ArgumentError(f"Unknown action: {raw!r}", enumeration=valid, example=help_example)
    return action


def validate(tool: ToolRecord, action: Action, arguments: Mapping[str, object]) -> dict[str, object]:
    """Check the arguments against the action's parameters and return them.

    Values come back unchanged; this validates rather than coerces, so a
    caller that sent `"10"` for an integer is told so instead of having it
    quietly accepted and a different caller's `10` behaving identically.
    """
    declared = {param.name: param for param in action.params}
    supplied = {name: value for name, value in arguments.items() if name != "action"}

    retired = sorted(name for name in supplied if name in action.retired)
    if retired:
        raise ArgumentError(
            " ".join(f"{tool.name}(action={action.name!r}) no longer takes {name!r}: {action.retired[name]}" for name in retired),
            enumeration=_parameter_enumeration(action),
            example=action.example,
        )

    unknown = sorted(set(supplied) - set(declared))
    if unknown:
        raise ArgumentError(
            f"{tool.name}(action={action.name!r}) does not take {_english_list(unknown)}.",
            enumeration=_parameter_enumeration(action),
            example=action.example,
        )

    missing = sorted(param.name for param in action.required_params if supplied.get(param.name) is None)
    if missing:
        raise ArgumentError(
            f"{tool.name}(action={action.name!r}) requires {_english_list(missing)}.",
            enumeration=_parameter_enumeration(action),
            example=action.example,
        )

    for name, value in supplied.items():
        if value is not None:
            _check_value(declared[name], value, action)
    return {name: value for name, value in supplied.items() if value is not None}


def _check_value(param: Param, value: object, action: Action) -> None:
    expected = _JSON_TYPES[param.type]
    # bool is a subclass of int in Python; an integer parameter given `true`
    # would otherwise pass and then behave as 1.
    if param.type == "integer" and isinstance(value, bool):
        raise ArgumentError(
            f"Parameter {param.name!r} must be an integer, got {_render(value)}.",
            enumeration={"parameter_types": {param.name: param.type}},
            example=action.example,
        )
    if not isinstance(value, expected):
        raise ArgumentError(
            f"Parameter {param.name!r} must be {_article(param.type)}, got {_render(value)}.",
            enumeration={"parameter_types": {param.name: param.type}},
            example=action.example,
        )
    if param.items is not None and isinstance(value, list):
        _check_elements(param, param.items, value, action)
    if param.choices is not None and value not in param.choices:
        raise ArgumentError(
            # The hint joins the message rather than riding in its own field: a
            # caller that reads only `error` is the one this exists for, and it
            # is the field every client shows first.
            f"Invalid value for {param.name!r}: {_render(value)}."
            + ("" if param.refused_hint is None else f" {param.refused_hint}"),
            enumeration={"valid_values": {param.name: list(param.choices)}},
            example=action.example,
        )
    if isinstance(value, int) and (
        (param.minimum is not None and value < param.minimum) or (param.maximum is not None and value > param.maximum)
    ):
        raise ArgumentError(
            f"Parameter {param.name!r} must be {_bounds_phrase(param)}, got {value}.",
            enumeration={"parameter_range": {param.name: _bounds(param)}},
            example=action.example,
        )


def _check_elements(param: Param, element_type: str, values: list[object], action: Action) -> None:
    """Check every element, and say which one was wrong.

    The position is in the message because a list of forty ids with one integer
    in it is a caller error nobody can find from "must be an array of string".
    A `bool` is refused for an integer element for the same reason it is at the
    top level: it is an `int` in Python and would go on to behave as 1.

    The element type is passed rather than read off the param, so the caller's
    "this one has elements" check is the same fact this function relies on —
    there is no second, unreachable branch here for the case it already ruled out.
    """
    expected = _JSON_TYPES[element_type]
    for position, element in enumerate(values):
        if isinstance(element, expected) and not (element_type == "integer" and isinstance(element, bool)):
            continue
        raise ArgumentError(
            f"Parameter {param.name!r} must be an array of {element_type}, but item {position} is {_render(element)}.",
            enumeration={"parameter_types": {param.name: f"array of {element_type}"}},
            example=action.example,
        )


def _parameter_enumeration(action: Action) -> dict[str, object]:
    return {
        "required_parameters": [param.name for param in action.required_params],
        "optional_parameters": [param.name for param in action.optional_params],
    }


def _english_list(names: Sequence[str]) -> str:
    quoted = [f"{name!r}" for name in names]
    if len(quoted) == 1:
        return quoted[0]
    return f"{', '.join(quoted[:-1])} and {quoted[-1]}"


def _article(json_type: str) -> str:
    return f"an {json_type}" if json_type[0] in "aeiou" else f"a {json_type}"


def _render(value: object) -> str:
    """Quote a caller's value back safely, without letting a huge one through."""
    text = json.dumps(value) if not isinstance(value, str) else repr(value)
    return text if len(text) <= _RENDERED_MAX else f"{text[: _RENDERED_MAX - 3]}..."
