# js_date

The time arithmetic, formats and parsing of the JavaScript engine's Date builtins (ECMA-262 2026 §21.4). It is a
leaf crate: it never calls user code. The engine's local time zone is UTC: LocalTZA is 0 and there is no daylight
saving time, so local time and UTC time are the same values.

## Contract

Numbers go in and out as their IEEE 754 binary64 bit pattern (`u64`), because the clauses apply
ToIntegerOrInfinity and produce NaN on values that the engine passes through unchanged. A time value that has passed
TimeClip is an integer of at most 8.64 × 10^15 in magnitude, which the decomposition functions take as `i64`.

| Item | ECMA-262 2026 |
|---|---|
| `make_time(hour, min, sec, ms)`, `make_day(year, month, date)`, `make_date(day, time)`, `time_clip(time)`, `make_full_year(year)` | §21.4.1.27 to .31 and §21.4.1.33 (MakeFullYear): the exact steps, with their NaN and infinity cases and the exactness the spec's mathematical values give |
| `day`, `time_within_day`, `days_in_year`, `day_from_year`, `year_from_time`, `in_leap_year`, `month_from_time`, `date_from_time`, `week_day`, `hour_from_time`, `min_from_time`, `sec_from_time`, `ms_from_time` (`i64`) | §21.4.1.3 to .14 over the whole time value range, years before 1970 and before year 0 included |
| `to_date_string(t)` | Date.prototype.toString's form (§21.4.4.41.2 to .4: DateString, TimeString, TimeZoneString): `Tue Jan 01 2019 00:00:00 GMT+0000 (Coordinated Universal Time)`, with a 4-digit year padded and its sign for negative years; `to_date_part(t)` and `to_time_part(t)` for toDateString and toTimeString |
| `to_utc_string(t)` | Date.prototype.toUTCString (§21.4.4.43): `Tue, 01 Jan 2019 00:00:00 GMT` |
| `to_iso_string(t)` | Date.prototype.toISOString (§21.4.1.32): `2019-01-01T00:00:00.000Z`, with the six-digit signed year outside 0 to 9999 |
| `parse(units: &[u16]) -> u64` | Date.parse (§21.4.3.2): the Date Time String Format of §21.4.1.32 in all its forms (date-only forms as UTC, date-time forms without an offset as local time, `-000000` refused), and the forms that `to_date_string`, `to_utc_string` and `to_iso_string` produce, so that each round-trips; NaN for anything else |

The engine supplies the current time (Date.now, `new Date()`) and the conversions of its arguments; this crate does
the arithmetic and text.

## Proof and tests

The crate is `#![total]` and builds proved. `#[test]` functions check the arithmetic at the edges (the time value
range's ends, leap years and centuries, negative years and year 0, months out of range such as 12 and -1, fractional
and infinite arguments), each format against the examples of the clauses and of Test262, and parsing of every
accepted form, of each produced form, and of rejected ones; each was shown to fail on a bug planted in the code it
covers.
