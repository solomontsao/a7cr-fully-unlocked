"""Desktop entry point; plain startup opens an entirely offline workspace."""
from .cli import main


if __name__ == '__main__':
    raise SystemExit(main())
