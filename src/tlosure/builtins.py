import json
import math
from collections.abc import Callable, Generator
from dataclasses import dataclass
from typing import Any

from tlosure.edn import Form, Keyword, dumps


class EvalError(Exception):
    pass


class FuelExhaustedError(EvalError):

    def __init__(self, message: str, *, budget: int):
        super().__init__(message)
        self.budget = budget


class EvalDepthError(EvalError):
    pass


@dataclass(frozen=True)
class Closure:

    params: list[str]
    rest: str | None
    body: list[Any]
    env: dict[str, Any]
    name: str | None = None


@dataclass(frozen=True)
class Builtin:

    fn: Callable[..., Any] | None = None
    pure: bool = True
    closure: Closure | None = None

    def __post_init__(self) -> None:
        if (self.fn is None) == (self.closure is None):
            raise ValueError("Builtin needs exactly one of fn / closure")

    @staticmethod
    def from_closure(closure: Closure, *, pure: bool = True) -> "Builtin":
        return Builtin(pure=pure, closure=closure)


@dataclass(frozen=True)
class BuiltinFunction:

    name: str
    builtin: Builtin


@dataclass(frozen=True)
class FunctionCall:

    target: Closure | BuiltinFunction
    args: list[Any]


def _collection_callback(name: str, fn: Any, coll: Any) -> None:
    if not isinstance(fn, (Closure, BuiltinFunction)):
        raise EvalError(f"{name} expects a function")
    if not isinstance(coll, list) or isinstance(coll, Form):
        raise EvalError(f"{name} expects a vector collection")


def builtin_map(env: dict[str, Any], fn: Any, coll: Any) -> Generator[FunctionCall, Any, Any]:
    _collection_callback("map", fn, coll)
    result: list[Any] = []
    for item in coll:
        result.append((yield FunctionCall(fn, [item])))
    return result


def builtin_filter(env: dict[str, Any], fn: Any, coll: Any) -> Generator[FunctionCall, Any, Any]:
    _collection_callback("filter", fn, coll)
    result: list[Any] = []
    for item in coll:
        if (yield FunctionCall(fn, [item])):
            result.append(item)
    return result


def builtin_reduce(
    env: dict[str, Any], fn: Any, init: Any, coll: Any
) -> Generator[FunctionCall, Any, Any]:
    _collection_callback("reduce", fn, coll)
    result = init
    for item in coll:
        result = yield FunctionCall(fn, [result, item])
    return result


@dataclass(frozen=True)
class BuiltinCall:

    name: str
    builtin: Builtin
    args: list[Any]
    env: dict[str, Any]
    depth: int = 0

    def invoke(self) -> Any:
        fn = self.builtin.fn
        if fn is None:
            raise EvalError("closure-backed words must run through the evaluator")
        return fn(self.env, *self.args)




def builtin_contains(env: dict[str, Any], coll: Any, item: Any) -> bool:
    if isinstance(coll, str):
        return isinstance(item, str) and item in coll
    if isinstance(coll, (list, tuple)):
        return item in coll
    raise EvalError(f"contains? expects a vector or string, got {type(coll).__name__}")


def _value_equal(a: Any, b: Any) -> bool:
    if isinstance(a, str) or isinstance(b, str):
        return bool(type(a) is type(b) and a == b)
    return bool(a == b)


def builtin_eq(env: dict[str, Any], *args: Any) -> bool:
    if len(args) < 2:
        return True
    return all(_value_equal(args[0], arg) for arg in args[1:])


def builtin_not(env: dict[str, Any], value: Any) -> bool:
    return not value


def builtin_get(env: dict[str, Any], target: Any, key: Any, default: Any = None) -> Any:
    if not isinstance(target, dict):
        return default
    return target.get(key, default)


def builtin_str(env: dict[str, Any], *args: Any) -> str:
    return "".join(arg if type(arg) is str else dumps(arg) for arg in args)


def _str_arg(name: str, value: Any) -> str:
    if type(value) is not str:
        raise EvalError(f"{name} expects a string, got {type(value).__name__}")
    return value


def builtin_split(env: dict[str, Any], s: Any, sep: Any) -> list[str]:
    text = _str_arg("split", s)
    separator = _str_arg("split", sep)
    if not separator:
        raise EvalError("split separator must be non-empty")
    return text.split(separator)


def builtin_join(env: dict[str, Any], sep: Any, coll: Any) -> str:
    separator = _str_arg("join", sep)
    if not isinstance(coll, list):
        raise EvalError(f"join expects a vector, got {type(coll).__name__}")
    return separator.join(_str_arg("join", item) for item in coll)


def builtin_substring(env: dict[str, Any], s: Any, start: Any, end: Any = None) -> str:
    text = _str_arg("substring", s)
    for name, bound in (("start", start), ("end", end)):
        if bound is not None and (not isinstance(bound, int) or isinstance(bound, bool)):
            raise EvalError(f"substring {name} must be an int, got {type(bound).__name__}")
    return text[start:end]


def builtin_count(env: dict[str, Any], coll: Any) -> int:
    if coll is None:
        return 0
    if isinstance(coll, (list, dict, str)):
        return len(coll)
    raise EvalError(f"count expects a vector, map or string, got {type(coll).__name__}")


def _put_map_entry(
    mapping: dict[Any, Any], key_types: dict[Any, type], key: Any, value: Any
) -> None:
    if key in key_types and key_types[key] is not type(key):
        raise EvalError("map keys collide across EDN types")
    key_types[key] = type(key)
    mapping[key] = value


def builtin_assoc(env: dict[str, Any], target: Any, *pairs: Any) -> dict[Any, Any] | list[Any]:
    if len(pairs) % 2:
        raise EvalError("assoc expects key-value pairs")
    if isinstance(target, dict):
        mapping = dict(target)
        key_types = {key: type(key) for key in mapping}
        for key, value in zip(pairs[::2], pairs[1::2], strict=True):
            try:
                _put_map_entry(mapping, key_types, key, value)
            except TypeError as error:
                raise EvalError("assoc map key must be hashable") from error
        return mapping
    if type(target) is list:
        vector = list(target)
        for key, value in zip(pairs[::2], pairs[1::2], strict=True):
            if type(key) is not int or not 0 <= key <= len(vector):
                raise EvalError("assoc vector index must be an integer within [0, count]")
            if key == len(vector):
                vector.append(value)
            else:
                vector[key] = value
        return vector
    raise EvalError("assoc expects a map or vector")


def builtin_dissoc(env: dict[str, Any], target: Any, *keys: Any) -> dict[Any, Any]:
    if not isinstance(target, dict):
        raise EvalError("dissoc expects a map")
    result = dict(target)
    for key in keys:
        try:
            hash(key)
            result.pop(key, None)
        except TypeError as error:
            raise EvalError("dissoc map key must be hashable") from error
    return result


def builtin_conj(env: dict[str, Any], target: Any, *items: Any) -> dict[Any, Any] | list[Any]:
    if type(target) is list:
        return [*target, *items]
    if isinstance(target, dict):
        result = dict(target)
        key_types = {key: type(key) for key in result}
        for item in items:
            if type(item) is not list or len(item) != 2:
                raise EvalError("conj map entries must be two-element vectors")
            try:
                _put_map_entry(result, key_types, item[0], item[1])
            except TypeError as error:
                raise EvalError("conj map key must be hashable") from error
        return result
    raise EvalError("conj expects a map or vector")


def builtin_keys(env: dict[str, Any], target: Any) -> list[Any]:
    if not isinstance(target, dict):
        raise EvalError("keys expects a map")
    return list(target)


def builtin_vals(env: dict[str, Any], target: Any) -> list[Any]:
    if not isinstance(target, dict):
        raise EvalError("vals expects a map")
    return list(target.values())


def builtin_integer(env: dict[str, Any], value: Any) -> bool:
    return type(value) is int


def builtin_assert(env: dict[str, Any], condition: Any, message: str) -> Any:
    if not condition:
        raise EvalError(str(message))
    return condition


JSON_MAX_NODES = 100_000
JSON_MAX_BYTES = 1_048_576
JSON_MAX_DEPTH = 100


def builtin_json_encode(env: dict[str, Any], value: Any) -> str:
    active: set[int] = set()
    nodes = 0
    output_bytes = 0

    def charge(size: int) -> None:
        nonlocal output_bytes
        if size > JSON_MAX_BYTES - output_bytes:
            raise EvalError(f"JSON output exceeds {JSON_MAX_BYTES} UTF-8 bytes")
        output_bytes += size

    def charge_string(item: str) -> None:
        charge(2)
        for char in item:
            code = ord(char)
            if 0xD800 <= code <= 0xDFFF:
                raise EvalError("JSON strings must contain valid Unicode scalar values")
            if char in '"\\\b\f\n\r\t':
                charge(2)
            elif code < 0x20:
                charge(6)
            else:
                charge(1 if code < 0x80 else 2 if code < 0x800 else 3 if code < 0x10000 else 4)

    def normalize(item: Any, depth: int) -> Any:
        nonlocal nodes
        if depth > JSON_MAX_DEPTH:
            raise EvalError(f"JSON nesting exceeds {JSON_MAX_DEPTH}")
        nodes += 1
        if nodes > JSON_MAX_NODES:
            raise EvalError(f"JSON expansion exceeds {JSON_MAX_NODES} nodes")
        if item is None:
            charge(4)
            return item
        if type(item) is bool:
            charge(4 if item else 5)
            return item
        if type(item) is str:
            charge_string(item)
            return item
        if type(item) is int:
            minimum_digits = max(1, (item.bit_length() - 1) * 30102 // 100000 + 1)
            if minimum_digits + (item < 0) > JSON_MAX_BYTES - output_bytes:
                raise EvalError(f"JSON output exceeds {JSON_MAX_BYTES} UTF-8 bytes")
            try:
                charge(len(str(item)))
            except ValueError as error:
                raise EvalError("JSON integer exceeds decimal conversion limit") from error
            return item
        if type(item) is float and math.isfinite(item):
            charge(len(json.dumps(item, allow_nan=False)))
            return item
        if type(item) not in (list, dict):
            raise EvalError(f"not a JSON value: {type(item).__name__}")
        identity = id(item)
        if identity in active:
            raise EvalError("cyclic JSON value")
        active.add(identity)
        try:
            charge(2 + max(0, len(item) - 1))
            if type(item) is list:
                return [normalize(child, depth + 1) for child in item]
            result: dict[str, Any] = {}
            for key, child in item.items():
                if type(key) not in (str, Keyword):
                    raise EvalError("JSON object keys must be strings or keywords")
                charge_string(key)
                charge(1)
                if type(key) is Keyword:
                    key = str(key)
                if key in result:
                    raise EvalError("duplicate normalized JSON key")
                result[key] = normalize(child, depth + 1)
            return result
        finally:
            active.remove(identity)

    return json.dumps(
        normalize(value, 0), ensure_ascii=False, allow_nan=False, separators=(",", ":")
    )


CORE_BUILTINS: dict[str, Builtin] = {
    "map": Builtin(builtin_map),
    "filter": Builtin(builtin_filter),
    "reduce": Builtin(builtin_reduce),
    "assert": Builtin(builtin_assert, pure=True),
    "integer?": Builtin(builtin_integer, pure=True),
    "json-encode": Builtin(builtin_json_encode, pure=True),
    "assoc": Builtin(builtin_assoc, pure=True),
    "dissoc": Builtin(builtin_dissoc, pure=True),
    "conj": Builtin(builtin_conj, pure=True),
    "keys": Builtin(builtin_keys, pure=True),
    "vals": Builtin(builtin_vals, pure=True),
    "=": Builtin(builtin_eq, pure=True),
    "not": Builtin(builtin_not, pure=True),
    "contains?": Builtin(builtin_contains, pure=True),
    "get": Builtin(builtin_get, pure=True),
    "str": Builtin(builtin_str, pure=True),
    "split": Builtin(builtin_split, pure=True),
    "join": Builtin(builtin_join, pure=True),
    "substring": Builtin(builtin_substring, pure=True),
    "count": Builtin(builtin_count, pure=True),
}




def _num(x: Any) -> int | float:
    if not isinstance(x, (int, float)) or isinstance(x, bool):
        raise EvalError(f"expected a number, got {type(x).__name__}")
    return x


def builtin_add(env: dict[str, Any], *args: Any) -> int | float:
    total: int | float = 0
    for arg in args:
        total += _num(arg)
    return total


def builtin_mul(env: dict[str, Any], *args: Any) -> int | float:
    total: int | float = 1
    for arg in args:
        total *= _num(arg)
    return total


def builtin_div(env: dict[str, Any], a: Any, b: Any, *rest: Any) -> float:
    result = _num(a)
    for divisor in (b, *rest):
        divisor = _num(divisor)
        if divisor == 0:
            raise EvalError("division by zero")
        result /= divisor
    return result


def builtin_sub(env: dict[str, Any], a: Any, b: Any | None = None) -> int | float:
    return -_num(a) if b is None else _num(a) - _num(b)


def builtin_quot(env: dict[str, Any], a: Any, b: Any) -> int:
    if type(a) is not int or type(b) is not int:
        raise EvalError("quot expects integers")
    if b == 0:
        raise EvalError("division by zero")
    quotient = abs(a) // abs(b)
    return -quotient if (a < 0) != (b < 0) else quotient


def builtin_inc(env: dict[str, Any], a: Any) -> int | float:
    return _num(a) + 1


def builtin_dec(env: dict[str, Any], a: Any) -> int | float:
    return _num(a) - 1


def builtin_lt(env: dict[str, Any], a: Any, b: Any) -> bool:
    return _num(a) < _num(b)


def builtin_gt(env: dict[str, Any], a: Any, b: Any) -> bool:
    return _num(a) > _num(b)


def builtin_le(env: dict[str, Any], a: Any, b: Any) -> bool:
    return _num(a) <= _num(b)


def builtin_ge(env: dict[str, Any], a: Any, b: Any) -> bool:
    return _num(a) >= _num(b)


ARITHMETIC_BUILTINS: dict[str, Builtin] = {
    "+": Builtin(builtin_add, pure=True),
    "-": Builtin(builtin_sub, pure=True),
    "*": Builtin(builtin_mul, pure=True),
    "/": Builtin(builtin_div, pure=True),
    "quot": Builtin(builtin_quot, pure=True),
    "inc": Builtin(builtin_inc, pure=True),
    "dec": Builtin(builtin_dec, pure=True),
    "<": Builtin(builtin_lt, pure=True),
    ">": Builtin(builtin_gt, pure=True),
    "<=": Builtin(builtin_le, pure=True),
    ">=": Builtin(builtin_ge, pure=True),
}
