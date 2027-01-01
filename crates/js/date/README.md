# js_date

The time arithmetic, formats and parsing of the JavaScript engine's Date builtins (ECMA-262 2026 §21.4). It is a
leaf crate: it never calls user code. What has to do with local time takes a time zone of the can
[sundial](https://github.com/jowharshamshiri/sundial), or `None` for UTC.

```sh
rack add js_date
```

Text is UTF-16, as JavaScript has it:

```rattle
/// What `new Date(text).toISOString()` gives; none where it throws.
fn iso(text: &str) -> Option<Vec<u16>> {
    let units: Vec<u16> = text.encode_utf16().collect();
    js_date::to_iso_string(js_date::time_value(js_date::parse(&units, None)))
}
```

It was written for the JavaScript engine of [flint](https://github.com/jowharshamshiri/flint), a headless web browser engine, and any other program can use it.

## Contract

Numbers go in and out as their IEEE 754 binary64 bit pattern (`u64`), because the clauses apply
ToIntegerOrInfinity and produce NaN on values that the engine passes through unchanged; a NaN result may be any NaN
pattern (`NAN_BITS` is the one this crate makes). A time value that has passed TimeClip and is not NaN is an integer
of at most 8.64 × 10^15 in magnitude, which the decomposition functions and the forms take as `i64`, and a year is
an `i32`.

| Item | ECMA-262 2026 |
|---|---|
| `make_time(hour, min, sec, ms)`, `make_day(year, month, date)`, `make_date(day, time)`, `make_full_year(year)`, `time_clip(time)` (`u64` bits) | §21.4.1.27 to .31: the exact steps, with their NaN and infinity cases, the IEEE 754 operations in the clauses' order, and the exactness the spec's mathematical values give. MakeDay's step 8 finds its time value for a first of a month fewer than 2^51 days from the epoch, where Day of it is exact, and gives NaN, as out of range, beyond |
| `time_value(bits) -> Option<i64>` | The integer that a time value is; `None` for NaN, and for any double that is not an integer below 2^63 in magnitude |
| `day`, `time_within_day`, `year_from_time`, `in_leap_year`, `month_from_time`, `date_from_time`, `week_day`, `hour_from_time`, `min_from_time`, `sec_from_time`, `ms_from_time` (of an `i64`), `days_in_year`, `day_from_year` (of an `i32` year) | §21.4.1.3 to .17, in exact integer arithmetic over every `i64`, years before 1970 and before year 0 included |
| `local_time(t, zone)`, `utc(t, zone)`, `utc_time(bits, zone)`, `offset_minutes(t, zone)` | LocalTime (§21.4.1.25) and UTC (§21.4.1.26) between a time value and what the zone's clocks show, `utc_time` of a double as MakeDate gives it, and getTimezoneOffset (§21.4.4.11). Of a time that clocks show twice, the first; one that they leave out is taken by the clock before the change |
| `to_date_string(t: Option<i64>, zone)` | Date.prototype.toString (§21.4.4.41, ToDateString with TimeString, DateString and TimeZoneString): `Tue Jan 01 2019 00:00:00 GMT+0000 (Coordinated Universal Time)`, with the year padded to 4 digits after a `-` below 0, and `Invalid Date` for `None` (NaN). In another zone than UTC the name is the Time Zone Database's short one, as `GMT+0200 (CEST)` |
| `to_date_part(t, zone)`, `to_time_part(t, zone)` | Date.prototype.toDateString (§21.4.4.35), `Tue Jan 01 2019`, and toTimeString (§21.4.4.42), `00:00:00 GMT+0000 (Coordinated Universal Time)`; `Invalid Date` for `None` |
| `to_utc_string(t)` | Date.prototype.toUTCString (§21.4.4.43): `Tue, 01 Jan 2019 00:00:00 GMT`; `Invalid Date` for `None` |
| `to_iso_string(t) -> Option<Vec<u16>>` | Date.prototype.toISOString (§21.4.4.36, the format of §21.4.1.32): `2019-01-01T00:00:00.000Z`, with the six-digit signed year outside 0 to 9999; `None` where it throws a RangeError, for NaN and for a year beyond ±999,999 |
| `parse(units: &[u16], zone) -> u64` | Date.parse (§21.4.3.2): the Date Time String Format of §21.4.1.32 in all its forms (date-only forms as UTC, date-time forms without an offset as local time, `24:00` as the end of the day, `-000000` refused, a day past its month's end refused), and the forms that `to_date_string`, `to_date_part` and `to_utc_string` produce, so that each of those and `to_iso_string` round-trips; in `to_date_string`'s form any `GMT+HHMM` or `GMT-HHMM` offset applies and any name in parentheses, or none, is taken, and the day's name is not checked against the date; and dates as people write them, `1/5/2027`, `January 5, 2027` and `5 Jan 2027`, alone or with a time as `1:07 PM`, by the grammar at the head of `src/written.rt`. NaN for anything else |

The calendar and the ISO 8601 form are those of the can [almanac](https://github.com/jowharshamshiri/almanac). What is here is ECMA-262's: its
arithmetic on doubles, its string forms, what `Date.parse` takes beside that form, and years that the can does not hold, which
go through it by the calendar's period of 400 years.

The engine supplies the time now, from its host's clock (Date.now, `new Date()`), and the conversions of its arguments; this crate does
the arithmetic and text. Strings are UTF-16 code units (`Vec<u16>`).

## Proof and tests

The crate is `#![total]` and builds
[proved](https://github.com/jowharshamshiri/flint/blob/main/docs/trust-register.md#what-proved-means). `#[test]` functions check the arithmetic at the edges (the time value
range's ends, the ends of the `i64`s, leap years and centuries, negative years and year 0, months out of range such
as 12, 13, 144, -1 and ±2^64, fractional and infinite arguments, Test262's evaluation-order cases), each format
against the examples of the clauses and of Test262, and parsing of every accepted form, of each produced form, and
of rejected ones; each was shown to fail on a bug planted in the code it covers.

## Licence

Apache-2.0 AND BSD-3-Clause; NOTICE says what is from elsewhere.
