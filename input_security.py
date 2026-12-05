"""Bounded, literal-only public inputs and safe legacy parameter restoration.

This module deliberately uses only the standard library: versioned evaluation
workers load the same protection without installing the web application's deps.
"""

from __future__ import annotations

import ast
import base64
import io
import json
import math
import pickle
import pickletools
import re
import unicodedata

MB = 1_000_000
PARAMETER_UPLOAD_MB = 1
MAX_PARAMETER_ROWS = 256
MAX_PARAMETER_CHARS = 8_192
MAX_LITERAL_NODES = 2_048
MAX_LITERAL_DEPTH = 24
PICKLED_PARAM_KEY = "__robert_pickled_param__"
_NUMBER = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?\Z")
_CONTROLS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_BINARY_CONTROLS = re.compile(rb"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_LITERAL_PICKLE_OPS = frozenset((
    "INT BININT BININT1 BININT2 LONG LONG1 LONG4 FLOAT BINFLOAT NONE NEWTRUE NEWFALSE "
    "STRING BINSTRING SHORT_BINSTRING UNICODE BINUNICODE SHORT_BINUNICODE BINUNICODE8 "
    "LIST EMPTY_LIST APPEND APPENDS TUPLE EMPTY_TUPLE TUPLE1 TUPLE2 TUPLE3 "
    "DICT EMPTY_DICT SETITEM SETITEMS EMPTY_SET ADDITEMS FROZENSET "
    "MARK STOP POP POP_MARK DUP PUT BINPUT LONG_BINPUT GET BINGET LONG_BINGET MEMOIZE PROTO FRAME"
).split())
_MEMO_OPS = frozenset("PUT BINPUT LONG_BINPUT GET BINGET LONG_BINGET".split())


def check_text(value: str) -> None:
    """Reject controls and formula-like cells; never rewrite scientific data."""
    if _CONTROLS.search(value):
        raise ValueError("The CSV contains binary content or unsupported control characters. Upload a plain-text CSV.")
    candidate = unicodedata.normalize("NFKC", value).lstrip().lstrip("\ufeff").lstrip()
    if candidate[:1] in {"=", "+", "-", "@"} and not _NUMBER.fullmatch(candidate):
        raise ValueError("The CSV contains a spreadsheet-formula-like value (starting with =, +, - or @). Replace formulas with their literal values in the source CSV; signed numeric values are allowed.")


def check_csv_bytes(source) -> None:
    """Scan in fixed chunks before decoding or constructing a dataframe."""
    with source.open("rb") as handle:
        prefix = handle.read(16)
        if prefix.startswith((b"PK\x03\x04", b"\x1f\x8b", b"%PDF-", b"\x89PNG", b"\xff\xd8\xff", b"\x7fELF", b"\xd0\xcf\x11\xe0")):
            raise ValueError("The upload is a binary or compressed file. Upload an uncompressed, plain-text CSV.")
        handle.seek(0)
        while chunk := handle.read(65_536):
            if _BINARY_CONTROLS.search(chunk):
                raise ValueError("The CSV contains binary content or unsupported control characters. Upload a plain-text CSV (UTF-8 or Latin-1).")


def check_literal(value, *, allow_marker: bool = False) -> None:
    """Only bounded built-in scalar/container values may cross this boundary."""
    pending = [(value, 0)]
    count = 0
    while pending:
        item, depth = pending.pop()
        count += 1
        if count > MAX_LITERAL_NODES or depth > MAX_LITERAL_DEPTH:
            raise ValueError("The hyperparameter value is too complex or deeply nested.")
        if type(item) in (str, int, float, bool, type(None)):
            if isinstance(item, str):
                if len(item) > MAX_PARAMETER_CHARS:
                    raise ValueError("A hyperparameter value is too long.")
                if _CONTROLS.search(item):
                    raise ValueError("Hyperparameters cannot contain control characters.")
            if type(item) is float and not math.isfinite(item):
                raise ValueError("Hyperparameters must contain finite numeric values.")
        elif type(item) in (list, tuple, set, frozenset, dict):
            if isinstance(item, dict):
                if not allow_marker and PICKLED_PARAM_KEY in item:
                    raise ValueError("Serialized/pickled hyperparameter values are not accepted. Use ordinary literal values.")
                children = list(item.keys()) + list(item.values())
            else:
                children = item
            pending.extend((child, depth + 1) for child in children)
        else:
            raise ValueError("Hyperparameters support only literal numbers, strings, booleans, None and containers; executable objects are not accepted.")


def parse_literal(text: str, *, plain_string: bool = True):
    if len(text) > MAX_PARAMETER_CHARS:
        raise ValueError("A hyperparameter value is too long.")
    check_text(text)
    normalized = text.strip()
    if normalized.lower() in {"none", "null", ""}:
        return None
    if normalized.lower() in {"true", "false"}:
        return normalized.lower() == "true"
    try:
        tree = ast.parse(normalized, mode="eval")
    except (SyntaxError, ValueError, RecursionError) as exc:
        if plain_string and normalized[:1] not in "[{(\"'":
            check_literal(normalized)
            return normalized
        raise ValueError("A hyperparameter literal could not be parsed.") from exc
    pending = [(tree, 0)]
    count = 0
    while pending:
        node, depth = pending.pop()
        count += 1
        if count > MAX_LITERAL_NODES or depth > MAX_LITERAL_DEPTH:
            raise ValueError("The hyperparameter value is too complex or deeply nested.")
        pending.extend((child, depth + 1) for child in ast.iter_child_nodes(node))
    try:
        value = ast.literal_eval(tree)
    except (ValueError, TypeError, SyntaxError, RecursionError) as exc:
        # Unquoted sklearn choices such as "squared_error" are plain strings.
        if plain_string and isinstance(tree.body, ast.Name):
            return normalized
        raise ValueError("Use literal hyperparameter values; function calls and expressions are not accepted.") from exc
    check_literal(value)
    return value


def validate_parameter_rows(rows) -> dict:
    rows = list(rows)
    if len(rows) > MAX_PARAMETER_ROWS:
        raise ValueError(f"The hyperparameters CSV/table exceeds {MAX_PARAMETER_ROWS} rows.")
    parameters = {}
    for name, value in rows:
        if not isinstance(name, str) or not name or name != name.strip() or not name.isidentifier():
            raise ValueError("Every hyperparameter name must be a non-empty identifier without surrounding whitespace.")
        if name in parameters:
            raise ValueError(f"Duplicate hyperparameter {name!r}. Include each parameter, including model, exactly once.")
        text = str(value)
        parameters[name] = parse_literal(text)
    if "model" not in parameters or not isinstance(parameters["model"], str):
        raise ValueError("The hyperparameters CSV needs exactly one row with param='model' and the estimator class in value.")
    return parameters


class _LiteralUnpickler(pickle.Unpickler):
    def find_class(self, module, name):
        raise ValueError("Executable objects are not accepted in serialized hyperparameters.")

    def persistent_load(self, pid):
        raise ValueError("Persistent objects are not accepted in serialized hyperparameters.")


def _restore_literal_pickle(encoded: str):
    contents = base64.b64decode(encoded, validate=True)
    # Check opcodes before allocating objects. find_class alone is insufficient:
    # extension-cache opcodes can bypass it, and huge memo indices can allocate
    # excessive memory even in a small pickle. Only primitive-container opcodes
    # produced by the backend's ordinary literal serializer are supported.
    for count, (operation, argument, position) in enumerate(pickletools.genops(contents), 1):
        if operation.name not in _LITERAL_PICKLE_OPS:
            raise ValueError("Executable objects are not accepted in serialized hyperparameters.")
        if count > MAX_LITERAL_NODES * 4:
            raise ValueError("The serialized hyperparameter is too complex.")
        if operation.name in _MEMO_OPS and not 0 <= int(argument) <= MAX_LITERAL_NODES:
            raise ValueError("The serialized hyperparameter has an excessive memo index.")
        if operation.name == "FRAME" and argument > len(contents):
            raise ValueError("Invalid serialized hyperparameter frame.")
        if operation.name == "STOP" and position + 1 != len(contents):
            raise ValueError("Trailing serialized hyperparameter content.")
    payload = io.BytesIO(contents)
    value = _LiteralUnpickler(payload).load()
    if payload.read(1):
        raise ValueError("Trailing serialized hyperparameter content.")
    check_literal(value)
    return value


def install_backend_parameter_guard(backend_utils) -> None:
    """Replace unsafe legacy restoration, preserving tuples and numeric dict keys.

    Backend-generated literal pickles use built-in opcodes. GLOBAL/STACK_GLOBAL
    and persistent references are denied before any callable can be resolved.
    Never patch global pickle.loads, which unrelated scientific libraries use.
    """
    marker = getattr(backend_utils, "_PICKLED_PARAM_KEY", None)
    restore_keys = getattr(backend_utils, "_restore_numeric_keys", None)
    if marker != PICKLED_PARAM_KEY or not callable(restore_keys) or not callable(getattr(backend_utils, "deserialize_model_params", None)):
        raise ValueError("This CheckML release does not support safe public hyperparameters.")

    def deserialize(params):
        if isinstance(params, str):
            if len(params) > PARAMETER_UPLOAD_MB * MB:
                raise ValueError("Serialized hyperparameters exceed the size limit.")
            try:
                params = json.loads(params)
            except json.JSONDecodeError:
                # This old format is a literal dictionary, never an expression.
                params = parse_literal(params, plain_string=False)
        if not isinstance(params, dict):
            check_literal(params)
            return params
        if len(params) > MAX_PARAMETER_ROWS:
            raise ValueError("Too many serialized hyperparameters.")
        restored = {}
        for name, value in params.items():
            if type(value) is dict and set(value) == {marker}:
                encoded = value[marker]
                if not isinstance(encoded, str) or len(encoded) > 262_144:
                    raise ValueError("Invalid or oversized serialized hyperparameter.")
                try:
                    value = _restore_literal_pickle(encoded)
                except (pickle.UnpicklingError, EOFError, TypeError) as exc:
                    raise ValueError("Invalid serialized hyperparameter.") from exc
            else:
                check_literal(value)
                value = restore_keys(value)
            restored[name] = value
        return restored

    backend_utils.deserialize_model_params = deserialize
