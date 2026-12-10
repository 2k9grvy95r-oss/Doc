"""Beheerscommando's.

Eerste beheerder aanmaken:
    python -m app.cli create-admin --email nico@bedrijf.be --name Nico
Gebruikers tonen:
    python -m app.cli users
Wachtwoord opnieuw instellen (en account weer actief maken):
    python -m app.cli reset-password --email nico@bedrijf.be
Een netwerkmap in het archief zetten (eerst proberen met --proef):
    python -m app.cli importeer "\\\\server\\share\\CMR" --soort cmr --afdeling vervoer --proef
"""

import argparse
import getpass
import sys
from pathlib import Path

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


def import_archive(args) -> int:
    from .archive import ArchiveError
    from .archive_import import import_folder

    print(f"{'Proef: niets wordt bewaard. ' if args.proef else ''}Map {args.map} -> soort {args.soort}"
          f"{', afdeling ' + args.afdeling if args.afdeling else ''}")
    try:
        r = import_folder(SessionLocal, args.map, args.soort, args.afdeling, args.koppel_map, dry_run=args.proef)
    except ArchiveError as exc:
        print(exc, file=sys.stderr)
        return 1
    print(f"Nieuw: {r.new}  Nieuwe versies: {r.versions}  Al overgezet: {r.unchanged}  "
          f"Overgeslagen: {len(r.skipped)}  Fouten: {len(r.errors)}")
    for line in r.skipped[:50]:
        print("  overgeslagen:", line)
    for line in r.errors[:50]:
        print("  FOUT:", line, file=sys.stderr)
    return 0 if not r.errors else 2


def import_planning_excel(args) -> int:
    from .planning_import import import_planning

    path = Path(args.bestand)
    if not path.is_file():
        print(f"Bestand niet gevonden: {path}", file=sys.stderr)
        return 1
    with SessionLocal() as db:
        import_planning(db, path)
        if args.proef:
            db.rollback()
            print("Proef: niets bewaard.")
        else:
            db.commit()
            print("Bewaard.")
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
    p = sub.add_parser("importeer", help="Zet een netwerkmap in het archief (de map zelf blijft ongewijzigd)")
    p.add_argument("map", help="Volledig pad, bv. \\\\server\\share\\CMR")
    p.add_argument("--soort", required=True, help="foto, technische_fiche, doc, cmr, zendnota, factuur, certificaat, ander")
    p.add_argument("--afdeling", default="", help="verkoop, aankoop, boekhouding, productieplanning, "
                                                   "vertegenwoordigers, magazijn, vervoer, kwaliteit")
    p.add_argument("--koppel-map", default="", help="koppel aan de naam van de eerste submap: artikel, klant, "
                                                    "leverancier, order of zending")
    p.add_argument("--proef", action="store_true", help="enkel tellen, niets bewaren")
    p = sub.add_parser("importeer-planning", help="Neem de planning-Excel van Tunis eenmalig over in de app")
    p.add_argument("bestand", help="Pad naar de Excel, bv. C:\\temp\\planning.xlsx")
    p.add_argument("--proef", action="store_true", help="enkel tonen wat er zou gebeuren, niets bewaren")
    args = parser.parse_args()
    if args.cmd == "create-admin":
        return create_admin(args.email, args.name)
    if args.cmd == "users":
        return list_users()
    if args.cmd == "reset-password":
        return reset_password(args.email)
    if args.cmd == "importeer":
        return import_archive(args)
    if args.cmd == "importeer-planning":
        return import_planning_excel(args)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
