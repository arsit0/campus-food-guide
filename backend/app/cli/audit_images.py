"""Read-only storage and five-table integrity inventory."""
import argparse
import json

from app.core.config import get_settings
from app.db.session import get_session_factory
from app.services.image_audit import inventory
from app.services.storage_service import LocalStorageService


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args(argv)
    try:
        storage = LocalStorageService(get_settings(), read_only=True)
        with get_session_factory()() as session:
            result = inventory(session, storage)
    except Exception:
        print(json.dumps(dict(errors=1, counts={'inspection_failed': 1}, issues=[], summary={})))
        return 2
    print(json.dumps(result, sort_keys=True))
    return int(bool(result['errors']))


if __name__ == '__main__':
    raise SystemExit(main())
