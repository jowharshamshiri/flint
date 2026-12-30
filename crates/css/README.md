# flint_css

The CSS parser's use, selectors, cascade and computed styles (docs/specification.md §9 F09), over the cans `snip`, `forage` and `coral`.

`src/ua.rt`, the style sheets of the HTML Standard's Rendering section, is written by `tables/css/ua.py`, and `//tables/css:ua_sheet_test`
checks it. The property and unit tables and the grammars are read by `//tests/profiles/wpt:css_properties_test` too. The crate's tests are
T04's of selectors and the cascade, and the parsing of invalid CSS.

rack builds, tests and verifies it ([docs/rack.md](../../docs/rack.md)).
