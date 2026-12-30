# flint_js_compiler

The bytecode compiler of the JavaScript engine (docs/specification.md §9 F05): a syntax tree of the can diamondback becomes a
`flint_js_bytecode::Unit`. `src/lib.rt` says what each module holds.

Only `crates/js` and the fuzz targets use it, which `tests/deps/members_test.sh` checks. rack builds, tests and verifies it
([docs/rack.md](../../../docs/rack.md)).
