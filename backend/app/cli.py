"""Beheerscommando's.

Eerste beheerder aanmaken:
    python -m app.cli create-admin --email nico@bedrijf.be --name Nico
"""

import argparse
import getpass
import sys

from sqlalchemy import select

from .db import SessionLocal
from .models import User
from .security import hash_password


def create_admin(email: str, name: str) -> int:
    if not sys.stdin.isatty():
        print(
            "Dit commando moet een wachtwoord vragen en werkt niet in PowerShell ISE. "
            "Gebruik het gewone venster Windows PowerShell of de Opdrachtprompt.",
            file=sys.stderr,
        )
        return 1
    password = getpass.getpass("Wachtwoord (min. 10 tekens): ")
    if len(password) < 10:
        print("Wachtwoord is te kort.", file=sys.stderr)
        return 1
    if password != getpass.getpass("Herhaal wachtwoord: "):
        print("Wachtwoorden verschillen.", file=sys.stderr)
        return 1
    with SessionLocal() as db:
        email = email.strip().lower()
        if db.scalar(select(User).where(User.email == email)):
            print("Deze gebruiker bestaat al.", file=sys.stderr)
            return 1
        db.add(User(email=email, name=name, password_hash=hash_password(password), is_admin=True))
        db.commit()
    print(f"Beheerder {email} aangemaakt.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("create-admin", help="Maak een beheerder aan")
    p.add_argument("--email", required=True)
    p.add_argument("--name", required=True)
    args = parser.parse_args()
    if args.cmd == "create-admin":
        return create_admin(args.email, args.name)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
