#!/bin/bash
# What a release's build is told of the commit that it is made from (Bazel's --workspace_status_command, from scripts/package.sh):
# the commit and its time, which the manifest and the SBOM have.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
echo "STABLE_FLINT_COMMIT $(git rev-parse HEAD)"
echo "STABLE_FLINT_COMMIT_TIME $(TZ=UTC git log -1 --format=%cd --date=format-local:%Y-%m-%dT%H:%M:%SZ)"
