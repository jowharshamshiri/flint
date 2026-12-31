# js_bigint

What JavaScript's BigInt type adds to the integers of the can mathcan, and the exact forms of doubles in decimal or radix
text that Number's methods need. It is a leaf crate: it never calls user code. The engine calls mathcan's `BigInt` itself
for arithmetic, bitwise operators, comparison and text.

```sh
rack add js_bigint
```

Doubles go in as their bits. A radix has to be from 2 to 36, which the proof of the program that calls must show:

```rattle
/// JavaScript's `x.toString(2)`: 0.5 gives `0.1`.
fn in_binary(x: f64) -> Option<Vec<u8>> {
    js_bigint::number_to_string(x.to_bits(), 2).ok()
}
```

It was written for the JavaScript engine of [flint](https://github.com/jowharshamshiri/flint), a headless web browser engine, and any other program can use it.

## Contract

Doubles go in and out as their IEEE 754 binary64 bit pattern (`u64`). Text is ASCII bytes, which the engine widens to
UTF-16. An operation fails with mathcan's `BigIntError`: `TooLarge` for a result of more than its `MAX_BITS` (2^30, as in V8) bits, so no
script can abort the process by exhausting memory, and `OutOfRange` for a negative exponent; the engine throws a
RangeError for both. The other errors come only for what the engine never gives.

| Item | ECMA-262 2026 |
|---|---|
| `exponentiate(base, exponent)` | BigInt::exponentiate (§6.1.6.2), with a BigInt as the exponent; `1n` for `0n ** 0n` |
| `left_shift signed_right_shift` | the operators of §6.1.6.2, with a BigInt as the count: a negative count shifts the other way, and a right shift by any count, however large, gives 0n or -1n |
| `compare_number(a, bits) -> Option<Ordering>` | IsLessThan and IsLooselyEqual between a BigInt and a Number: `None` for NaN, infinities beyond every BigInt |
| `as_int_n(bits, a)`, `as_uint_n(bits, a)` | BigInt.asIntN and BigInt.asUintN (§21.2.2.1, §21.2.2.2) for any `bits` |
| `from_number(bits) -> Option` | NumberToBigInt: `None` unless the double is an integer |
| `from_digits(digits, radix)` | StringToBigInt's digit values, which the engine's lexer and parser give already split by radix, most significant first |
| `to_biguint64(a)` | ToBigUint64, whose bits are ToBigInt64's too, for BigInt64Array, BigUint64Array and DataView |
| `number_to_string(bits, radix) ` | Number::toString (§6.1.6.1.20) for radix 2 to 36: the fewest digits that read back as the double, and among those the nearest, ties to an even digit string (the clause's recommended refinement); exponent forms only in radix 10, below 10^-6 and from 10^21 on |
| `to_fixed(bits, digits)`, `to_exponential(bits, Option<digits>)`, `to_precision(bits, digits)` | Number.prototype.toFixed, toExponential and toPrecision (§21.1.3.3, .2, .5) with exact decimal expansion and the clause's tie rule (the larger n when two are equally near); Number::toString for a value that is not finite, and toFixed's for one of 10^21 or more; the engine checks the digit ranges (0 to 100, and 1 to 100 for toPrecision) before calling |

## What it implements

The shortest round-trip digits by Steele and White's free-format method as Burger and Dybvig state it, over mathcan's
integers and in any radix; and the fixed and exponential forms by exact integer arithmetic on the double's value.

## Proof and tests

The crate is `#![total]` and builds
[proved](https://github.com/jowharshamshiri/flint/blob/main/docs/trust-register.md#what-proved-means). `#[test]` functions check the conversions at their edges (2^53, the largest
and smallest doubles, halfway cases, the size limit), and the formatting of values whose shortest form and exact form
differ, in radix 10 and others.

## Licence

Apache-2.0.
