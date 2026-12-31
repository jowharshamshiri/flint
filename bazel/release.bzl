"""The release that this checkout builds."""

# Its version (docs/specification.md §8.1, §13), which the programs say, and the archive's name has. scripts/lib.sh reads it from here.
# scripts/release.sh changes it, here and wherever else it is said, and tests/release/release_test.sh fails where one differs. version.txt
# is another number, the build's, which the release's manifest has.
RELEASE = "0.1157.77171"
