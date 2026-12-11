"""Run offline workspace readiness checks without starting the runtime."""
import argparse
import asyncio
import json

from harness.application.readiness import local_report
from harness.core.config import load_config


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', help='Workspace root for the local configuration')
    args = parser.parse_args()
    try:
        report = asyncio.run(local_report(load_config(args.root)))
    except (OSError, ValueError):
        parser.exit(2, 'Setup configuration could not be read. Check the workspace root and local settings.\n')
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
