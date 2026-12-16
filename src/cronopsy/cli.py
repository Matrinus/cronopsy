"""cronopsy command-line entry point (Z1 skeleton: only --version)."""

import argparse
import sys

from cronopsy import __version__


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="cronopsy", add_help=False)
    parser.add_argument("--version", action="store_true")
    args = parser.parse_args(argv)
    if args.version:
        print(f"cronopsy {__version__}")
        return 0
    print("cronopsy: error: no arguments given", file=sys.stderr)
    return 2
