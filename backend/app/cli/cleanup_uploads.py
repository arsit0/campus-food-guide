import argparse
import json

from app.core.config import get_settings
from app.db.session import get_session_factory
from app.services.note_image_deletions import deletion_metrics
from app.services.storage_service import LocalStorageService, DIRECTORY_FSYNC_SUPPORTED


def main(argv=None):
    parser = argparse.ArgumentParser(description='Inspect temporary uploads and durable note deletion jobs; default dry-run')
    parser.add_argument('--apply',action='store_true',help='Clean expired uploads, repair manifests and retry note image deletion jobs')
    args = parser.parse_args(argv)
    try:
        storage = LocalStorageService(get_settings(), read_only=not args.apply)
        with get_session_factory()() as session:
            result = storage.cleanup(session, apply=args.apply)
    except Exception:
        # Do not expose connection strings or server paths through tracebacks.
        result = dict(candidates=0, deleted=0, repaired=0, errors=1, inspection_failed=True)
    print(json.dumps({'apply': args.apply, 'directory_fsync_supported': DIRECTORY_FSYNC_SUPPORTED,
                      **deletion_metrics(), **result}))
    return 1 if result['errors'] else 0


if __name__ == '__main__':
    raise SystemExit(main())
