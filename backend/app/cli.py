"""Beheerscommando's.

Eerste beheerder aanmaken:
    python -m app.cli create-admin --email nico@bedrijf.be --name Nico
Gebruikers tonen:
    python -m app.cli users
Wachtwoord opnieuw instellen (en account weer actief maken):
    python -m app.cli reset-password --email nico@bedrijf.be
"""

import argparse
import getpass
import sys

from sqlalchemy import select

from .db import SessionLocal
from .models import User
from .security import hash_password


def _ask_password() -> str | None:
    if not sys.stdin.isatty():
        print(
            "Dit commando moet een wachtwoord vragen en werkt niet in PowerShell ISE. "
            "Gebruik het gewone venster Windows PowerShell of de Opdrachtprompt.",
            file=sys.stderr,
        )
        return None
    password = getpass.getpass("Wachtwoord (min. 10 tekens): ")
    if len(password) < 10:
        print("Wachtwoord is te kort.", file=sys.stderr)
        return None
    if password != getpass.getpass("Herhaal wachtwoord: "):
        print("Wachtwoorden verschillen.", file=sys.stderr)
        return None
    return password


def list_users() -> int:
    with SessionLocal() as db:
        for u in db.scalars(select(User).order_by(User.email)):
            print(f"{u.email:40} {u.auth_source:6} {'beheerder' if u.is_admin else '':10} {'actief' if u.is_active else 'UIT'}")
    return 0


def reset_password(email: str) -> int:
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == email.strip().lower()))
        if user is None:
            print("Geen gebruiker met dit e-mailadres. Bekijk de lijst met: python -m app.cli users", file=sys.stderr)
            return 1
        password = _ask_password()
        if password is None:
            return 1
        user.password_hash = hash_password(password)
        user.auth_source = "local"
        user.is_active = True
        db.commit()
    print(f"Wachtwoord van {email} is aangepast.")
    return 0


def create_admin(email: str, name: str) -> int:
    password = _ask_password()
    if password is None:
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
    sub.add_parser("users", help="Toon alle gebruikers")
    p = sub.add_parser("reset-password", help="Stel een nieuw wachtwoord in")
    p.add_argument("--email", required=True)
    args = parser.parse_args()
    if args.cmd == "create-admin":
        return create_admin(args.email, args.name)
    if args.cmd == "users":
        return list_users()
    if args.cmd == "reset-password":
        return reset_password(args.email)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
