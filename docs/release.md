# Making a release

A release is two archives that anyone can build again from its commit, and the maintainer's signature on their digests.

## Before you start

- A checkout that `scripts/bootstrap.sh` has set up ([bootstrap.md](bootstrap.md)), without uncommitted changes.
- `zstd` and `openssl` on the host, for the package's tests and for verifying.
- The maintainer's Ed25519 key, on another machine than the one that builds.

## Give it its version

A release's version is `RELEASE` in `bazel/release.bzl`, and its tag is `v` and that version. It is the number that `version.txt` has at a commit that is
proved and tested, so nobody chooses it:

1. Prove and test the commit that is to be released: `scripts/build.sh --release` and `scripts/test.sh --all`.
2. Give flint the number of that commit:

   ```sh
   scripts/release.sh "$(cat version.txt)"
   ```

   The script writes it to `bazel/release.bzl`, to `crates/flint/rack.toml`, to `release.rt` of the supervisor and of the worker, to `schemas/wire-v1.json` and
   to the documents, which `//tests/release:release_test` holds to one another. Then it writes `crates/flint/native/sources.txt` and `rack.lock` anew.
3. Prove these two programs again, and check that nothing says another version. No other crate has it, so nothing else is proved again:

   ```sh
   scripts/programs.sh
   scripts/bazel test //tests/release:release_test
   ```
4. Commit, and tag that commit: `git tag -a vVERSION -m "flint VERSION"`.

The commit raises `version.txt` by itself. That number stays the build's, which the manifest has beside the release's.

## Make the archives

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

## Check that it builds the same again

The archives hold no time, user, path or order of the host that built them. In a second checkout of the same commit, with a `FLINT_CACHE` of its
own, run `scripts/bootstrap.sh` and `scripts/package.sh`, and compare:

```sh
diff dist/flint-0.1106.90194-linux-x86_64.manifest.json ../again/dist/flint-0.1106.90194-linux-x86_64.manifest.json
```

The `.sha256` files have to be equal as well.

## The sources of brotli and woff2

brotli and woff2 publish no source archives, so `deps.lock` names their Git trees. `rack install` takes a tar of each from the release instead:
`crates/flint/native/sources.txt` names them at the address of this release, and nobody can install its flint until they are there. Make them, and publish
both with the release under the names that they have:

```sh
scripts/source-tars.sh
```

It writes `dist/brotli-VERSION.tar` and `dist/woff2-VERSION.tar`, made anew from the two repositories, and fails unless each has the SHA-256 that
`deps.lock` records.

## Sign

Sign on the machine that has the key. Copy the `.sha256` files there, and bring the `.sig` files back:

```sh
for archive in flint-0.1106.90194-linux-x86_64 flint-0.1106.90194-relink-linux-x86_64; do
  openssl pkeyutl -sign -inkey flint-release.key -rawin -in $archive.tar.zst.sha256 -out $archive.tar.zst.sig
done
```

No script of flint reads the key. Publish the public key by another way than the archives.

## Verify

```sh
FLINT_PUBLIC_KEY=flint-release.pem scripts/verify.sh dist/flint-0.1106.90194-linux-x86_64.tar.zst
```

`verify.sh` runs nothing of the archive. It checks the signature, the digest, every file against the manifest, and the sizes that the
specification allows. For an archive that you built and did not sign, give `--unsigned` in place of the key.
