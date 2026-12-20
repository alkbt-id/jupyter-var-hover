# Jupyter Var Hover

Hover a variable in a Jupyter notebook cell in VS Code to see its current value from the running kernel.

```
neuron_weight · Tensor float32 [2] mps:0
tensor([ 0.3000, -0.4000], device='mps:0')
```

- First line: the type, then dtype, shape, device, `requires_grad` or length where the value has them.
- Below: the value's `repr`, cut at 4000 characters. A one-line `repr` longer than 80 characters, like that of an
  API response object, is opened up by its brackets: keyword arguments and dict entries one to a line, plain values
  like numbers packed several to a line, and a part that fits in a line stays on one line:

  ```
  resp · ChatCompletion
  ChatCompletion(
      id='chatcmpl-ExCEVhPV9oJHY2OeuNoURt2KYe0Qc',
      choices=[
          Choice(
              finish_reason='stop',
              ...
  ```

  A `repr` already on several lines (pandas tables, numpy arrays, tensors) or whose brackets or quotes do not pair
  up is shown as it is.
- The value is read through the Jupyter extension's kernel API. It does not change the execution count or the
  history, and it adds nothing to the notebook's variables.

## What it shows and what it does not

- The value **now**, after the last run, not the value at that line. If a later line reassigns the variable,
  hovering an earlier line shows the new value.
- Names of the notebook's global variables and attribute chains from them: hovering `train` in `names.train`
  shows `names.train`. An attribute is read with plain `getattr`, as a debugger hover does, so a `@property` or
  `__getattr__` runs its code.
- No hover on chains after a call or an index (`f(x).a`, `a[0].b`), keyword arguments (`f(start=1)`), strings,
  comments, or names inside `def`/`class` (those are parameters and locals).
- Modules, classes, functions and methods get no hover (`torch.relu`, `t.sum`).
- Nothing while the kernel is busy: the request would wait behind the running cell.
- On the first hover Jupyter asks whether this extension may use the kernels. Change it later with
  **Jupyter: Manage Access To Jupyter Kernels**.

## Install

```
./install
```

Packs the extension with `vsce` and installs it into VS Code (`code`) and Cursor (`cursor`), whichever of them
is on the `PATH`. Needs the Jupyter extension.

## Tests

```
npm test
uv run --no-project --with ipykernel --with jupyter_client --with numpy --with torch \
    python test/kernel_probe_test.py
```

The first finds the hovered name in Python source; the second runs the exact probe code in a real IPython kernel.
