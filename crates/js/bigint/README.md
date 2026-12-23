# js_bigint

The arbitrary-precision integers of the JavaScript engine's BigInt type, and the exact conversions between doubles
and decimal or radix text that Number's methods need. It is a leaf crate: it never calls user code.

## Contract

A `BigInt` is a sign and a magnitude of 32-bit limbs, normalized so that zero has one form (there is no negative
zero). Doubles go in and out as their IEEE 754 binary64 bit pattern (`u64`). Text is ASCII bytes, which the engine
widens to UTF-16.

An operation that can grow its operands without bound (multiply, exponentiate, a left shift, `as_uint_n`,
`from_digits`) fails with `BigIntError::TooLarge` rather than make a result of more than `MAX_BITS` (2^30, as in V8)
bits, so no script can abort the process by exhausting memory; the engine throws a RangeError for it. Additive and
bitwise operations add at most one bit to their operands and cannot fail. `BigIntError` also names a zero divisor
(`DivisionByZero`) and a negative exponent (`NegativeExponent`), both RangeErrors, and a digit not below its radix
(`InvalidDigit`), which the engine's lexer and parser never give.

| Item | ECMA-262 2026 |
|---|---|
| `add subtract -> BigInt`, `multiply -> Result` | BigInt::add, ::subtract, ::multiply (§6.1.6.2) |
| `divide remainder -> Result` | ::divide (truncating), ::remainder (sign of the dividend); `DivisionByZero` for a zero divisor |
| `exponentiate(base, exponent) -> Result` | ::exponentiate: `NegativeExponent` for a negative exponent, `1` for `0n ** 0n` |
| `unary_minus bitwise_not bitwise_and bitwise_or bitwise_xor -> BigInt`, `left_shift signed_right_shift -> Result` | the operators of §6.1.6.2 on two's complement semantics of unbounded width; a shift by a negative count shifts the other way, and a right shift by any count, however large, gives 0n or -1n; ::unsignedRightShift is the engine's TypeError |
| `compare(a, b) -> Ordering`, `compare_number(a, bits) -> Option<Ordering>` | BigInt ordering, and IsLessThan / IsLooselyEqual between a BigInt and a Number (`None` for NaN, infinities beyond every BigInt) |
| `as_int_n(bits, a) -> BigInt`, `as_uint_n(bits, a) -> Result` | BigInt.asIntN and BigInt.asUintN (§21.2.2.1, §21.2.2.2) for any `bits` up to 2^53 - 1, which the engine's ToIndex gives |
| `from_number(bits) -> Option` | NumberToBigInt: `None` unless the double is an integer |
| `to_number(a) -> u64` | Number(bigint): rounded to nearest, ties to even, ±Infinity from 2^1024 - 2^970 on |
| `from_digits(digits, radix) -> Result`, `to_string(a, radix)` | StringToBigInt's digit values (the engine's lexer and parser give them already split by radix, most significant first) and BigInt::toString for radix 2 to 36 |
| `to_bigint64(a) -> i64`, `to_biguint64(a) -> u64`, `from_bigint64(i64)`, `from_biguint64(u64)` | ToBigInt64, ToBigUint64 and their inverses for BigInt64Array, BigUint64Array and DataView |
| `number_to_string(bits, radix) -> Vec<u8>` | Number::toString (§6.1.6.1.20) for radix 2 to 36: the fewest digits that read back as the double, and among those the nearest, ties to an even digit string (the clause's recommended refinement); exponent forms only in radix 10, below 10^-6 and from 10^21 on |
| `to_fixed(bits, digits)`, `to_exponential(bits, Option<digits>)`, `to_precision(bits, digits)` | Number.prototype.toFixed, toExponential and toPrecision (§21.1.3.3, .2, .5) with exact decimal expansion and the clause's tie rule (the larger n when two are equally near); Number::toString for a value that is not finite, and toFixed's for one of 10^21 or more; the engine checks the digit ranges (0 to 100, and 1 to 100 for toPrecision) before calling |

## What it implements

Schoolbook multiplication and Knuth's algorithm D division over limbs, which keep each step provable; the shortest
round-trip digits by Steele and White's free-format method as Burger and Dybvig state it, over the crate's own
integers and in any radix; and the fixed and exponential forms by exact big-integer arithmetic on the double's value.
Schoolbook multiplication makes products near `MAX_BITS` slow: a script can spend minutes in one operation there.

## Proof and tests

The crate is `#![total]` and builds
[proved](../../../docs/trust-register.md#what-proved-means). `#[test]` functions check each operator's sign and carry cases, division
by long divisors (with Knuth's add-back step), shifts across limbs, the conversions at their edges (2^53, 2^64, the
largest and smallest doubles, subnormals, halfway cases), and the formatting of values whose shortest form and exact
form differ, in radix 10 and others; each was shown to fail on a bug planted in the code it covers.
