import argparse
import json

from app.core.config import get_settings
from app.db.session import get_session_factory
from app.services.storage_service import LocalStorageService


def main(argv=None):
    parser = argparse.ArgumentParser(description='Inspect temporary uploads and durable note deletion jobs; default dry-run')
    parser.add_argument('--apply',action='store_true',help='Clean expired uploads, repair manifests and retry note image deletion jobs')
    args = parser.parse_args(argv)
    with get_session_factory()() as session:
        result = LocalStorageService(get_settings()).cleanup(session,apply=args.apply)
    print(json.dumps({'apply':args.apply,**result}))
    return 1 if result['errors'] else 0


if __name__ == '__main__':
    raise SystemExit(main())
