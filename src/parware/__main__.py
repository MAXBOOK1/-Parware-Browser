"""Run the Phase 1 local WebEngine probe or print diagnostics."""

import argparse
import json
import sys


def main() -> int:
    parser = argparse.ArgumentParser(description="Parware Phase 1 compatibility probe")
    parser.add_argument("--diagnostics", action="store_true", help="print runtime diagnostics")
    args = parser.parse_args()
    if args.diagnostics:
        from .diagnostics import collect_diagnostics
        report = collect_diagnostics()
        print(json.dumps(report, indent=2, ensure_ascii=False))
        return 1 if report["errors"] else 0
    try:
        from .app import run
        return run()
    except Exception as exc:
        print(f"Parware could not start: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
