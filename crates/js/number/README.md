# js_number

Exact conversions between decimal or radix digits and doubles, for the JavaScript engine (docs/specification.md §9 F05), over the
can mathcan's integers. `src/lib.rt` says what each function takes and gives. It is a leaf crate: it never calls user code.

Only `crates/js` and the fuzz targets use it, which `tests/deps/members_test.sh` checks. rack builds, tests and verifies it
([docs/rack.md](../../../docs/rack.md)).
