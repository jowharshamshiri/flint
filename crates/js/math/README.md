# js_math

What JavaScript's Math functions have of their own, and `Math.random`'s generator. It is a leaf crate: it never calls
user code. The engine takes the other functions from Rattle's standard library, whose accuracy is proved, and `hypot`,
`sumPrecise` and `f16round` from the can mathcan (`crates/js/src/builtins/math.rt`).

```sh
rack add js_math
```

Doubles go in and out as their bits:

```rattle
/// JavaScript's `Math.round(x)`: half goes up, so -2.5 gives -2.
fn round(x: f64) -> f64 {
    f64::from_bits(js_math::round(x.to_bits()))
}
```

It was written for the JavaScript engine of [flint](https://github.com/jowharshamshiri/flint), a headless web browser engine, and any other program can use it.

## Contract

Every double goes in and out as its IEEE 754 binary64 bit pattern (`u64`), so NaN, infinities and signed zeros pass
through exactly as ECMA-262 requires; a NaN result may be any NaN pattern, and the engine canonicalizes it.

| Function | ECMA-262 2026 |
|---|---|
| `round(x)` | §21.3.2.29: half rounds toward +∞, and -0 and the sign of values in [-0.5, 0) are kept |
| `sign(x)`, `clz32(x)`, `imul(x, y)` | §21.3.2.30, §21.3.2.11, §21.3.2.20 |
| `pow(base, exponent)` | Number::exponentiate (§6.1.6.1.3): the standard library's `powf`, but 1^NaN and (±1)^±∞ are NaN |
| `Random` | `Math.random`'s generator (§21.3.2.28): a xorshift128+ state seeded by the engine, `next(&mut self) -> u64` giving a double in [0, 1) with 53 random bits |

## Proof and tests

The crate is `#![total]` and builds
[proved](https://github.com/jowharshamshiri/flint/blob/main/docs/trust-register.md#what-proved-means). `#[test]` functions check the special values of each clause,
exact powers, and known powers within one ulp.

## Licence

Apache-2.0 AND BSD-3-Clause; NOTICE says what is from elsewhere.
