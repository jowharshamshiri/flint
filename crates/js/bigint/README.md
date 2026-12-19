# js_bigint

The arbitrary-precision integers of the JavaScript engine's BigInt type, and the exact conversions between doubles
and decimal or radix text that Number's methods need. It is a leaf crate: it never calls user code.

## Contract

A `BigInt` is a sign and a magnitude of 32- or 64-bit limbs, normalized so that zero has one form (there is no
negative zero). Doubles go in and out as their IEEE 754 binary64 bit pattern (`u64`). Text is ASCII bytes, which the
engine widens to UTF-16.

| Item | ECMA-262 2026 |
|---|---|
| `add subtract multiply` | BigInt::add, ::subtract, ::multiply (§6.1.6.2) |
| `divide remainder` | ::divide (truncating), ::remainder (sign of the dividend); `None` for a zero divisor, which the engine turns into a RangeError |
| `exponentiate(base, exponent) -> Result` | ::exponentiate: an error for a negative exponent, `1` for `0n ** 0n` |
| `unary_minus bitwise_not left_shift signed_right_shift bitwise_and bitwise_or bitwise_xor` | the operators of §6.1.6.2 on two's complement semantics of unbounded width; a shift by a count too large to represent is an error the engine raises as a RangeError |
| `compare(a, b)`, `compare_number(a, bits)` | BigInt ordering, and IsLessThan / IsLooselyEqual between a BigInt and a Number (NaN unordered, infinities beyond every BigInt) |
| `as_int_n(bits, a)`, `as_uint_n(bits, a)` | BigInt.asIntN and BigInt.asUintN (§21.2.2.1, §21.2.2.2) for any `bits` up to 2^53 - 1 |
| `from_number(bits) -> Option` | NumberToBigInt: `None` unless the double is an integer |
| `to_number(a) -> u64` | Number(bigint): rounded to nearest, ties to even |
| `from_digits(digits, radix)`, `to_string(a, radix)` | StringToBigInt's digit values (the engine's lexer and parser give them already split by radix) and BigInt.prototype.toString for radix 2 to 36 |
| `to_bigint64(a) -> u64`, `to_biguint64(a) -> u64`, `from_bigint64(u64)`, `from_biguint64(u64)` | ToBigInt64, ToBigUint64 and their inverses for BigInt64Array, BigUint64Array and DataView |
| `number_to_string(bits) -> Vec<u8>` | Number::toString with radix 10 (§6.1.6.1.20): the shortest digits that round-trip, in its exponent forms |
| `number_to_radix_string(bits, radix)` | Number.prototype.toString(radix) for radix 2 to 36 other than 10: the digits of the exact value, fraction digits until the value is distinguishable, as engines do |
| `to_fixed(bits, digits)`, `to_exponential(bits, digits or None)`, `to_precision(bits, digits)` | Number.prototype.toFixed, toExponential and toPrecision (§21.1.3.3, .2, .5) with exact decimal expansion and the clause's tie rule (the larger n when two are equally near); the engine checks the digit ranges and the non-finite cases before calling |

## What it implements

Schoolbook multiplication and Knuth's algorithm D division over limbs, which keep each step provable; the shortest
round-trip digits by an exact method (Steele and White's or Ryu's) over the crate's own integers; and the fixed and
exponential forms by exact big-integer arithmetic on the double's value.

## Proof and tests

The crate is `#![total]` and builds proved. `#[test]` functions check each operator's sign and carry cases, division
by long divisors, shifts across limbs, the conversions at their edges (2^53, 2^64, the largest and smallest doubles,
subnormals, halfway cases), and the formatting of values whose shortest form and exact form differ; each was shown to
fail on a bug planted in the code it covers.
