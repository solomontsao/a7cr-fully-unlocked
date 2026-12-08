"""Frozen GUI entrypoint; the same main is used by python -m bin_studio."""
from bin_studio.gui import main

if __name__ == '__main__':
    raise SystemExit(main())
