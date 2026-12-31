# flint_js_bytecode

The bytecode that flint's JavaScript compiler emits and its interpreter runs: a stack machine's operations, and the units of code that hold
them.

It is a part of [flint](https://github.com/jowharshamshiri/flint), a headless web browser engine, made for that program alone: its interface can change with every
version of flint.

```sh
rack add flint_js_bytecode
```

`flint_js_compiler` makes a unit and `flint_js` runs it:

```rattle
use flint_js_bytecode::Unit;

/// How many operations a script has, with the functions in it.
fn operations(unit: &Unit) -> usize {
    unit.codes.iter().fold(0, |sum: usize, code| sum.saturating_add(code.ops.len()))
}
```

The reference of `Op` says what each operation does to the stack.

## Proof

The crate is `#![total]`: every function ends, never panics and stays in bounds, for all input. `specs/Allows.antt` limits it to allocating memory: it
makes no system call.

## Licence

Apache-2.0.
