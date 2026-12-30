# Making a release

A release is a commit of flint with a tag: its version. `rack install` builds flint from it on each user's computer ([operator-guide.md](operator-guide.md#install)).

For a computer that has no compiler and no package manager, a release can be made into an archive to unpack as well: [the archive](#the-archive).

## Before you start

- A checkout that `scripts/bootstrap.sh` has set up ([bootstrap.md](bootstrap.md)), without uncommitted changes.
- `zstd` on the host, for the package's tests.

## Give it its version

A release's version is `RELEASE` in `bazel/release.bzl`, and its tag is `v` and that version. It is the number that `version.txt` has at a commit that is
proved and tested, so nobody chooses it:

1. Prove and test the commit that is to be released: `scripts/build.sh --release` and `scripts/test.sh --all`.
2. Give flint the number of that commit:

   ```sh
   scripts/release.sh "$(cat version.txt)"
   ```

   The script writes it to `bazel/release.bzl`, to `crates/flint/rack.toml`, to `release.rt` of the supervisor and of the worker, to `schemas/wire-v1.json` and
   to the documents, which `//tests/release:release_test` holds to one another. Then it has rack write `rack.lock` anew.
3. Prove these two programs again, and check that nothing says another version. No other crate has it, so nothing else is proved again:

   ```sh
   scripts/programs.sh
   scripts/bazel test //tests/release:release_test
   ```
4. Commit, and tag that commit: `git tag -a vVERSION -m "flint VERSION"`.
5. Push the commit and the tag. That is the release: a checkout of the tag is what `rack install --path crates/flint` takes.

The commit raises `version.txt` by itself. That number stays the build's, which the archive's manifest has beside the release's.

## The archive

The archive holds flint as it is built, to unpack and run, and the maintainer signs its digest. For it you also need `openssl`, and the maintainer's Ed25519 key, on
another machine than the one that builds.

### Make it

At the tagged commit:

```sh
scripts/package.sh
```

`dist/` then has:

| File | What it is |
|---|---|
| `flint-0.1106.90194-linux-x86_64.tar.zst` | The runtime, its documents, schemas, example, licences, SBOM and manifest |
| `flint-0.1106.90194-linux-x86_64.manifest.json` | The manifest that the archive holds: every file's SHA-256, the commit, the build's number, the toolchain |
| `flint-0.1106.90194-relink-linux-x86_64.tar.zst` | The objects, libraries and sources to link the native programs again with another glibc or FriBidi, as their licence asks |
| `*.tar.zst.sha256` | Each archive's digest |

Publish the two archives together: the first alone does not meet the LGPL.

### Check that it builds the same again

The archives hold no time, user, path or order of the host that built them. In a second checkout of the same commit, with a `FLINT_CACHE` of its
own, run `scripts/bootstrap.sh` and `scripts/package.sh`, and compare:

```sh
diff dist/flint-0.1106.90194-linux-x86_64.manifest.json ../again/dist/flint-0.1106.90194-linux-x86_64.manifest.json
```

The `.sha256` files have to be equal as well.

### Sign

Sign on the machine that has the key. Copy the `.sha256` files there, and bring the `.sig` files back:

```sh
for archive in flint-0.1106.90194-linux-x86_64 flint-0.1106.90194-relink-linux-x86_64; do
  openssl pkeyutl -sign -inkey flint-release.key -rawin -in $archive.tar.zst.sha256 -out $archive.tar.zst.sig
done
```

No script of flint reads the key. Publish the public key by another way than the archives.

### Verify

```sh
FLINT_PUBLIC_KEY=flint-release.pem scripts/verify.sh dist/flint-0.1106.90194-linux-x86_64.tar.zst
```

`verify.sh` runs nothing of the archive. It checks the signature, the digest, every file against the manifest, and the sizes that the
specification allows. For an archive that you built and did not sign, give `--unsigned` in place of the key.

Whoever is given the archive checks it so, with the public key that they got by another way:

```sh
sha256sum --check flint-0.1106.90194-linux-x86_64.tar.zst.sha256
openssl pkeyutl -verify -pubin -inkey flint-release.pem -rawin \
  -in flint-0.1106.90194-linux-x86_64.tar.zst.sha256 -sigfile flint-0.1106.90194-linux-x86_64.tar.zst.sig
```
