"""Local PDF inspection. `python -m moneta_ingest <path>` writes nothing to disk."""

import sys

from moneta_ingest.inspect_pdf import main

if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
