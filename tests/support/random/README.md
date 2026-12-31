# seeded_random

Numbers from a seed, for tests that make their inputs up: the same seed gives the same numbers on every machine, so a test that failed fails
again. The generator is SplitMix64. Its numbers can be foretold: never make a secret of them.

```sh
rack add seeded_random
```

In `rack.toml`, a crate that only the tests use goes under `[test-dependencies]`.

```rattle
use seeded_random::Random;

/// Up to 99 bytes, the same for the same seed.
fn bytes(seed: u64) -> Vec<u8> {
    let mut random = Random::new(seed);
    let count = random.below(100);
    let mut out = Vec::new();
    for _ in 0..count {
        out.push(random.byte());
    }
    out
}
```

`next` gives 64 bits, `byte`, `short` and `word` 8, 16 and 32, `below` and `between` a number in a range, and `once_in(n)` is true once in `n` times.

## Proof

The crate is `#![total]`: every function ends and never panics. `specs/Allows.antt` limits it to computing: it does not even allocate.

It was written for the tests of [flint](https://github.com/jowharshamshiri/flint), a headless web browser engine.

## Licence

Apache-2.0.
