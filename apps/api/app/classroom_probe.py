"""Run a read-only Classroom probe for one course per school account."""

import argparse
from collections import Counter
from collections.abc import Callable
from getpass import GetPassWarning, getpass
from sys import stdout
from typing import TextIO
from warnings import catch_warnings, simplefilter

from .classroom import ClassroomPost, ClassroomReader, ClassroomReadError


def read_course(course_id: str, access_token: str) -> list[ClassroomPost]:
    return ClassroomReader(course_id, access_token).read_posts()


def hidden_input(prompt: str) -> str:
    with catch_warnings():
        simplefilter("error", GetPassWarning)
        return getpass(prompt).strip()


def run_probe(
    account_count: int,
    *,
    read_input: Callable[[str], str],
    read_posts: Callable[[str, str], list[ClassroomPost]],
    output: TextIO,
) -> int:
    completed = 0
    for number in range(1, account_count + 1):
        print(f"Account {number}/{account_count}", file=output, flush=True)
        try:
            course_id = read_input("Classroom API course ID: ")
            access_token = read_input("Temporary Google access token: ")
            try:
                posts = read_posts(course_id, access_token)
            finally:
                del access_token
        except (GetPassWarning, EOFError, KeyboardInterrupt):
            print("Probe stopped. A terminal with hidden input is required.", file=output)
            return 1
        except (ValueError, ClassroomReadError):
            print("Read failed. Check the course ID, account access, and OAuth scopes.", file=output)
            continue

        counts = Counter(post.kind for post in posts)
        completed += 1
        print("Read succeeded", file=output)
        for kind in ("announcement", "coursework", "material"):
            print(f"  {kind}: {counts[kind]}", file=output)
        print(f"  Posts with source links: {sum(bool(p.link) for p in posts)}", file=output)
        print(f"  Posts with creation times: {sum(bool(p.created_at) for p in posts)}", file=output)
        print(f"  Posts with scheduled times: {sum(bool(p.scheduled_at) for p in posts)}", file=output)

    print(f"Successful reads: {completed}/{account_count}", file=output)
    return 0 if completed == account_count else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--accounts", type=int, choices=range(1, 5), default=3)
    args = parser.parse_args()
    return run_probe(
        args.accounts, read_input=hidden_input, read_posts=read_course, output=stdout
    )


if __name__ == "__main__":
    raise SystemExit(main())
