"""Task parameters: a dataclass is turned into a JSON Schema and used to check requests.

Both come from one small tree of "nodes" built from the field's type, so the schema the control
plane reads and the checks the SDK makes cannot drift apart. Supported types: `str`, `int`,
`float`, `bool`, `Literal[...]`, `X | None` (or `Optional[X]`), `list[X]` of those, and another
dataclass, checked the same way (for a list of objects such as `list[Piece]`).
"""

from __future__ import annotations

import dataclasses
import math
import types
import typing
from dataclasses import dataclass
from typing import Any, Literal, Union

from .errors import InvalidParams

# Keys of `field(metadata=...)` that become JSON Schema keywords and checks.
_SCALAR_KEYWORDS = {"minimum": "minimum", "maximum": "maximum", "multiple_of": "multipleOf"}
_SIZE_KEYWORDS = {"min_length": "minLength", "max_length": "maxLength"}
_JSON_NAMES = {str: "string", int: "integer", float: "number", bool: "boolean"}
_JSON_TYPE_OF_VALUE = {
    str: "text",
    bool: "true or false",
    int: "a whole number",
    float: "a number",
    list: "a list",
    dict: "an object",
    type(None): "null",
}


def _describe(value: Any) -> str:
    return _JSON_TYPE_OF_VALUE.get(type(value), type(value).__name__)


# ─── Nodes: what one value may be ──────────────────────────────────────────────────────────────


@dataclass
class _Scalar:
    kind: type  # str, int, float or bool
    minimum: float | None = None
    maximum: float | None = None
    multiple_of: int | None = None  # whole numbers only
    min_length: int | None = None
    max_length: int | None = None

    def __post_init__(self) -> None:
        if self.multiple_of is not None and (self.kind is not int or self.multiple_of < 1):
            raise TypeError("`multiple_of` needs a whole-number field and a positive value")

    def schema(self) -> dict[str, Any]:
        schema: dict[str, Any] = {"type": _JSON_NAMES[self.kind]}
        for key, keyword in {**_SCALAR_KEYWORDS, **_SIZE_KEYWORDS}.items():
            if getattr(self, key) is not None:
                schema[keyword] = getattr(self, key)
        return schema

    def check(self, value: Any, where: str) -> Any:
        if self.kind is bool:
            if not isinstance(value, bool):
                raise InvalidParams(f"`{where}` must be true or false, got {_describe(value)}")
            return value
        if self.kind is str:
            if not isinstance(value, str):
                raise InvalidParams(f"`{where}` must be text, got {_describe(value)}")
            _check_size(where, len(value), self.min_length, self.max_length, "characters")
            return value
        # `bool` is an `int` in Python, but `true` is not a number in JSON.
        is_number = isinstance(value, int | float) and not isinstance(value, bool)
        if self.kind is int and not (isinstance(value, int) and not isinstance(value, bool)):
            raise InvalidParams(f"`{where}` must be a whole number, got {_describe(value)}")
        if self.kind is float and not is_number:
            raise InvalidParams(f"`{where}` must be a number, got {_describe(value)}")
        if isinstance(value, float) and not math.isfinite(value):
            raise InvalidParams(f"`{where}` must be a finite number")
        if self.minimum is not None and value < self.minimum:
            raise InvalidParams(f"`{where}` must be at least {self.minimum}, got {value}")
        if self.maximum is not None and value > self.maximum:
            raise InvalidParams(f"`{where}` must be at most {self.maximum}, got {value}")
        if self.multiple_of is not None and value % self.multiple_of:
            raise InvalidParams(f"`{where}` must be a multiple of {self.multiple_of}, got {value}")
        if self.kind is not float:
            return value
        try:
            return float(value)
        except OverflowError:
            # A whole number of JSON has no limit of size; a float stops near 1.8e308.
            raise InvalidParams(
                f"`{where}` is too large a number: it does not fit in a 64-bit float"
            ) from None


@dataclass
class _Choice:
    values: tuple[Any, ...]

    def schema(self) -> dict[str, Any]:
        schema: dict[str, Any] = {"enum": list(self.values)}
        kinds = {_JSON_NAMES[type(v)] for v in self.values}
        if len(kinds) == 1:
            schema = {"type": kinds.pop(), **schema}
        return schema

    def check(self, value: Any, where: str) -> Any:
        # `1 == True` in Python: compare the types too, so that `true` does not pass for `1`.
        if not any(value == v and type(value) is type(v) for v in self.values):
            options = ", ".join(repr(v) for v in self.values)
            raise InvalidParams(f"`{where}` must be one of {options}")
        return value


@dataclass
class _ListOf:
    item: _Node
    min_items: int | None = None
    max_items: int | None = None

    def schema(self) -> dict[str, Any]:
        schema: dict[str, Any] = {"type": "array", "items": self.item.schema()}
        if self.min_items is not None:
            schema["minItems"] = self.min_items
        if self.max_items is not None:
            schema["maxItems"] = self.max_items
        return schema

    def check(self, value: Any, where: str) -> Any:
        if not isinstance(value, list):
            raise InvalidParams(f"`{where}` must be a list, got {_describe(value)}")
        _check_size(where, len(value), self.min_items, self.max_items, "items")
        return [self.item.check(item, f"{where}[{i}]") for i, item in enumerate(value)]


@dataclass
class _Nullable:
    inner: _Node

    def schema(self) -> dict[str, Any]:
        schema = self.inner.schema()
        if "type" in schema:
            schema["type"] = [schema["type"], "null"]
        if "enum" in schema:
            schema["enum"] = [*schema["enum"], None]
        return schema

    def check(self, value: Any, where: str) -> Any:
        return None if value is None else self.inner.check(value, where)


@dataclass
class _Object:
    """A dataclass: the parameters themselves, or an object nested in them."""

    cls: type

    def schema(self) -> dict[str, Any]:
        properties: dict[str, Any] = {}
        fields = _fields(self.cls)
        for f, node in fields:
            schema = node.schema()
            if "description" in f.metadata:
                schema["description"] = f.metadata["description"]
            # A default of None means "not given", which the schema says by not requiring it.
            if _has_default(f) and _default(f) is not None:
                schema["default"] = _default(f)
            properties[f.name] = schema
        required = [f.name for f, _ in fields if not _has_default(f)]
        schema = {
            "type": "object",
            "properties": properties,
            "additionalProperties": False,
        }
        if required:
            schema["required"] = required
        return schema

    def check(self, value: Any, where: str) -> Any:
        """`where` is empty for the parameters themselves, so that their fields keep plain names."""
        if not isinstance(value, dict):
            raise InvalidParams(f"`{where or 'params'}` must be an object, got {_describe(value)}")
        fields = _fields(self.cls)
        known = {f.name for f, _ in fields}
        for key in value:
            if key not in known:
                raise InvalidParams(f"`{_inside(where, key)}` is not a parameter of this task")
        values = {}
        for f, node in fields:
            if f.name in value:
                values[f.name] = node.check(value[f.name], _inside(where, f.name))
            elif not _has_default(f):
                raise InvalidParams(f"`{_inside(where, f.name)}` is required")
        try:
            return self.cls(**values)
        except (TypeError, ValueError) as error:  # a `__post_init__` may check across fields
            raise InvalidParams(str(error)) from error


def _inside(where: str, name: str) -> str:
    return f"{where}.{name}" if where else name


_Node = _Scalar | _Choice | _ListOf | _Nullable | _Object


def _check_size(where: str, size: int, low: int | None, high: int | None, unit: str) -> None:
    if low is not None and size < low:
        raise InvalidParams(f"`{where}` must have at least {low} {unit}, got {size}")
    if high is not None and size > high:
        raise InvalidParams(f"`{where}` must have at most {high} {unit}, got {size}")


def _node(tp: Any, meta: dict[str, Any], where: str) -> _Node:
    origin = typing.get_origin(tp)
    args = typing.get_args(tp)
    if origin in (Union, types.UnionType):
        rest = [a for a in args if a is not type(None)]
        if len(rest) == 1 and len(args) == 2:
            return _Nullable(_node(rest[0], meta, where))
    elif origin is Literal:
        if not all(type(v) in (str, int, bool) for v in args):
            raise TypeError(f"{where}: Literal values must be str, int or bool")
        return _Choice(args)
    elif origin is list and len(args) == 1:
        # The size keys describe the list; the numeric ones describe its items.
        item_meta = {k: v for k, v in meta.items() if k in _SCALAR_KEYWORDS}
        return _ListOf(
            _node(args[0], item_meta, where), meta.get("min_length"), meta.get("max_length")
        )
    elif isinstance(tp, type) and dataclasses.is_dataclass(tp):
        return _Object(tp)
    elif tp in _JSON_NAMES:
        keys = (*_SCALAR_KEYWORDS, *_SIZE_KEYWORDS)
        return _Scalar(tp, **{k: meta[k] for k in keys if k in meta})
    raise TypeError(f"{where}: unsupported parameter type {tp!r}")


# ─── A parameter class ──────────────────────────────────────────────────────────────────────────


def _fields(cls: type) -> list[tuple[dataclasses.Field, _Node]]:
    if not dataclasses.is_dataclass(cls):
        raise TypeError(f"{cls!r} must be a dataclass to describe task parameters")
    hints = typing.get_type_hints(cls)
    return [
        (f, _node(hints[f.name], f.metadata, f"{cls.__name__}.{f.name}"))
        for f in dataclasses.fields(cls)
    ]


def _has_default(f: dataclasses.Field) -> bool:
    return f.default is not dataclasses.MISSING or f.default_factory is not dataclasses.MISSING


def _default(f: dataclasses.Field) -> Any:
    return f.default if f.default is not dataclasses.MISSING else f.default_factory()


def json_schema(cls: type) -> dict[str, Any]:
    """The JSON Schema the control plane receives in the manifest for this parameter class."""
    return _Object(cls).schema()


def parse(cls: type, data: Any) -> Any:
    """Check `data` against the parameter class and return an instance of it.

    Raises `InvalidParams` with a message that names the field (`pieces[0].model` inside a list
    of objects).
    """
    return _Object(cls).check(data, "")
