# flint_font

Fonts and text for layout and painting: `@font-face` rules, shaped runs, the places where a line may break, and the client of the process
that reads the font files.

It is a part of [flint](https://github.com/jowharshamshiri/flint), a headless web browser engine, made for that program alone: its interface can change with every
version of flint.

```sh
rack add flint_font
```

Its types are those of `flint_layout`, so add that too:

```rattle
use flint_font::linebreak::opportunities;
use flint_layout::text::Break;

/// How many places a line of `text` may break at.
fn breaks(text: &str) -> usize {
    let text: Vec<u32> = text.chars().map(|c| c as u32).collect();
    opportunities(&text, &[]).iter().filter(|b| !matches!(**b, Break::None)).count()
}
```

The module `helper` needs flint's program `flint_codec`, which holds the C libraries for fonts and images: the rest of the crate works
without it. The first page of the crate's reference says what each module holds.

## Proof

The crate is `#![total]`: every function ends, never panics and stays in bounds, for all input. Its module `helper` waits for another process,
which may take for ever; [what that means for the proof](https://github.com/jowharshamshiri/flint/blob/main/docs/trust-register.md) is written down with flint's other assumptions.

## Licence

Apache-2.0.
