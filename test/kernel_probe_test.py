"""Run the exact code the extension sends (built by probe.js) in a real IPython kernel.

uv run --no-project --with ipykernel --with jupyter_client --with numpy --with torch \
    python test/kernel_probe_test.py
"""

import json
import subprocess
import unittest
from pathlib import Path
from queue import Empty

from jupyter_client.blocking.client import BlockingKernelClient
from jupyter_client.manager import KernelManager

ROOT = Path(__file__).resolve().parent.parent
MARK = "\x1ejupyter-var-hover:"

SETUP = """
import numpy as np
import torch

t = torch.tensor([0.3, -0.4])
g = torch.ones(2, requires_grad=True)
n = 5
s = "мир"
lst = [1, 2, 3]
arr = np.zeros((2, 3))
f = lambda: 1
big = list(range(10000))

def fn() -> None:
    pass

class Bad:
    def __repr__(self) -> str:
        raise ValueError("boom")

bad = Bad()

from dataclasses import dataclass

@dataclass
class Corpus:
    train: list[str]

class Broken:
    @property
    def value(self) -> int:
        raise RuntimeError("property failed")

names = Corpus(train=["анна", "борис"])
layer = torch.nn.Linear(2, 1)
broken = Broken()

@dataclass
class Message:
    role: str
    content: str

@dataclass
class Reply:
    id: str
    choices: list[Message]
    usage: dict[str, int]

reply = Reply(
    id="chatcmpl-1",
    choices=[Message(role="assistant", content="Paris.")],
    usage={"prompt_tokens": 23, "completion_tokens": 16},
)
numbers = list(range(40))

class Table:
    def __repr__(self) -> str:
        return "   a  b\\n0  1  2\\n" + "1  " * 40

class Unpaired:
    def __repr__(self) -> str:
        return "Unpaired(" + "x" * 100

table = Table()
unpaired = Unpaired()
"""


def probe_code(name: str) -> str:
    """The code string probe.js builds for `name`."""
    command = ["node", str(ROOT / "probe.js"), str(ROOT / "kernel_probe.py"), name]
    return subprocess.run(command, check=True, capture_output=True, text=True).stdout


def run(client: BlockingKernelClient, code: str, store_history: bool) -> tuple[str, int | None]:
    """Execute `code`; return its stdout and the execution count from the reply."""
    msg_id = client.execute(code, store_history=store_history)
    stdout = ""
    while True:
        try:
            msg = client.get_iopub_msg(timeout=30)
        except Empty as error:
            raise TimeoutError("kernel gave no output") from error
        if msg["parent_header"].get("msg_id") != msg_id:
            continue
        kind = msg["msg_type"]
        if kind == "stream" and msg["content"]["name"] == "stdout":
            stdout += msg["content"]["text"]
        elif kind == "error":
            raise RuntimeError("\n".join(msg["content"]["traceback"]))
        elif kind == "status" and msg["content"]["execution_state"] == "idle":
            break
    reply = client.get_shell_msg(timeout=30)
    return stdout, reply["content"].get("execution_count")


class KernelProbeTest(unittest.TestCase):
    manager: KernelManager
    client: BlockingKernelClient

    @classmethod
    def setUpClass(cls) -> None:
        cls.manager = KernelManager(kernel_name="python3")
        cls.manager.start_kernel()
        cls.client = cls.manager.client()
        cls.client.start_channels()
        cls.client.wait_for_ready(timeout=60)
        run(cls.client, SETUP, store_history=True)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.client.stop_channels()
        cls.manager.shutdown_kernel(now=True)

    def describe(self, name: str) -> dict[str, str] | None:
        stdout, _ = run(self.client, probe_code(name), store_history=False)
        self.assertIn(MARK, stdout)
        return json.loads(stdout.split(MARK, 1)[1].splitlines()[0])

    def test_tensor(self) -> None:
        self.assertEqual(
            self.describe("t"),
            {"type": "Tensor float32 [2] cpu", "repr": "tensor([ 0.3000, -0.4000])"},
        )

    def test_tensor_with_grad(self) -> None:
        info = self.describe("g")
        assert info is not None
        self.assertEqual(info["type"], "Tensor float32 [2] cpu requires_grad")

    def test_plain_values(self) -> None:
        self.assertEqual(self.describe("n"), {"type": "int", "repr": "5"})
        self.assertEqual(self.describe("s"), {"type": "str len 3", "repr": "'мир'"})
        self.assertEqual(self.describe("lst"), {"type": "list len 3", "repr": "[1, 2, 3]"})

    def test_array(self) -> None:
        info = self.describe("arr")
        assert info is not None
        # numpy 2 arrays also have .device ("cpu"), older ones do not
        self.assertTrue(info["type"].startswith("ndarray float64 [2, 3]"), info["type"])

    def test_not_data_and_missing_give_null(self) -> None:
        for name in ["torch", "np", "fn", "f", "Bad", "no_such_name"]:
            with self.subTest(name=name):
                self.assertIsNone(self.describe(name))

    def test_attribute_chains(self) -> None:
        self.assertEqual(
            self.describe("names.train"),
            {"type": "list len 2", "repr": "['анна', 'борис']"},
        )
        self.assertEqual(
            self.describe("t.shape"), {"type": "Size len 1", "repr": "torch.Size([2])"}
        )
        weight = self.describe("layer.weight")
        assert weight is not None
        self.assertEqual(weight["type"], "Parameter float32 [1, 2] cpu requires_grad")
        self.assertEqual(self.describe("g.grad"), {"type": "NoneType", "repr": "None"})

    def test_attribute_chains_without_data_give_null(self) -> None:
        for name in [
            "torch.relu",
            "torch.nn",
            "t.sum",
            "names.no_such",
            "no_such.train",
            "broken.value",
        ]:
            with self.subTest(name=name):
                self.assertIsNone(self.describe(name))

    def test_long_one_line_repr_is_opened_up(self) -> None:
        info = self.describe("reply")
        assert info is not None
        self.assertEqual(
            info["repr"],
            "Reply(\n"
            "    id='chatcmpl-1',\n"
            "    choices=[Message(role='assistant', content='Paris.')],\n"
            "    usage={'prompt_tokens': 23, 'completion_tokens': 16}\n"
            ")",
        )

    def test_plain_values_are_packed(self) -> None:
        info = self.describe("numbers")
        assert info is not None
        self.assertEqual(
            info["repr"],
            "[\n"
            "    0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20,\n"
            "    21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32, 33, 34, 35, 36, 37, 38, 39\n"
            "]",
        )

    def test_reprs_on_several_lines_or_unpaired_stay(self) -> None:
        for name, text in [
            ("table", "   a  b\n0  1  2\n" + "1  " * 40),
            ("unpaired", "Unpaired(" + "x" * 100),
        ]:
            with self.subTest(name=name):
                info = self.describe(name)
                assert info is not None
                self.assertEqual(info["repr"], text)

    def test_long_repr_is_cut(self) -> None:
        info = self.describe("big")
        assert info is not None
        self.assertLessEqual(len(info["repr"]), 4002)
        self.assertTrue(info["repr"].startswith("[\n    0, 1, 2, 3,"), info["repr"][:40])
        self.assertTrue(info["repr"].endswith(",\n…"), info["repr"][-40:])

    def test_broken_repr(self) -> None:
        self.assertEqual(
            self.describe("bad"),
            {"type": "Bad", "repr": "repr failed: ValueError('boom')"},
        )

    def test_namespace_and_count_untouched(self) -> None:
        _, before = run(self.client, "pass", store_history=True)
        self.describe("t")
        self.describe("no_such_name")
        helpers = [
            "MARK",
            "MAX_REPR",
            "MAX_LAYOUT",
            "WIDTH",
            "INDENT",
            "PAIRS",
            "Group",
            "Item",
            "string_end",
            "close_group",
            "parse",
            "layout_group",
            "layout_item",
            "pretty",
            "MISSING",
            "NOT_DATA",
            "SIZED",
            "NAME",
            "describe",
            "render",
            "resolve",
            "main",
            "json",
        ]
        check = f"print(sorted(set({helpers!r}) & set(get_ipython().user_ns)))"
        leaked, after = run(self.client, check, store_history=True)
        self.assertEqual(leaked.strip(), "[]")
        assert before is not None
        self.assertEqual(after, before + 1)


if __name__ == "__main__":
    unittest.main()
