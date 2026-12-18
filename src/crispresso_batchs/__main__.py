"""Allow ``python -m crispresso_batchs``."""

import sys

from .cli import main

if __name__ == "__main__":
    sys.exit(main())