if __name__ == '__main__':
    import sys
    from .cli import COMMANDS
    if len(sys.argv) > 1 and sys.argv[1] == '--cli':
        from .cli import main
        raise SystemExit(main(sys.argv[2:]))
    if len(sys.argv) > 1 and sys.argv[1] in COMMANDS:
        from .cli import main
    else:
        from .gui import main
    raise SystemExit(main())
