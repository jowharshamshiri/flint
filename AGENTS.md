# Working on flint

flint is written in Rattle, whose contracts and proofs are in AnTT (docs/specification.md §5). Neither is Rust, Lean
or Agda: read the matching skill before you write any.

| To write | Read |
|---|---|
| Rattle code, contracts or proofs (`.rt` files, `specs/`, `proofs/`) | [.claude/skills/rattle/SKILL.md](.claude/skills/rattle/SKILL.md), then the one below |
| AnTT definitions or proofs (`.antt` files) | [.claude/skills/antt/SKILL.md](.claude/skills/antt/SKILL.md) |

The skills are upstream Rattle's, copied unchanged from `toolchain/rattle/skills`. Their paths start at the root of
Rattle's repository, which is `toolchain/rattle/` here; flint's `MODULE.bazel` names `toolchain/rattle/rattle` in its
`local_path_override`.

flint's crates are built, tested and verified with `rack` in their folders (docs/rack.md). Build the rest, the native programs, the
runtime and the programs of `tests/`, with `scripts/bazel` from flint's root, after `scripts/bootstrap.sh` has set up the toolchain: it installs
Rattle's compiler (`toolchain/rattle/rattle/build/rattle`) from the fork's release of the pinned commit. Every
can comes from `rack.lock`, every other dependency from `deps.lock`.

A file ported, generated or copied from outside code or data says so in its head, and THIRD-PARTY-NOTICES.md lists it
under its source, with the licence text in `licenses/`; `tests/notices/notices_test.sh` checks both.
