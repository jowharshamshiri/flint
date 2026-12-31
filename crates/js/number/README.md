# js_number

Exact conversions from decimal or radix digits to doubles, as JavaScript reads its number literals and strings: the double nearest to what the
digits say, ties to even. Every step is integer arithmetic, over the can `mathcan`.

```sh
rack add js_number
```

A digit is its value, not its character, and the double comes as its bits:

```rattle
/// The double nearest to 12.5: its digits, of which the last counts tenths.
fn twelve_and_a_half() -> Option<u64> {
    js_number::decimal(&[1, 2, 5], -1)
}
```

It was written for the JavaScript engine of [flint](https://github.com/jowharshamshiri/flint), a headless web browser engine, and any other program can use it.

## Contract

| Item | What it gives |
|---|---|
| `decimal(digits, exponent) -> Option<u64>` | the double nearest to the digits' number times ten to the `exponent` |
| `integer(digits, radix) -> Option<u64>` | the double nearest to the integer that the digits are in `radix` |

`decimal` takes at most 2^30 digits, and `integer` a radix from 2 to 36: the proof of the program that calls must show it. Both give none for a
digit that is not one.

## Proof

The crate is `#![total]`: every function ends, never panics and stays in bounds, for all input. `specs/Allows.antt` limits it to allocating memory.

## Licence

Apache-2.0.
