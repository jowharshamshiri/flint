# js_math

The numeric functions of the JavaScript engine that need more than one IEEE operation: the `Math` functions, the
float conversions of typed arrays and DataView, `Math.sumPrecise`, and `Math.random`'s generator. It is a leaf
crate: it never calls user code.

## Contract

Every double goes in and out as its IEEE 754 binary64 bit pattern (`u64`), so NaN, infinities and signed zeros pass
through exactly as ECMA-262 requires; a NaN result may be any NaN pattern, and the engine canonicalizes it.

| Function | ECMA-262 2026 |
|---|---|
| `acos asin atan acosh asinh atanh cos sin tan cosh sinh tanh exp expm1 log log1p log2 log10 cbrt` (`u64 -> u64`) | §21.3.2, each with the special values its clause lists (signed zeros, infinities, NaN, the ranges where the result is NaN) |
| `atan2(y, x)`, `pow(base, exponent)` | §21.3.2.8 and Number::exponentiate (§6.1.6.1.3), with all its NaN, ±0, ±∞ and ±1 cases |
| `hypot(values: &[u64])` | §21.3.2.19: ±∞ before NaN, no intermediate overflow or underflow |
| `sqrt`, `round`, `floor`, `ceil`, `trunc`, `sign`, `fround`, `f16round`, `clz32`, `imul` | §21.3.2: `round` rounds half toward +∞ and keeps -0 and the sign of values in [-0.5, 0); `fround` rounds to binary32 and `f16round` to binary16, both ties to even |
| `to_f32_bits(u64) -> u32`, `from_f32_bits(u32) -> u64`, `to_f16_bits(u64) -> u16`, `from_f16_bits(u16) -> u64` | NumericToRawBytes and RawBytesToNumeric (§25.1.3.17, §25.1.3.14) for Float32 and Float16: round to nearest, ties to even, with subnormals |
| `sum_precise(values: &[u64]) -> u64` | `Math.sumPrecise` (§21.3.2.34): the exact sum rounded once, with its rules for -0, ±∞ and NaN |
| `Random` | `Math.random`'s generator (§21.3.2.28): a xorshift128+ state seeded by the engine, `next(&mut self) -> u64` giving a double in [0, 1) with 53 random bits |

## What it implements

The transcendental functions port fdlibm 5.3 (the algorithms that V8 and SpiderMonkey also use), as FreeBSD's msun
keeps it, kept to less than one unit in the last place, on integer operations over the bit patterns and on
`MaybeNan` doubles, whose operations have no precondition. log2 and log10 are msun's, which add the exponent in extra
precision so that log2(2^k) = k and log10(10^k) = k. Beyond 2^20·π/2, an angle is reduced by π/2 exactly on
integers, from 192 bits of 2/π, where fdlibm's `__kernel_rem_pio2` works in 24-bit chunks of doubles. Special
values follow ECMA-262's clauses first, ahead of the algorithm. The product by a power of two is musl's `scalbn`. The
notices of fdlibm and musl are at the head of each ported file and in `licenses/`.

## Proof and tests

The crate is `#![total]` and builds
[proved](../../../docs/trust-register.md#what-proved-means). `#[test]` functions check the special values of each clause, exact
results such as `exp(0)`, `cos(0)` and `pow` of exact powers, and known values within one ulp, and each was shown to
fail on a bug planted in the code it covers.
