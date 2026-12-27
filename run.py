"""Development launcher (console attached). Use run.pyw or the built exe for normal use."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from terabox_sync.app import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
