# js_regexp

The regular expressions of the JavaScript engine: ECMA-262 2026 §22.2 patterns, with Annex B.1.2, compiled to a
program and matched by a backtracking matcher that counts its steps. It is a leaf crate: it never calls user code,
and it knows nothing of RegExp objects, `lastIndex` or the RegExp builtins, which the engine's main crate builds on
it.

## Contract

The engine calls these, and nothing else. Strings are UTF-16 code units (`&[u16]`), as the engine holds them.

| Item | Meaning |
|---|---|
| `Flags` | `has_indices` (d), `global` (g), `ignore_case` (i), `multiline` (m), `dot_all` (s), `unicode` (u), `unicode_sets` (v), `sticky` (y). |
| `parse_flags(flags: &[u16]) -> Result<Flags, Error>` | The flags of a literal or of `RegExp(p, f)`: each of `dgimsuvy` at most once, and not `u` with `v`; anything else is an error. |
| `compile(pattern: &[u16], flags: Flags) -> Result<Program, Error>` | Parses `pattern` by the grammar that the flags select (§22.2.1: `[UnicodeMode]` for u or v, `[UnicodeSetsMode]` for v, `[NamedCaptureGroups]` always in Unicode mode and otherwise when the pattern has a group name, Annex B.1.2's extended grammar outside Unicode mode), applies every early error of §22.2.1.1 and B.1.2.1, and compiles it. |
| `Error` | `at` (the code unit index where the pattern is wrong) and a problem enum precise enough for a SyntaxError message. |
| `Program` | The compiled pattern: `group_count()` (the capturing groups, not counting group 0) and `group_names()`: each group name with the indices of the groups that carry it, in order of first appearance (duplicate names stand in different alternatives, §22.2.1.1). |
| `execute(program: &Program, input: &[u16], start: usize, steps: &mut u64) -> Outcome` | RegExpBuiltinExec's matcher call (§22.2.7.2) at index `start` of `input`: it does not search forward from `start`, since the engine's loop over `lastIndex` does. Each step of the matcher lowers `steps` by one. |
| `Outcome` | `Match(captures)`, where `captures[0]` is the whole match and `captures[n]` group n, each `Some((start, end))` or `None`; `Failure`; or `OutOfSteps` when `steps` reached 0, which the engine turns into its fuel error. |

`steps` is the task's fuel (docs/specification.md §11: 10 million per task), so a catastrophic pattern ends the task
cleanly instead of running on.

## What it implements

- Disjunction, alternatives, assertions `^ $ \b \B`, lookahead and lookbehind (matched backwards, §22.2.2.4),
  quantifiers greedy and lazy with `{n,m}` bounds, the empty-check of §22.2.2.3.1 RepeatMatcher, and capture
  resetting on each iteration.
- Groups: capturing, named, non-capturing, and modifiers `(?ims-ims:…)` (§22.2.2.3, ES2025).
- Atom escapes: `\d \D \s \S \w \W` (with the Unicode-mode and ignore-case `\w` of §22.2.2.9.3), control,
  hexadecimal, `\u` with surrogate pairs and `\u{…}` in Unicode mode, identity escapes by mode, backreferences by
  number and by name (all groups of a duplicated name), and Annex B legacy octal and `\c` forms.
- Character classes, with ranges, and in v mode the set notation: nested classes, `--` difference, `&&`
  intersection, `\q{…}` string literals, and properties of strings.
- `\p{…}` and `\P{…}`: General_Category, Script and Script_Extensions by name or alias, the binary properties of
  §22.2.2.9 table 67, and in v mode the properties of strings of table 68, all from UCD 17.0.0 (the decision and
  its reason are in docs/trust-register.md).
- Case-insensitive matching by Canonicalize (§22.2.2.7.3): simple case folding (CaseFolding.txt statuses C and S)
  in Unicode mode, and otherwise the single-code-unit `toUppercase` rule.
- Matching by code unit, or by code point in Unicode mode.

## Tables

Its Unicode tables are generated Rattle source, made by a Python script under `tables/` from deps.lock's
`@unicode17-*` repositories (property value aliases, UnicodeData, Scripts, ScriptExtensions, PropList,
DerivedCoreProperties, DerivedNormalizationProps for Changes_When_NFKC_Casefolded, DerivedBinaryProperties, emoji
data and sequences, CaseFolding, SpecialCasing), with an `sh_test` that regenerates them and compares, as
`crates/js/unicode/tables` does.

## Proof and tests

The crate is `#![total]` and builds
[proved](../../../docs/trust-register.md#what-proved-means). The matcher keeps its backtracking on an explicit stack, not by
recursion through function pointers, and its loops end by the step budget. The parser's recursion lowers a depth
budget. `#[test]` functions cover each construct above with expected captures, and each was shown to fail on a bug
planted in the code it covers.
