# flint_session

Cookies, origin storage, history and snapshots (docs/specification.md §6, §7, F13).

`src/suffixes.rt` is the Public Suffix List as `tables/session/generate.py` writes it, which `//tables/session:suffix_tables_test` checks.

rack builds, tests and verifies it ([docs/rack.md](../../docs/rack.md)).
