"""Register or inspect the installation's external Great Library runtime package."""
import argparse
import json
from pathlib import Path
from main_computer.web_studio_glr_binding import inspect, register

ROOT = Path(__file__).resolve().parents[1]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='operation', required=True)
    command = sub.add_parser('register')
    command.add_argument('--path', required=True, help='Absolute external great-library-runtime directory')
    command.add_argument('--write', action='store_true', help='Persist the validated binding; otherwise dry run')
    sub.add_parser('inspect')
    args = parser.parse_args(argv)
    try:
        result = register(ROOT, args.path, write=args.write) if args.operation == 'register' else inspect(ROOT)
    except (OSError, ValueError) as exc:
        parser.exit(1, str(exc)+'\n')
    print(json.dumps(result, indent=2))
    return int(result['status'] == 'unavailable')


if __name__ == '__main__':
    raise SystemExit(main())
