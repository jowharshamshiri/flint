# flint_js_bytecode

The bytecode that the JavaScript compiler emits and the interpreter runs (docs/specification.md §9 F05, D04). `src/lib.rt` says
what each op does to the stack.

It is for the JavaScript engine alone: only `crates/js` and the fuzz targets use it, which `tests/deps/members_test.sh` checks.
It has no tests of its own; the engine's run what the compiler emits.

rack builds and verifies it ([docs/rack.md](../../../docs/rack.md)).
