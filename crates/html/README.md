# flint_html

The HTML parser of a page over the can `hatch`: documents as they arrive, `document.write`, fragments, markup that a script sets, and XML
documents.

It is a part of [flint](https://github.com/jowharshamshiri/flint), a headless web browser engine, made for that program alone: its interface can change with every
version of flint.

```sh
rack add flint_html
```

The tree is the can `nest`'s and the errors are `hatch`'s, so add those too:

```rattle
use flint_html::elements::Elements;
use flint_html::markup;
use hatch::HtmlError;
use nest::node::Dom;

/// Reads `source` as a page and writes it out again, as `outerHTML` would its root.
fn rewritten(source: &[u16]) -> Result<Vec<u16>, HtmlError> {
    let mut dom = Dom::new();
    let mut elements = Elements::new();
    let document = markup::parse_html_unsafe(&mut dom, &mut elements, source)?;
    Ok(markup::inner_html(&dom, document, false)?)
}
```

`parser::Parser` takes a page in pieces and stops at each script. [flint's interfaces](https://github.com/jowharshamshiri/flint/blob/main/docs/interfaces.md#the-flint_html-crate) say how a program
drives it. The first page of the crate's reference says what each module holds.

## Proof

The crate is `#![total]`: every function ends, never panics and stays in bounds, for all input. `specs/Allows.antt` says what each module may do.

## Licence

Apache-2.0.
