# flint_webapi

The Web APIs of a page, which bind its DOM to its JavaScript engine: events, fetch, timers, storage, forms, frames, canvas and the rest of
what its scripts see.

It is a part of [flint](https://github.com/jowharshamshiri/flint), a headless web browser engine, made for that program alone: its interface can change with every
version of flint.

```sh
rack add flint_webapi
```

Many of its modules can be used without a page:

```rattle
use flint_webapi::base64;

/// What `btoa("flint")` gives a script.
fn encoded() -> Option<Vec<u16>> {
    let text: Vec<u16> = "flint".encode_utf16().collect();
    base64::btoa(&text)
}
```

[flint's interfaces](https://github.com/jowharshamshiri/flint/blob/main/docs/interfaces.md) say how a program runs a page with it. The first page of the crate's reference says what each module holds.

## Proof

The crate is `#![total]`: every function ends, never panics and stays in bounds, for all input. `specs/Allows.antt` says what each module may do.

## In flint's repository

`src/interfaces.rt`, `src/encodings.rt`, `src/importmap_tests.rt` and `src/urlencoded_tests.rt` are written by the programs of
`tables/webapi`, whose tests check the first two.

## Licence

Apache-2.0 AND BSD-3-Clause; NOTICE says which files are from elsewhere.
