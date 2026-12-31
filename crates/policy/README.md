# flint_policy

What a page, a frame or a request may do: URLs, origins, referrers, the classes of network addresses, and the list of origins that a browser
is let at.

It is a part of [flint](https://github.com/jowharshamshiri/flint), a headless web browser engine, made for that program alone: its interface can change with every
version of flint.

```sh
rack add flint_policy
```

For example:

```rattle
use flint_policy::allow::Allowlist;
use flint_policy::url;

/// Whether `address` may be requested when `https://example.com` alone is allowed.
fn may_request(address: &[u8]) -> bool {
    let mut allowed = Allowlist::new();
    allowed.add(b"https://example.com");
    match url::parse(address, None) {
        Ok(url) => allowed.authorize(&url).is_ok(),
        Err(_) => false,
    }
}
```

URLs are the can `slither`'s. The first page of the crate's reference says what each module holds.

## Proof

The crate is `#![total]`: every function ends, never panics and stays in bounds, for all input. `specs/Allows.antt` limits it to allocating memory: it
makes no system call.

## Licence

Apache-2.0.
