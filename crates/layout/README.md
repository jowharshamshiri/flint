# flint_layout

The layout of a page: from computed styles, the DOM and the measures of its fonts to boxes, lines, dimensions and scrolling.

It is a part of [flint](https://github.com/jowharshamshiri/flint), a headless web browser engine, made for that program alone: its interface can change with every
version of flint.

```sh
rack add flint_layout
```

Lengths are whole numbers of 1/64 of a CSS pixel:

```rattle
use flint_layout::geom::{Rect, clamp};

/// The part of a box of 300 by 200 CSS pixels that a view of 100 by 100 shows once it is scrolled down by `y` pixels.
fn shown(y: i32) -> Rect {
    Rect::px(0, 0, 300, 200).intersect(&Rect::px(0, clamp(y as i64), 100, 100))
}
```

`tree` makes the boxes and `block::layout` places them. Fonts are a trait, `text::Fonts`, that the program implements; `flint_font` has flint's. The first page of the crate's reference says what each module holds.

## Proof

The crate is `#![total]`: every function ends, never panics and stays in bounds, for all input. `specs/Allows.antt` says what each module may do.

## In flint's repository

`src/casing.rt` is written by `tables/layout/casing.py` from Unicode's files, CSS Text 3 and MathML Core, and
`//tables/layout:casing_tables_test` checks it.

## Licence

Apache-2.0 AND Unicode-3.0; NOTICE says which files are from elsewhere.
