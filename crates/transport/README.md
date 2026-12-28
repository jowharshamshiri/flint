# transport

The network broker's logic (docs/specification.md §6, §8.3, §12 S02): requests, redirects, credentials, the cache, and what the network
helper's replies mean.

The release that Flint says it is, in `flint --version` and to servers, is the macro `release!` of `src/exchange.rt`, which has to be
`RELEASE` of `bazel/release.bzl`: `//tests/release:release_test` compares them.

rack builds, tests and verifies it ([docs/rack.md](../../docs/rack.md)).
