# flint_session

What a browser keeps from page to page: cookies, the storage of each origin, the history, and snapshots of them all.

It is a part of [flint](https://github.com/jowharshamshiri/flint), a headless web browser engine, made for that program alone: its interface can change with every
version of flint.

```sh
rack add flint_session
```

Sites are told apart by the Public Suffix List, which the crate has in it:

```rattle
use flint_session::site::registrable;

/// Whether two hosts belong to one site: `www.example.co.uk` and `example.co.uk` do.
fn is_one_site(a: &[u8], b: &[u8]) -> bool {
    match (registrable(a), registrable(b)) {
        (Some(a), Some(b)) => a == b,
        _ => false,
    }
}
```

It keeps all of it in memory, within quotas; a program that wants it on a disk writes a snapshot. The first page of the crate's reference says what each module holds.

## Proof

The crate is `#![total]`: every function ends, never panics and stays in bounds, for all input. `specs/Allows.antt` limits it to allocating memory: it
makes no system call.

## In flint's repository

`src/suffixes.rt` is the Public Suffix List as `tables/session/generate.py` writes it, which `//tables/session:suffix_tables_test` checks.

## Licence

Apache-2.0 AND MPL-2.0: `src/suffixes.rt`, the Public Suffix List, is under the MPL-2.0.
