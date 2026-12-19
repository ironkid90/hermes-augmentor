"""Local operator only. One UTF-8 JSON object on stdin. Never expose as a worker tool."""
import argparse
import json
import sys
from .config import Denied, unique
from .core import run


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data', required=True, help='absolute private directory with settings.json')
    args = parser.parse_args()
    try:
        raw = sys.stdin.buffer.read(32769)
        if len(raw) > 32768:
            raise ValueError()
        request = json.loads(raw.decode('utf-8-sig'), object_pairs_hook=unique)
        result = run(args.data, request)
    except (Denied, ValueError, RecursionError):
        result = dict(ok=False, error='invalid_request')
    print(json.dumps(result, separators=(',', ':')))
    return 0 if result['ok'] else 2


if __name__ == '__main__':
    sys.exit(main())
