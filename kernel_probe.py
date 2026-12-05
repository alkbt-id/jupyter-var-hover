"""Describe one variable of the notebook's namespace, or an attribute chain like `names.train`, for the hover.

The extension runs this source as `exec(source, {"NAME": name})` in the notebook's IPython kernel, so the helpers
below live in a throwaway dict and never touch the user's namespace. It prints one line: a marker, then JSON with
the type line and the repr, or `null` when there is nothing worth showing.
"""

import json
from types import BuiltinFunctionType, FunctionType, MethodType, ModuleType

from IPython import get_ipython

MARK = "\x1ejupyter-var-hover:"
MAX_REPR = 4000
MISSING = object()
NOT_DATA = (ModuleType, type, FunctionType, BuiltinFunctionType, MethodType)
SIZED = (str, bytes, list, tuple, dict, set, frozenset)


def describe(value: object) -> str:
    """Type line: class name, then dtype, shape, device and length where the value has them."""
    type_name = type(value).__name__
    parts = [type_name]
    dtype = getattr(value, "dtype", None)
    if dtype is not None and str(dtype) != type_name:
        parts.append(str(dtype).removeprefix("torch."))
    shape = getattr(value, "shape", None)
    if shape is not None:
        try:
            parts.append(str(list(shape)))
        except TypeError:
            pass
    device = getattr(value, "device", None)
    if device is not None:
        parts.append(str(device))
    if getattr(value, "requires_grad", False) is True:
        parts.append("requires_grad")
    if isinstance(value, SIZED):
        parts.append(f"len {len(value)}")
    return " ".join(parts)


def render(value: object) -> str:
    """The value's repr, cut to MAX_REPR characters."""
    text = repr(value)
    if len(text) > MAX_REPR:
        text = text[:MAX_REPR] + "\n…"
    return text


def resolve(name: str) -> object:
    """The value of a variable or of an attribute chain like `names.train`, or MISSING.

    Attributes are read with plain `getattr`, as a debugger hover does: a property or `__getattr__` runs its code.
    """
    shell = get_ipython()
    namespace = shell.user_ns if shell is not None else {}
    root, *attributes = name.split(".")
    value = namespace.get(root, MISSING)
    for attribute in attributes:
        if value is MISSING:
            break
        try:
            value = getattr(value, attribute)
        except Exception:  # noqa: BLE001 — a missing attribute or a failing property: nothing to show
            value = MISSING
    return value


def main(name: str) -> None:
    """Print the marked JSON line for `name`."""
    value = resolve(name)
    if value is MISSING or isinstance(value, NOT_DATA):
        print(MARK + "null")
        return
    try:
        info = {"type": describe(value), "repr": render(value)}
    except Exception as error:  # noqa: BLE001 — any user __repr__ may fail; the hover shows why
        info = {"type": type(value).__name__, "repr": f"repr failed: {error!r}"}
    print(MARK + json.dumps(info, ensure_ascii=False))


main(globals()["NAME"])
