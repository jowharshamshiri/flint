# flint_css

CSS for a page: style sheets, selectors, the cascade and computed styles, from the DOM of the can `nest`.

It is a part of [flint](https://github.com/jowharshamshiri/flint), a headless web browser engine, made for that program alone: its interface can change with every
version of flint.

```sh
rack add flint_css
```

A sheet is read as the text of CSS, in code points:

```rattle
use flint_css::sheet::{Origin, Sheet};
use flint_css::text;

/// How many rules a style sheet has at its top level.
fn rules(source: &str) -> usize {
    let source = text::ascii(source.as_bytes());
    Sheet::parse(&source, Origin::Author, false).top.len()
}
```

`document::Computer` holds the sheets of a document and gives the computed style of each of its elements. The first page of the crate's reference says what each module holds.

## Proof

The crate is `#![total]`: every function ends, never panics and stays in bounds, for all input. `specs/Allows.antt` says what each module may do.

## In flint's repository

`src/ua.rt`, the style sheets of the HTML Standard's Rendering section, is written by `tables/css/ua.py`, and `//tables/css:ua_sheet_test`
checks it. `//tests/profiles/wpt:css_properties_test` reads the property and unit tables and the grammars too.

## Licence

Apache-2.0 AND BSD-3-Clause; NOTICE says which files are from elsewhere.
