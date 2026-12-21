"""Fails unless every golden PNG of tests/goldens is what generate.py's reference writer draws of the case beside it
(`generate.py --check`, as a test that takes no arguments)."""

import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import generate  # noqa: E402

wrong = generate.stale()
if wrong:
    sys.exit("goldens_current.py: these goldens are not what generate.py draws: " + ", ".join(wrong))
print("%d goldens are what generate.py draws" % len(list(generate.cases())))
