"""Desktop, frozen self-test and explicit command-line entry points."""
from __future__ import annotations

import argparse
import sys

from recipe_studio import __version__


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == '--version':
        print(__version__)
        return 0
    if argv and argv[0] == '--cli':
        from recipe_studio.cli import main as cli_main
        return cli_main(argv[1:])
    if argv and argv[0] == '--self-test':
        parser = argparse.ArgumentParser()
        parser.add_argument('--self-test', action='store_true')
        parser.add_argument('--output', required=True)
        args = parser.parse_args(argv)
        from recipe_studio.gui import self_test
        return self_test(args.output)
    if argv:
        from recipe_studio.cli import main as cli_main
        return cli_main(argv)
    from recipe_studio.gui import run
    return run()


if __name__ == '__main__':
    raise SystemExit(main())
