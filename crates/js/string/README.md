# js_string

The Unicode text operations of the JavaScript engine's String builtins that need Unicode's data: full case
mapping, normalization, well-formedness, and the locale-neutral comparison of `localeCompare`. It is a leaf crate: it
never calls user code.

## Contract

Strings are UTF-16 code units (`&[u16]`), as the engine holds them; a lone surrogate is a code point of its own
and passes through every operation unchanged.

| Item | ECMA-262 2026 |
|---|---|
| `to_upper_case(units) -> Vec<u16>`, `to_lower_case(units) -> Vec<u16>` | String.prototype.toUpperCase and toLowerCase (§22.1.3.30, .28): Unicode Default Case Conversion with the full mappings, SpecialCasing's unconditional ones and, for lowercase, the Final_Sigma condition, its one language-insensitive conditional mapping. Final_Sigma passes over every Case_Ignorable code point, even one that is also Cased such as U+0345, as Test262's toLowerCase/special_casing_conditional.js requires. toLocaleUpperCase and toLocaleLowerCase use the same, being locale-neutral. |
| `Form` and `normalize(units, form) -> Vec<u16>` | String.prototype.normalize (§22.1.3.15): NFC, NFD, NFKC and NFKD by UAX #15 (decomposition, canonical ordering, canonical composition with Full_Composition_Exclusion, Hangul by algorithm). |
| `is_well_formed(units) -> bool`, `to_well_formed(units) -> Vec<u16>` | String.prototype.isWellFormed and toWellFormed (§22.1.3.10, .32): a lone surrogate becomes U+FFFD. |
| `locale_compare(a, b) -> Ordering` | String.prototype.localeCompare (§22.1.3.12) without ECMA-402: an order that is consistent and total, and that holds canonically equivalent strings equal, as the clause requires (compare the NFD forms by code point). |

## Tables

Its tables are generated Rattle source, made by a Python script under `tables/` from deps.lock's `@unicode17-*`
repositories (UnicodeData for simple mappings, decompositions and combining classes, SpecialCasing, DerivedCoreProperties for
Cased and Case_Ignorable, DerivedNormalizationProps for Full_Composition_Exclusion), with an `sh_test` that
regenerates them and compares, as `crates/js/unicode/tables` and `crates/js/regexp/tables` do. UCD 17.0.0 is the
engine's version; docs/trust-register.md records why.

## Proof and tests

The crate is `#![total]` and builds
[proved](../../../docs/trust-register.md#what-proved-means). `is_well_formed` and `to_well_formed` are proved to equal
`specs/Lib.antt`'s `well_formed` and `well_formed_units`, which read the code units by CodePointAt as §6.1.4.2 and
§22.1.3.32 do; the other operations are proved safe and terminating. `#[test]` functions cover each mapping kind (simple, SpecialCasing's
expansions such as ß and İ, Final_Sigma in and out of context), each normalization form on composed, decomposed,
reordered and Hangul text and on Unicode's NormalizationTest cases that Test262 uses, lone surrogates, and
canonical equivalence in `locale_compare`; each was shown to fail on a bug planted in the code it covers.
