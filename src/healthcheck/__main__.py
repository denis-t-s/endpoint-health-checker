"""Allow `python -m healthcheck ...`."""

import sys

from .cli import main

sys.exit(main())
