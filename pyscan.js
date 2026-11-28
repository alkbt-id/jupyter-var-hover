// Find the variable name under the cursor in a Python cell, or decide there is none worth asking the kernel about.
// Pure string code, no VS Code API, so it is tested with node directly (test/pyscan.test.js).

const ID_START = /[\p{L}\p{Nl}_]/u;
const ID_CHAR = /[\p{L}\p{Nl}\p{N}\p{Mn}\p{Mc}\p{Pc}_]/u;
const STRING_PREFIX = /^(?:[rRbBuUfFtT]|[rR][bBfFtT]|[bBfFtT][rR])$/;
const INTERPOLATED = /[fFtT]/;
const KEYWORD_ARGUMENT = /^[ \t]*=(?!=)/;
const DEFINITION = /^\s*(?:async\s+)?(?:def|class)\b/;

// prettier-ignore
const KEYWORDS = new Set([
  "False", "None", "True", "and", "as", "assert", "async", "await", "break", "class", "continue", "def", "del",
  "elif", "else", "except", "finally", "for", "from", "global", "if", "import", "in", "is", "lambda", "nonlocal",
  "not", "or", "pass", "raise", "return", "try", "while", "with", "yield",
]); // soft keywords (match, case, type) stay: they are common variable names

/**
 * Where `offset` falls in Python source: plain code, a string or a comment, and how many brackets are open.
 * Inside an f-string (or t-string) replacement field `{...}` the text is code again.
 * @param {string} text
 * @param {number} offset
 * @returns {{kind: "code" | "string" | "comment", depth: number}}
 */
function lexicalContext(text, offset) {
  const stack = [{ kind: "code", depth: 0, field: false }];
  let i = 0;
  while (i < offset) {
    const top = stack[stack.length - 1];
    const ch = text[i];

    if (top.kind === "string") {
      if (ch === "\\") {
        i += 2;
      } else if (text.startsWith(top.quote, i)) {
        stack.pop();
        i += top.quote.length;
      } else if (ch === "\n" && top.quote.length === 1) {
        stack.pop(); // unterminated one-line string: Python would reject it, we just leave it
        i += 1;
      } else if (top.interpolated && ch === "{") {
        if (text[i + 1] === "{") {
          i += 2; // `{{` is a literal brace
        } else {
          stack.push({ kind: "code", depth: 0, field: true });
          i += 1;
        }
      } else {
        i += 1;
      }
      continue;
    }

    if (ch === "#") {
      const lineEnd = text.indexOf("\n", i);
      if (lineEnd === -1 || lineEnd >= offset) return { kind: "comment", depth: top.depth };
      i = lineEnd;
    } else if (ch === '"' || ch === "'") {
      i = openString(stack, text, i, "");
    } else if (ID_START.test(ch)) {
      let end = i + 1;
      while (end < text.length && ID_CHAR.test(text[end])) end++;
      const isPrefix = STRING_PREFIX.test(text.slice(i, end)) && (text[end] === '"' || text[end] === "'");
      i = isPrefix && end < offset ? openString(stack, text, end, text.slice(i, end)) : end;
    } else {
      if (ch === "(" || ch === "[" || ch === "{") {
        top.depth++;
      } else if (ch === ")" || ch === "]" || ch === "}") {
        if (top.depth > 0) top.depth--;
        else if (top.field && ch === "}") stack.pop();
      }
      i += 1;
    }
  }
  const top = stack[stack.length - 1];
  return top.kind === "string" ? { kind: "string", depth: 0 } : { kind: "code", depth: top.depth };
}

/**
 * Push a string frame for the quote at `i` and return the index just after the opening quote.
 * @param {Array<object>} stack
 * @param {string} text
 * @param {number} i
 * @param {string} prefix
 * @returns {number}
 */
function openString(stack, text, i, prefix) {
  const single = text[i];
  const quote = text.startsWith(single.repeat(3), i) ? single.repeat(3) : single;
  stack.push({ kind: "string", quote, interpolated: INTERPOLATED.test(prefix) });
  return i + quote.length;
}

/**
 * True when the line holding `offset` is a `def`/`class` header or lies in the body of one.
 * There names are parameters, locals or class attributes, not the notebook's global variables.
 * @param {string} text
 * @param {number} offset
 * @returns {boolean}
 */
function insideDefinition(text, offset) {
  const lineStart = text.lastIndexOf("\n", offset - 1) + 1;
  const lineEnd = text.indexOf("\n", offset);
  const line = text.slice(lineStart, lineEnd === -1 ? text.length : lineEnd);
  if (DEFINITION.test(line)) return true;

  let indent = line.length - line.trimStart().length;
  let start = lineStart;
  while (indent > 0 && start > 0) {
    const end = start - 1;
    start = text.lastIndexOf("\n", end - 1) + 1;
    const above = text.slice(start, end);
    const trimmed = above.trimStart();
    if (trimmed === "" || trimmed.startsWith("#")) continue;
    const aboveIndent = above.length - trimmed.length;
    if (aboveIndent < indent) {
      if (DEFINITION.test(above)) return true;
      indent = aboveIndent;
    }
  }
  return false;
}

/**
 * The global variable name at `offset`, or null when the cursor is not on one:
 * keywords, numbers, attributes (`torch.relu` → `relu`), keyword arguments (`f(start=1)`),
 * strings, comments and names inside function or class definitions are skipped.
 * @param {string} text cell source
 * @param {number} offset position of the hovered character
 * @returns {{name: string, start: number, end: number} | null}
 */
function hoverTarget(text, offset) {
  if (offset < 0 || offset >= text.length || !ID_CHAR.test(text[offset])) return null;

  let start = offset;
  while (start > 0 && ID_CHAR.test(text[start - 1])) start--;
  let end = offset + 1;
  while (end < text.length && ID_CHAR.test(text[end])) end++;
  const name = text.slice(start, end);

  if (!ID_START.test(name[0]) || KEYWORDS.has(name)) return null;
  if (text[start - 1] === ".") return null;
  if (STRING_PREFIX.test(name) && (text[end] === '"' || text[end] === "'")) return null;

  const context = lexicalContext(text, start);
  if (context.kind !== "code") return null;
  if (context.depth > 0 && KEYWORD_ARGUMENT.test(text.slice(end))) return null;
  if (insideDefinition(text, start)) return null;

  return { name, start, end };
}

module.exports = { hoverTarget, lexicalContext, insideDefinition };
