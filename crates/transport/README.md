# flint_transport

What a browser's network broker decides: requests, redirects, credentials, the cache, which addresses a host may be reached at, and what
the answers of the process that has the network mean.

It is a part of [flint](https://github.com/jowharshamshiri/flint), a headless web browser engine, made for that program alone: its interface can change with every
version of flint.

```sh
rack add flint_transport
```

For example:

```rattle
use flint_transport::route::{is_attachment, is_redirect};

/// Whether a response is a file to save, by its status and its `Content-Disposition`.
fn is_download(status: u16, disposition: &[u8]) -> bool {
    !is_redirect(status) && is_attachment(disposition)
}
```

It opens no connection. The first page of the crate's reference says what each module holds.

## Proof

The crate is `#![total]`: every function ends, never panics and stays in bounds, for all input. `specs/Allows.antt` limits it to allocating memory: it
makes no system call.

## Licence

Apache-2.0.
