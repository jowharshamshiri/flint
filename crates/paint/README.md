# flint_paint

The painting of a page: a display list from its layout, and its pixels, drawn with the can `scrawl`.

It is a part of [flint](https://github.com/jowharshamshiri/flint), a headless web browser engine, made for that program alone: its interface can change with every
version of flint.

```sh
rack add flint_paint
```

A display list can be made by hand too. The places are `flint_layout`'s and the picture is `scrawl`'s, so add those:

```rattle
use flint_layout::geom::Rect;
use flint_paint::display::{DisplayList, RenderError, render};
use scrawl::{Picture, Pixel};

/// Paints a red square of 10 CSS pixels into the corner of a picture.
fn square(picture: &mut Picture) -> Result<(), RenderError> {
    let mut list = DisplayList::new();
    list.rect(Rect::px(0, 0, 10, 10), Pixel::new(255, 0, 0, 255));
    render(&list, picture, 0, 0)
}
```

`build::display_list` makes the list of a page that `flint_layout` has laid out, and `canvas` draws for the 2D canvas. The first page of the crate's reference says what each module holds.

## Proof

The crate is `#![total]`: every function ends, never panics and stays in bounds, for all input. `specs/Allows.antt` says what each module may do.

## Licence

Apache-2.0.
