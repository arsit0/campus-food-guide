from getpass import getpass, GetPassWarning
import sys
import warnings

from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError

from app.db.session import get_session_factory
from app.schemas.admin_auth import AdminLoginRequest
from app.services.admin_auth_service import AdminAlreadyExists, AdminAuthService


def main(argv=None):
    if (sys.argv[1:] if argv is None else argv):
        print('This command accepts no arguments. Enter credentials interactively.', file=sys.stderr)
        return 2
    try:
        username = input('Username: ')
        # Refuse getpass's echoing fallback when the terminal cannot disable echo.
        with warnings.catch_warnings():
            warnings.simplefilter('error', GetPassWarning)
            password = getpass('Password: ')
            confirmation = getpass('Confirm password: ')
        if password != confirmation:
            print('Password confirmation does not match.', file=sys.stderr)
            return 2
        payload = AdminLoginRequest(username=username,password=password)
        with get_session_factory()() as session:
            user_id = AdminAuthService(session).initialize_admin(payload)
        print(f'Created administrator username={username} user_id={user_id}')
        return 0
    except (ValidationError, GetPassWarning):
        print('Invalid credentials or a non-echoing terminal is unavailable.', file=sys.stderr)
        return 2
    except (EOFError, KeyboardInterrupt):
        print('Cancelled.', file=sys.stderr)
        return 2
    except AdminAlreadyExists:
        print('Username already exists; no account was created.', file=sys.stderr)
        return 1
    except SQLAlchemyError:
        print('Administrator creation failed; no account was created.', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
