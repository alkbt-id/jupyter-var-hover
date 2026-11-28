// The Python code sent to the kernel for one variable, and how its output is read back.
// Kept apart from extension.js so the kernel test (test/kernel_probe_test.py) runs exactly this code.

const MARK = "\x1ejupyter-var-hover:";

/**
 * `exec` keeps kernel_probe.py's helpers in a throwaway dict instead of the user's namespace.
 * JSON string literals are valid Python string literals.
 * @param {string} source text of kernel_probe.py
 * @param {string} name variable to describe
 * @returns {string}
 */
function probeCode(source, name) {
  return `exec(${JSON.stringify(source)}, {"NAME": ${JSON.stringify(name)}})`;
}

/**
 * The description printed by kernel_probe.py, or null when it printed none or `null`.
 * @param {string} output everything the execution printed
 * @returns {{type: string, repr: string} | null}
 */
function parseProbeOutput(output) {
  const at = output.indexOf(MARK);
  if (at === -1) return null;
  try {
    const info = JSON.parse(output.slice(at + MARK.length).split("\n")[0]);
    return info && typeof info.type === "string" && typeof info.repr === "string" ? info : null;
  } catch {
    return null;
  }
}

module.exports = { probeCode, parseProbeOutput };

if (require.main === module) {
  // node probe.js <kernel_probe.py> <name>: print the code, for the kernel test.
  const fs = require("fs");
  process.stdout.write(probeCode(fs.readFileSync(process.argv[2], "utf-8"), process.argv[3]));
}
