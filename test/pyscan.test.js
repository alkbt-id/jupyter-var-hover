const test = require("node:test");
const assert = require("node:assert/strict");
const { hoverTarget } = require("../pyscan");

const WORD_CHAR = /[\p{L}\p{N}_]/u;

/**
 * Hover the `occurrence`-th whole-word appearance of `word` in `source` (its first character)
 * and return the found name. A `word` ending in a non-word character, like "relu(", matches as is.
 * @param {string} source
 * @param {string} word
 * @param {number} [occurrence]
 */
function hover(source, word, occurrence = 1) {
  let at = -1;
  for (let n = 0; n < occurrence; ) {
    at = source.indexOf(word, at + 1);
    assert.notEqual(at, -1, `"${word}" #${occurrence} is not in the source`);
    const before = source[at - 1] ?? " ";
    const after = source[at + word.length] ?? " ";
    const lastIsWord = WORD_CHAR.test(word[word.length - 1]);
    if (!WORD_CHAR.test(before) && !(lastIsWord && WORD_CHAR.test(after))) n++;
  }
  return hoverTarget(source, at)?.name ?? null;
}

test("assignment targets and plain uses are variables", () => {
  const cell = "o_sum = o_products.sum()\no_score = o_sum + neuron_bias";
  assert.equal(hover(cell, "o_sum"), "o_sum");
  assert.equal(hover(cell, "o_products"), "o_products");
  assert.equal(hover(cell, "o_sum", 2), "o_sum");
  assert.equal(hover(cell, "neuron_bias"), "neuron_bias");
});

test("hovering the middle of a name finds the whole name", () => {
  const cell = "neuron_weight = 1";
  assert.equal(hoverTarget(cell, 5)?.name, "neuron_weight");
});

test("attributes give the whole chain from the variable", () => {
  const cell = "count = len(names.train)\nw = model.layer.weight.grad";
  assert.equal(hover(cell, "names"), "names");
  assert.equal(hover(cell, "train"), "names.train");
  assert.equal(hover(cell, "layer"), "model.layer");
  assert.equal(hover(cell, "grad"), "model.layer.weight.grad");
  const target = hoverTarget(cell, cell.indexOf("train"));
  assert.deepEqual(target, { name: "names.train", start: cell.indexOf("names"), end: cell.indexOf(")") });
});

test("chains after a call, an index, a string or a space are skipped", () => {
  assert.equal(hover("x = f(a).train", "train"), null);
  assert.equal(hover("x = rows[0].train", "train"), null);
  assert.equal(hover('x = "a b".upper', "upper"), null);
  assert.equal(hover("x = names . train", "train"), null);
  assert.equal(hover("x = None.train", "train"), null);
});

test("attributes keep the old rules for the rest of the line", () => {
  const cell = "relu_curve = torch.relu(input=relu_grid)\nx = torch.float32";
  assert.equal(hover(cell, "torch"), "torch");
  assert.equal(hover(cell, "relu("), "torch.relu");
  assert.equal(hover(cell, "float32"), "torch.float32");
  assert.equal(hover(cell, "relu_grid"), "relu_grid");
});

test("keyword arguments are skipped, also in calls over several lines", () => {
  const one = 'grid = torch.linspace(start=-1.0, end=1.0, steps=201, device="mps")';
  assert.equal(hover(one, "start"), null);
  assert.equal(hover(one, "steps"), null);
  assert.equal(hover(one, "grid"), "grid");
  const many = "grid = torch.linspace(\n    start=-1.0,\n    end=size,\n)";
  assert.equal(hover(many, "start"), null);
  assert.equal(hover(many, "size"), "size");
});

test("comparisons inside calls are not keyword arguments", () => {
  assert.equal(hover("print(x == y)", "x"), "x");
  assert.equal(hover("print(x <= y)", "x"), "x");
});

test("strings and comments are skipped", () => {
  const cell = "device = \"mps\"  # mps is the Apple GPU\nlabel = 'a\\'b mps'\nmps = 1";
  assert.equal(hover(cell, "mps"), null);
  assert.equal(hover(cell, "mps", 2), null);
  assert.equal(hover(cell, "mps", 3), null);
  assert.equal(hover(cell, "mps", 4), "mps");
  const triple = 's = """x\nmore x"""\nx = 2';
  assert.equal(hover(triple, "x"), null);
  assert.equal(hover(triple, "x", 2), null);
  assert.equal(hover(triple, "x", 3), "x");
});

test("f-string fields are code, the rest of the f-string is text", () => {
  const cell = 'print(f"Сумма: {o_sum.item():.1f}; c bias: {o_score.item():.1f}")';
  assert.equal(hover(cell, "Сумма"), null);
  assert.equal(hover(cell, "o_sum"), "o_sum");
  assert.equal(hover(cell, "item"), "o_sum.item"); // a method: the kernel probe gives no hover for it
  assert.equal(hover(cell, "bias"), null);
  assert.equal(hover(cell, "o_score"), "o_score");
  assert.equal(hover('print(f"{x=}")', "x"), "x");
  assert.equal(hover('s = f"{{x}}"', "x"), null);
  assert.equal(hover('s = f"{x:{width}}" + tail', "width"), "width");
  assert.equal(hover('s = f"{x:{width}}" + tail', "tail"), "tail");
});

test("string prefixes, keywords and numbers are not variables", () => {
  assert.equal(hover('s = f"text"', "f"), null);
  assert.equal(hover("s = rb'text'", "rb"), null);
  assert.equal(hover("for i in range(3): pass", "for"), null);
  assert.equal(hover("for i in range(3): pass", "in"), null);
  assert.equal(hover("for i in range(3): pass", "i"), "i");
  assert.equal(hoverTarget("lr = 1e5", "lr = 1e5".indexOf("e5")), null);
  assert.equal(hover("match = 1", "match"), "match");
});

test("non-ASCII names are variables", () => {
  assert.equal(hover("вес = 0.3", "вес"), "вес");
});

test("names inside def and class are skipped, code after them is not", () => {
  const cell = "def relu(x):\n    return max(0.0, x)\n\ny = relu(x)";
  assert.equal(hover(cell, "x"), null);
  assert.equal(hover(cell, "x", 2), null);
  assert.equal(hover(cell, "relu", 1), null);
  assert.equal(hover(cell, "relu", 2), "relu");
  assert.equal(hover(cell, "x", 3), "x");
  const nested = "class A:\n    def f(self):\n        # note\n\n        return z\nz = 2";
  assert.equal(hover(nested, "z"), null);
  assert.equal(hover(nested, "z", 2), "z");
});

test("indented code outside definitions is still global", () => {
  assert.equal(hover("if ready:\n    total = 1", "total"), "total");
  assert.equal(hover("res = foo(\n    arg,\n)", "arg"), "arg");
});

test("positions off a name give nothing", () => {
  assert.equal(hoverTarget("x = 1", 1), null);
  assert.equal(hoverTarget("x = 1", 99), null);
  assert.equal(hoverTarget("", 0), null);
});
