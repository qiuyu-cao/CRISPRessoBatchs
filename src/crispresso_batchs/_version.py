"""Single source of truth for the package version.

``pyproject.toml`` reads this value at build time, ``crispressobatchs --version``
reads it at runtime, and every run manifest records it, so a result directory
can always be traced back to the code that produced it.
"""

__version__ = "2.1.0"