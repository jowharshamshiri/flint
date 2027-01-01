# js_intl

What ECMA-402 2026 (`Intl`) adds to the JavaScript engine, without its objects: which locale a page gets for the tags that it asks for, and numbers,
dates, plurals and lists as languages write them. It is a leaf crate: it never calls user code. The texts, patterns and rules are the can polyglot's, and the time
zones the can sundial's.

```sh
rack add js_intl
```

An engine reads the options of a script in the order of the standard, gives them here as settings, and keeps the settings in the script's object. A
format is made of them for each call:

```rattle
/// What `new Date(time).toLocaleDateString(tag)` gives.
fn day(library: &mut Library, tag: &str, time: i64) -> Option<String> {
    let tags = [library.canonical(tag)?];
    let keys = [("ca", Choice::Open), ("nu", Choice::Open), ("hc", Choice::Open)];
    let locale = library.resolve(&tags, &keys)?;
    let zone = ZoneChoice::Named(String::from(library.session_zone()));
    let settings = library.date_settings(locale, zone, &DateOptions::new(), Required::Date, Defaults::Date)?;
    Some(polyglot::text_of(&library.date_parts(&settings, time)?))
}
```

It was written for the JavaScript engine of [flint](https://github.com/jowharshamshiri/flint), a headless web browser engine, and any other program can use it.

## The data

`Library::new` takes the bytes of a file, the name, place and size of each of its records, and the locale and the time zone of the session. It gives `None` if the
record of what all languages share is damaged or missing, or if there is no such time zone. A language or a time zone is read when it is first asked
for, and kept. It need not be here before: `Library::with_records` takes the records with their names, of which languages and time zones may be missing,
`lacks_language` and `lacks_zone` give the number of a record that is needed next, and `bring` takes it. flint's `tables/intl/generate.py` writes such a file and says what each record holds.

## Contract

| Item | ECMA-402 2026 |
|---|---|
| `Library::canonical(tag)` | §6.2: the canonical form of a tag, `None` if it is not well formed |
| `Library::supports(tag)` | Whether there is a locale for a canonical tag or for a shorter beginning of it, as supportedLocalesOf asks |
| `Library::resolve(tags, keys)` | §9.2.6 ResolveLocale: the first tag that there is a locale for, or the session's, with the values of the keys `nu`, `ca` and `hc` by option, tag and locale. `None` if the language's data is damaged |
| `Library::zone_name(name)`, `session_zone()` | §6.5: the primary name of a time zone, by any of its names in any case of letters |
| `NumberSettings`, `Library::numbers(settings)` | §16: a polyglot `NumberFormat` |
| `Library::resolve_tag(tags, keys)` | The same as `resolve` for the keys `co`, `kn` and `kf`, which need no texts of the language |
| `CollatorSettings`, `Library::order_of(tag, is_search, kind)`, `collations(tag)`, `collations_of(tag)`, `compare(settings, a, b)` | §10: which of CLDR's orders a locale has, and two texts by it, by the can collate. `lacks_order` and `read_order` are for `order/root`, which all need, and the order of `order_of` |
| `Library::supported_values(kind)` | §8.3.2: the names of a kind that there are, as the calendars or the currencies |
| `NameSettings`, `Library::canonical_code(kind, code)`, `display_name(settings, code)` | §12: a code in its canonical form, and what a language calls it. `lacks_names` and `read_names` are for the record that has the names |
| `PluralSettings`, `Library::plural(..)`, `plural_of_range(..)`, `plurals(..)` | §17.5: the form of a word beside a number as it is written, or beside a range, and the forms that there are |
| `ListSettings`, `Library::lists(settings)` | §14: a polyglot `ListFormat` |
| `RelativeSettings`, `Library::relative(settings)`, `time_unit(name)` | §18: a polyglot `RelativeFormat`, and the unit of `day` or `days` |
| `Library::calendars(tag)`, `hour_cycles`, `numbering_systems`, `time_zones`, `week`, `is_right_to_left` | §15.5: what Intl.Locale tells of a locale beside its tag |
| `first_day(text)`, `subdivision_region(text)` | §15.5: a day of the week as tags name it, and the region of a subdivision |
| `Boundaries::of(units, granularity)`, `around(at)`, `is_word_like(units)` | §19.8: where a text is cut into characters and words by UAX #29, by the can kink |
| `DateOptions`, `Library::date_settings(..)` | §11.1.2 CreateDateTimeFormat after the options are read: what is written if none is asked for, how hours are counted, and the pattern |
| `Library::date_parts(..)`, `date_range_parts(..)` | §11.5: a time value, or a range, in the calendar and time zone of the settings. Calendars: `gregory`, `iso8601`, `buddhist`, `persian` and `roc` |
| `resolved_fields(pattern)` | §11.3.2: the fields of a pattern with their forms, for resolvedOptions |
| `Library::take_work()` | What was read and chosen since it was last asked, for an engine that charges a script for it |
| `is_type`, `is_currency`, `is_unit` | Whether an option's text has the form that the standard asks for |

To choose a pattern takes longer than to write a date by it, and `toLocaleDateString` asks for one at each call. So the library keeps the sixteen that were chosen
last.

Every function ends and does not panic (`#![total]`), and none does more than allocate (`specs/Allows.antt`).
