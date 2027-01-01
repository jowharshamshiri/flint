# flint_js

flint's JavaScript engine: ECMAScript 2026 by a bytecode interpreter, with its values, its heap and collector, its modules and its built-in
library, within limits of steps, depth and memory that its program sets.

It is a part of [flint](https://github.com/jowharshamshiri/flint), a headless web browser engine, made for that program alone: its interface can change with every
version of flint.

```sh
rack add flint_js
```

A program gives the engine a clock and its own functions by the trait `Host`, and makes an agent with `Agent::new(host)`:

```rattle
use flint_js::agent::{Agent, Completion, Host};
use flint_js::value::Value;

/// Runs a script, and gives the value of its last statement.
fn run<H: Host>(agent: &mut Agent<H>, source: &[u8]) -> Completion<Value> {
    let unit = agent.parse_script(source)?;
    agent.evaluate_script(unit)
}
```

## Layout

| Module | What it holds |
|---|---|
| `agent`, `realm` | the engine's state, its limits and frames; the intrinsics and the errors the engine throws |
| `run`, `calls`, `call`, `suspend` | the interpreter loop, calls and constructs, generators, async functions and promise jobs |
| `access`, `ordinary`, `proxy`, `module` | the internal methods of objects: ordinary, arrays, String objects, module namespaces, proxies; typed arrays' are in `builtins::typed_array` |
| `bindings`, `declarations`, `env` | environments and name resolution |
| `script`, `module` | parsing and running scripts, eval, dynamic functions and modules |
| `builtins` | the built-in library, one module per family |
| `testing`, `*_tests` | the end-to-end tests and what they share |

## The built-in library

Each family of builtins is a module of `src/builtins/`:

- an enum of its functions (`ObjectFn`), which `Builtin` in `src/builtin.rt` wraps (`Builtin::Object(ObjectFn)`),
  with `is_constructor(f)` saying which of them have [[Construct]];
- `install_<family>(&mut self)`, which `Agent::make_realm` (`src/realm.rt`) calls after the base intrinsics, and
  which makes the family's constructor, prototype methods and accessors with the helpers of `src/builtins.rt`
  (`install_constructor`, `method`, `install_accessor`, `install_symbol_method`, `install_global`);
- `call_<family>(&mut self, f, function, this, arguments, new_target, budget)`, which `call_builtin` dispatches to.

A builtin that keeps state between calls holds it in its captured values (`builtin_function(builtin, &captured,
...)`, read with `captured` and written with `set_captured`) or in an object kind of its own (`Kind` in
`src/object.rt`), traced by `Object::trace` and counted by `Object::bytes`. An intrinsic the engine or another
family needs by name is an `Intrinsic` (`src/realm.rt`), added at the end of the enum with `INTRINSICS` updated.

The families installed: Object, Function (with GeneratorFunction, AsyncFunction, AsyncGeneratorFunction), Symbol,
Promise, Reflect, Proxy, Array (with the Array Iterators), ArrayBuffer, the typed arrays and DataView, the Error
constructors (with AggregateError and Error.isError), Boolean, Number and BigInt (with the global parseInt,
parseFloat, isNaN and isFinite), Math, JSON, Date (in the local time of the agent's `zone`, or UTC, with Annex B's getYear, setYear and toGMTString), Map, Set,
WeakMap and WeakSet, Iterator and its helpers (with Iterator.concat), Intl (with Collator, DateTimeFormat, DisplayNames, ListFormat, Locale, NumberFormat, PluralRules, RelativeTimeFormat and Segmenter) for an agent that has a `Library`, the URI functions and Annex B's escape and
unescape, String (with Annex B's substr, HTML methods, trimLeft and trimRight) and RegExp (with Annex B's compile; the
legacy static properties such as RegExp.$1 are outside the profile). String's case mapping, normalization and
localeCompare come from `js_string`, and with a `Library` localeCompare from `js_intl`; RegExp's matching from the can strike, whose steps are the task's fuel; Date's
arithmetic, forms and parser from `js_date`; locales, and numbers, dates, plurals and lists as languages write them, and the characters and words of a text, from `js_intl`; BigInts from the can mathcan, with what
JavaScript adds to them, and Number's text from `js_bigint`; and Math's functions from Rattle's standard library, mathcan
and `js_math`.

The engine has no host function of its own. A program that runs it implements `Host` (`src/agent.rt`): its clock,
`call`, which runs the functions it makes with `Builtin::Host(id)` and `Builtin::HostConstructor(id)`, `trace`,
which gives the collector the values it keeps, and `may_compile`, which says whether eval and Function may compile a
string (HostEnsureCanCompileStrings). Its objects are `Kind::Platform`, a class and a handle, which
`platform_object` reads. Test262's `print` and `$262` are its runner's (`tests/test262/src/host262.rt` of flint's repository); the unit
tests' helpers are `src/testing.rt`'s.

A builtin runs in its own realm: `call` and `construct` make the builtin's realm current while it runs, so
`self.intrinsic(...)` and the errors it throws are its realm's. A prototype a constructor falls back to comes from
new.target's realm (`prototype_from_constructor`, GetFunctionRealm).

### Rules every builtin keeps

- **The spec's steps, in order.** Each function follows ECMA-262 2026's algorithm step by step (the pinned text is
  `ecma262-2026` in the `deps.lock` of flint's repository), in the order of its observable operations: Test262 checks the order of property
  reads and calls.
- **Fuel.** A loop over user-sized input charges a step per round (`self.charge(1)?`), as [flint's interfaces](https://github.com/jowharshamshiri/flint/blob/main/docs/interfaces.md)
  define the step; work on text pays a step for each 64 code units it scans or writes (`charge_text`; `text`
  charges a new string's length, `check_length` refuses to build one the fuel left cannot pay for).
- **Reachability.** The collector runs at safepoints inside any call into user code. A builtin's function, `this`
  and arguments are rooted for its call; anything else a builtin holds in a Rust local across a call that can run
  user code (`call`, `construct`, `get`, `set`, `to_string`, `to_primitive`, any internal method of an object that
  may be a proxy) goes on `self.roots` first and comes off after, on every path (`let base = self.roots.len();`
  ... `self.roots.truncate(base);`).
- **Heap.** Growth that `Object::bytes` or `Environment::bytes` counts is asked of the budget (`grew`, or
  `put_own` for a property) before the object changes, so that a growth the budget refuses leaves nothing that a
  collection's recount would put past it.
- **Activations.** Every call into user code passes the `budget` the builtin was given; an internal method that
  may reach a proxy takes it too.
- **Errors.** A thrown error is `Abrupt::Throw`, made with `self.error(kind, message)`; `Abrupt::Defect` is only
  for states the engine's own invariants rule out.

### Proofs

The crate is `#![total]`. Each loop needs a record in `proofs/Invariants.antt` (an invariant, `⊤` here, and a
measure), and each recursive function a size `budget * 1000 + level`, where a function's level is above the levels
of the functions it calls with the same budget. `rack check` names the records that are missing.

## Tests

`rack test` runs the crate's tests: `module_tests`, `safety_tests` (flint's specification, T02 and
T08), `builtins_tests`, one test or more per family, `builtins_string_tests` for String and RegExp, and
`builtins_array_tests` for Array, ArrayBuffer, the typed arrays and DataView, each checking results through scripts
run by `testing::value`.

## Licence

Apache-2.0.
