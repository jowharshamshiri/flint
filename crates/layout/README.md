# flint_layout

Boxes, text, dimensions and scrolling (docs/specification.md §9 F10).

`src/casing.rt` is written by `tables/layout/casing.py` from Unicode's files, CSS Text 3 and MathML Core, and
`//tables/layout:casing_tables_test` checks it. The crate's tests lay pages out with Ahem's metrics: block widths, margin collapsing, line
breaking, floats, inline blocks, positioning and tables.

rack builds, tests and verifies it ([docs/rack.md](../../docs/rack.md)).
