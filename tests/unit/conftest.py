"""Service and kernel APIs are available only to the Ubuntu test suite."""

import sys

collect_ignore = [] if sys.platform == "linux" else ["linux"]
