"""List signed-in users and make one the administrator. Runs on the server machine only."""

import argparse
from collections.abc import Sequence
from sys import stdout
from typing import TextIO

from .auth import Auth
from .crypto import load_cipher
from .db import make_engine, make_session_factory


def _no_sign_in(token: str) -> dict:
    raise RuntimeError("The local command does not verify Google sign-ins.")


def local_auth() -> Auth:
    return Auth(
        client_id="local-command",
        verify_id_token=_no_sign_in,
        cipher=load_cipher(),
        sessions=make_session_factory(make_engine()),
    )


def main(argv: Sequence[str] | None = None, output: TextIO = stdout, auth: Auth | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list", help="List users, most recent sign-in first, with masked emails.")
    promote = commands.add_parser("promote", help="Make a user the administrator and end their sessions.")
    promote.add_argument("user_id", type=int)
    args = parser.parse_args(argv)
    auth = auth or local_auth()

    if args.command == "list":
        users = auth.list_users()
        if not users:
            print("No user has signed in yet.", file=output)
        for user in users:
            last = user.last_sign_in_at.isoformat(timespec="minutes") if user.last_sign_in_at else "never"
            print(f"{user.user_id}  {user.role:<6} {user.status:<8} {user.email}  last sign-in {last}", file=output)
        return 0

    try:
        auth.promote_to_admin(args.user_id)
    except LookupError:
        print(f"No user with ID {args.user_id}. Run the list command first.", file=output)
        return 1
    except PermissionError as error:
        print(str(error), file=output)
        return 1
    print(f"User {args.user_id} is now the administrator. Sign in again to get an administrator session.",
          file=output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
