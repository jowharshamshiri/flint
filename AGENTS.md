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

Build with `scripts/bazel` from flint's root, after `scripts/bootstrap.sh` has built the toolchain
(`toolchain/rattle/rattle/build/rattle`), which takes hours. Every dependency comes from `deps.lock`.
