#!/bin/bash
# The lines of the page workers (docs/interfaces.md, "Processes"; the launcher boundary): four workers have four sets of them, none reads or
# writes another's, and a set is lent again only once its worker is ended and it is empty. The runtime's supervisor (tests/children/lending.c)
# starts the workers, and each of those (tests/children/echoing.c) gives back what it reads.
#
#   lines_test.sh RUNTIME_FLINT
source "$(dirname "$0")/harness.sh"
plain_config "$work/flint.json"
"$1" run --config "$work/flint.json" 2> "$STDERR_FILE" || fail "lines: exited with $?"
echo "PASS lines"
