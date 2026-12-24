"""The release that this checkout builds."""

# Its version (docs/specification.md §8.1, §13), which the programs say, and the archive's name has. scripts/lib.sh reads it from here.
# schemas/wire-v1.json has it too, and tests/release/release_test.sh fails where the two differ. version.txt is another number, the
# build's, which the release's manifest has.
RELEASE = "1.0.0"
