# flint_js_compiler

The bytecode compiler of flint's JavaScript engine: a script, module or function that the can `diamondback` has parsed becomes a unit of
`flint_js_bytecode`.

It is a part of [flint](https://github.com/jowharshamshiri/flint), a headless web browser engine, made for that program alone: its interface can change with every
version of flint.

```sh
rack add flint_js_compiler
```

With `diamondback` and `flint_js_bytecode` beside it:

```rattle
use diamondback::parse_script;
use flint_js_bytecode::Unit;
use flint_js_compiler::{Goal, compile};

/// The bytecode of a script; none if it is not valid.
fn compiled(source: &[u8]) -> Option<Unit> {
    let tree = parse_script(source).ok()?;
    compile(source, &tree, Goal::Script, false).ok()
}
```

The first page of the crate's reference says what each module holds.

## Proof

The crate is `#![total]`: every function ends, never panics and stays in bounds, for all input. `specs/Allows.antt` limits it to allocating memory: it
makes no system call.

## Licence

Apache-2.0.
