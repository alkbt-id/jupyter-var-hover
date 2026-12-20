"""Describe one variable of the notebook's namespace, or an attribute chain like `names.train`, for the hover.

The extension runs this source as `exec(source, {"NAME": name})` in the notebook's IPython kernel, so the helpers
below live in a throwaway dict and never touch the user's namespace. It prints one line: a marker, then JSON with
the type line and the repr, or `null` when there is nothing worth showing.

A long one-line repr, like that of an API response object, is opened up by its brackets into indented lines.
"""

import json
from types import BuiltinFunctionType, FunctionType, MethodType, ModuleType

from IPython import get_ipython

MARK = "\x1ejupyter-var-hover:"
MAX_REPR = 4000
MISSING = object()
NOT_DATA = (ModuleType, type, FunctionType, BuiltinFunctionType, MethodType)
SIZED = (str, bytes, list, tuple, dict, set, frozenset)

WIDTH = 80
INDENT = 4
MAX_LAYOUT = 100_000  # longer reprs are only cut: laying them out would hold up the hover
PAIRS = {"(": ")", "[": "]", "{": "}"}


class Group:
    """A bracketed part of a repr: the bracket, its comma-separated items, and whether a comma ends them, as in `(1,)`."""

    def __init__(self, opener: str) -> None:
        self.open = opener
        self.close = PAIRS[opener]
        self.items: list[Item] = []
        self.trailing_comma = False
        self.flat_text: str | None = None

    def flat(self) -> str:
        """The group on one line."""
        if self.flat_text is None:
            inner = ", ".join(item.flat() for item in self.items)
            self.flat_text = self.open + inner + ("," if self.trailing_comma else "") + self.close
        return self.flat_text


class Item:
    """One comma-separated piece of a group: text and groups in a row, like `usage=CompletionUsage(...)`.

    `keyed` means an `=` or `:` outside strings, here or in a nested group: keyword arguments and dict entries go one
    to a line, plain values like numbers and short tuples are packed several to a line.
    """

    def __init__(self) -> None:
        self.parts: list[str | Group] = []
        self.keyed = False

    def flat(self) -> str:
        """The item on one line."""
        return "".join(part if isinstance(part, str) else part.flat() for part in self.parts)

    def add_text(self, chars: list[str]) -> None:
        """Move the collected characters into the item as text, without the spaces after a comma."""
        text = "".join(chars)
        chars.clear()
        if not self.parts:
            text = text.lstrip()
        if text:
            self.parts.append(text)

    def strip_end(self) -> None:
        """Drop the spaces before the comma or bracket that ends the item."""
        if self.parts and isinstance(self.parts[-1], str):
            self.parts[-1] = self.parts[-1].rstrip()
            if not self.parts[-1]:
                self.parts.pop()


def string_end(text: str, start: int) -> int | None:
    """Index just past the string literal that opens at `start`, or None if it never closes."""
    quote = text[start]
    at = start + 1
    while at < len(text):
        if text[at] == "\\":
            at += 2
        elif text[at] == quote:
            return at + 1
        else:
            at += 1
    return None


def close_group(group: Group, item: Item) -> None:
    """Finish the group's last item: an empty one is no item, after a comma it means a trailing comma."""
    item.strip_end()
    if not item.parts:
        group.items.pop()
        group.trailing_comma = bool(group.items)


def parse(text: str) -> Item | None:
    """Split a one-line repr into text and bracket groups, or None when its brackets or quotes do not pair up."""
    root = item = Item()
    stack: list[tuple[Group, Item]] = []  # each open group with the item it sits in
    chars: list[str] = []
    at = 0
    while at < len(text):
        char = text[at]
        if char in "'\"":
            end = string_end(text, at)
            if end is None:
                return None
            chars.append(text[at:end])
            at = end
            continue
        if char in PAIRS:
            item.add_text(chars)
            group = Group(char)
            item.parts.append(group)
            stack.append((group, item))
            item = Item()
            group.items.append(item)
        elif char in ")]}":
            if not stack or char != stack[-1][0].close:
                return None
            item.add_text(chars)
            group, outer = stack.pop()
            close_group(group, item)
            item = outer
        elif char == "," and stack:
            item.add_text(chars)
            item.strip_end()
            item = Item()
            stack[-1][0].items.append(item)
        else:
            if char in "=:":
                item.keyed = True
                for _, outer in stack:
                    outer.keyed = True
            chars.append(char)
        at += 1
    if stack:
        return None
    item.add_text(chars)
    item.strip_end()
    return root


def layout_group(group: Group, column: int, indent: int, tail: int) -> str:
    """The group starting at `column`: on one line if it fits in WIDTH with `tail` characters after it, otherwise
    opened up with its items one level deeper than `indent`."""
    flat = group.flat()
    if not group.items or column + len(flat) + tail <= WIDTH:
        return flat
    inner = indent + INDENT
    last = len(group.items) - 1
    commas = ["," if k < last or group.trailing_comma else "" for k in range(len(group.items))]
    packed = all(not item.keyed and inner + len(item.flat()) < WIDTH for item in group.items)
    if packed:
        lines = [""]
        for item, comma in zip(group.items, commas):
            piece = item.flat() + comma
            if lines[-1] and inner + len(lines[-1]) + 1 + len(piece) > WIDTH:
                lines.append(piece)
            else:
                lines[-1] = f"{lines[-1]} {piece}" if lines[-1] else piece
    else:
        lines = [
            layout_item(item, inner, len(comma)) + comma for item, comma in zip(group.items, commas)
        ]
    body = "\n".join(" " * inner + line for line in lines)
    return f"{group.open}\n{body}\n{' ' * indent}{group.close}"


def layout_item(item: Item, indent: int, tail: int) -> str:
    """The item starting a line at column `indent`, with `tail` characters after it on its last line."""
    flats = [part if isinstance(part, str) else part.flat() for part in item.parts]
    out = []
    column = indent
    for k, part in enumerate(item.parts):
        if isinstance(part, str):
            text = part
        else:
            text = layout_group(part, column, indent, sum(map(len, flats[k + 1 :])) + tail)
        out.append(text)
        newline = text.rfind("\n")
        column = column + len(text) if newline == -1 else len(text) - newline - 1
    return "".join(out)


def pretty(text: str) -> str:
    """A long one-line repr opened up by its brackets; reprs that are short, already on several lines (tables,
    arrays) or do not pair up stay as they are."""
    if len(text) <= WIDTH or len(text) > MAX_LAYOUT or "\n" in text:
        return text
    try:
        root = parse(text)
        return text if root is None else layout_item(root, 0, 0)
    except RecursionError:  # brackets nested too deep to lay out
        return text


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
    """The value's repr, laid out by `pretty` and cut to MAX_REPR characters, at the end of a line where it can."""
    text = pretty(repr(value))
    if len(text) > MAX_REPR:
        cut = text.rfind("\n", 0, MAX_REPR)
        text = text[: cut if cut > 0 else MAX_REPR] + "\n…"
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
