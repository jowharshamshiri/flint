# flint_wire

The messages of flint's protocols, those that an application sends it and those between its own processes: JSON, frames, the schemas of the
values, and the codes of the errors.

It is a part of [flint](https://github.com/jowharshamshiri/flint), a headless web browser engine, made for that program alone: its interface can change with every
version of flint.

```sh
rack add flint_wire
```

It writes JSON in one form only, so that equal values give equal bytes:

```rattle
use flint_wire::text::Text;

/// `{"method":"navigate","id":7}`
fn request() -> Vec<u8> {
    let mut out = Text::new();
    out.raw(b"{");
    out.key(b"method");
    out.string(b"navigate");
    out.raw(b",");
    out.key(b"id");
    out.number(7);
    out.raw(b"}");
    out.bytes
}
```

[flint's API reference](https://github.com/jowharshamshiri/flint/blob/main/docs/api-reference.md) has the messages of an application. The first page of the crate's reference says what each module holds.

## Proof

The crate is `#![total]`: every function ends, never panics and stays in bounds, for all input. Its module `pipe` waits for another process,
which may take for ever; [what that means for the proof](https://github.com/jowharshamshiri/flint/blob/main/docs/trust-register.md) is written down with flint's other assumptions.

## Licence

Apache-2.0.
