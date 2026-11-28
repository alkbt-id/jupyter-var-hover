// Jupyter Var Hover: hover a variable name in a Jupyter notebook cell to see its current value from the kernel.
//
// The name under the cursor is found by pyscan.js. The value comes from the notebook's running kernel through the
// Jupyter extension's public API (kernels.getKernel → executeCode), which does not touch the execution count or
// history; kernel_probe.py runs inside a throwaway dict, so the user's namespace stays as it was.

const vscode = require("vscode");
const fs = require("fs");
const path = require("path");
const { hoverTarget } = require("./pyscan");
const { probeCode, parseProbeOutput } = require("./probe");

const JUPYTER = "ms-toolsai.jupyter";
const SELECTOR = { notebookType: "jupyter-notebook", language: "python" };
const TIMEOUT_MS = 3000;

const decoder = new TextDecoder();
let probeSource = "";

/** @param {vscode.ExtensionContext} context */
function activate(context) {
  probeSource = fs.readFileSync(path.join(context.extensionPath, "kernel_probe.py"), "utf-8");
  context.subscriptions.push(vscode.languages.registerHoverProvider(SELECTOR, { provideHover }));
}

/**
 * @param {vscode.TextDocument} document a notebook cell
 * @param {vscode.Position} position
 * @returns {Promise<vscode.Hover | undefined>}
 */
async function provideHover(document, position) {
  const text = document.getText();
  const target = hoverTarget(text, document.offsetAt(position));
  if (!target) return undefined;

  const notebook = vscode.workspace.notebookDocuments.find((nb) =>
    nb.getCells().some((cell) => cell.document === document),
  );
  if (!notebook) return undefined;

  const kernel = await kernelFor(notebook.uri);
  // A busy kernel would queue the request behind the running cell; we only ask an idle one.
  if (!kernel || kernel.language !== "python" || kernel.status !== "idle") return undefined;

  const info = await withTimeout(probe(kernel, target.name), TIMEOUT_MS);
  if (!info) return undefined;

  const range = new vscode.Range(document.positionAt(target.start), document.positionAt(target.end));
  return new vscode.Hover(hoverText(target.name, info), range);
}

/**
 * The started kernel of the notebook, or undefined (not started yet, Jupyter missing, access denied).
 * @param {vscode.Uri} uri
 */
async function kernelFor(uri) {
  const jupyter = vscode.extensions.getExtension(JUPYTER);
  if (!jupyter) return undefined;
  try {
    const api = jupyter.isActive ? jupyter.exports : await jupyter.activate();
    return await api.kernels.getKernel(uri);
  } catch {
    return undefined;
  }
}

/**
 * Run kernel_probe.py for `name` and parse its marked JSON line.
 * @param {{executeCode(code: string, token: vscode.CancellationToken): AsyncIterable<{items: {mime: string, data: Uint8Array}[]}>}} kernel
 * @param {string} name
 * @returns {Promise<{type: string, repr: string} | null>}
 */
async function probe(kernel, name) {
  // Never cancelled on purpose: cancelling an API execution may interrupt the kernel, and with it the user's cell.
  const neverCancelled = new vscode.CancellationTokenSource();
  let output = "";
  try {
    for await (const chunk of kernel.executeCode(probeCode(probeSource, name), neverCancelled.token)) {
      for (const item of chunk.items) output += decoder.decode(item.data);
    }
  } catch {
    return null; // access denied or the kernel went away
  } finally {
    neverCancelled.dispose();
  }
  return parseProbeOutput(output);
}

/**
 * @template T
 * @param {Promise<T>} promise
 * @param {number} ms
 * @returns {Promise<T | null>}
 */
function withTimeout(promise, ms) {
  let timer;
  const timeout = new Promise((resolve) => {
    timer = setTimeout(() => resolve(null), ms);
  });
  return Promise.race([promise, timeout]).finally(() => clearTimeout(timer));
}

/**
 * Name and type line, then the repr as a code block.
 * @param {string} name
 * @param {{type: string, repr: string}} info
 */
function hoverText(name, info) {
  const markdown = new vscode.MarkdownString();
  markdown.appendMarkdown("**");
  markdown.appendText(name);
  markdown.appendMarkdown("** · ");
  markdown.appendText(info.type);
  markdown.appendCodeblock(info.repr, "python");
  return markdown;
}

function deactivate() {}

module.exports = { activate, deactivate };
