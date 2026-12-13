"""Local operations only. No HTTP entry point."""
import argparse
import sys

from sqlalchemy.exc import SQLAlchemyError

from app.db.session import get_session_factory
from app.services.admin_auth_service import AdminAuthService, AdminNotFound


def main(argv=None):
    parser = argparse.ArgumentParser(description='Change one existing administrator access condition')
    parser.add_argument('action', choices=('disable', 'enable'))
    parser.add_argument('scope', choices=('credential', 'account', 'role'))
    parser.add_argument('user_id', type=int)
    args = parser.parse_args(argv)
    if not 1 <= args.user_id <= 18446744073709551615:
        parser.error('Invalid user_id')
    try:
        with get_session_factory()() as session:
            AdminAuthService(session).set_admin_access(
                args.user_id, args.scope, enabled=args.action == 'enable')
    except AdminNotFound:
        print('No administrator credential for this user_id.', file=sys.stderr)
        return 1
    except SQLAlchemyError:
        print('Administrator access change failed. Verify state before retrying.', file=sys.stderr)
        return 1
    print(f'{args.action} {args.scope} user_id={args.user_id}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
