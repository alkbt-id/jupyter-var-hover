const test = require("node:test");
const assert = require("node:assert/strict");
const { probeCode, parseProbeOutput } = require("../probe");

const MARK = "\x1ejupyter-var-hover:";

test("probe code passes the source and the name as Python string literals", () => {
  assert.equal(probeCode('print("a\\nb")\n', "вес"), 'exec("print(\\"a\\\\nb\\")\\n", {"NAME": "вес"})');
});

test("the marked line is parsed, other output is ignored", () => {
  const info = { type: "int", repr: "5" };
  assert.deepEqual(parseProbeOutput(`noise\n${MARK}${JSON.stringify(info)}\n`), info);
});

test("no mark, null, broken or incomplete JSON give null", () => {
  assert.equal(parseProbeOutput("plain output"), null);
  assert.equal(parseProbeOutput(`${MARK}null\n`), null);
  assert.equal(parseProbeOutput(`${MARK}{broken\n`), null);
  assert.equal(parseProbeOutput(`${MARK}{"type": "int"}\n`), null);
});
