"""Functies (apps) die per AD-groep of per gebruiker aan of uit staan.

Regels:
- Beheerders hebben altijd alles (zo kan niemand zichzelf buitensluiten). Gebruikers en
  functies beheren kan enkel een beheerder (AD-groep DocApp-beheerders of vinkje bij de gebruiker).
- Een eigen keuze voor een gebruiker wint van zijn groepen.
- Anders staat een functie aan als ze aan staat voor "Alle gebruikers" of voor een van
  zijn AD-groepen. Zonder instelling staat elke functie aan voor iedereen; afdelingen staan
  standaard uit.
"""

from __future__ import annotations

import json

from fastapi import Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from .db import get_db
from .models import FeatureGrant, User
from .security import get_current_user

ALL_USERS = "*"

FEATURES: list[dict] = [
    {"key": "dashboard", "name": "Dashboard"},
    {"key": "zonder_doc", "name": "Artikels zonder DoC", "tile": True},
    {"key": "dossiers", "name": "Dossiers"},
    {"key": "regelgeving", "name": "Regelgeving"},
    {"key": "artikels", "name": "Artikels"},
    {"key": "sjablonen", "name": "Sjablonen"},
    {"key": "archief", "name": "Documentenarchief"},
    {"key": "facturen", "name": "Facturen goedkeuren"},
]
# Afdelingen: wie bij een afdeling hoort, ziet haar dashboard en haar documenten in het archief.
# Standaard staat geen enkele afdeling aan; de beheerder vinkt ze aan per gebruiker of AD-groep.
DEPARTMENT_FEATURES: list[dict] = [
    {"key": f"afd_{k}", "name": name, "department": k}
    for k, name in [("verkoop", "Verkoop"), ("aankoop", "Aankoop"), ("boekhouding", "Boekhouding"),
                    ("productieplanning", "Productieplanning"), ("vertegenwoordigers", "Vertegenwoordigers"),
                    ("magazijn", "Magazijn"), ("vervoer", "Vervoer"), ("kwaliteit", "Kwaliteit")]
]
ALL_FEATURES = FEATURES + DEPARTMENT_FEATURES
KEYS = [f["key"] for f in ALL_FEATURES]


def default_for_all(feature: str) -> bool:
    return not feature.startswith("afd_")


def departments_of(allowed: dict[str, bool]) -> set[str]:
    return {f["department"] for f in DEPARTMENT_FEATURES if allowed.get(f["key"])}


def user_groups(user: User) -> list[str]:
    try:
        return [str(g) for g in json.loads(user.ad_groups or "[]")]
    except ValueError:
        return []


def grants(db: Session) -> list[FeatureGrant]:
    return list(db.scalars(select(FeatureGrant)))


def group_value(rows: list[FeatureGrant], group: str, feature: str) -> bool | None:
    for g in rows:
        if g.subject_type == "group" and g.subject == group and g.feature == feature:
            return g.enabled
    return default_for_all(feature) if group == ALL_USERS else None


def from_groups(rows: list[FeatureGrant], user: User, feature: str) -> bool:
    groups = {ALL_USERS, *(g.lower() for g in user_groups(user))}
    for group in {r.subject for r in rows if r.subject_type == "group"} | {ALL_USERS}:
        if group.lower() in groups and group_value(rows, group, feature):
            return True
    return False


def user_override(rows: list[FeatureGrant], user: User, feature: str) -> bool | None:
    for g in rows:
        if g.subject_type == "user" and g.subject == str(user.id) and g.feature == feature:
            return g.enabled
    return None


def effective(db: Session, user: User, rows: list[FeatureGrant] | None = None) -> dict[str, bool]:
    rows = grants(db) if rows is None else rows
    out = {}
    for key in KEYS:
        if user.is_admin:
            out[key] = True
            continue
        own = user_override(rows, user, key)
        out[key] = own if own is not None else from_groups(rows, user, key)
    return out


def require_feature(*keys: str):
    """Toegang als minstens één van deze functies aan staat voor de gebruiker."""

    def check(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> User:
        allowed = effective(db, user)
        if not any(allowed.get(k) for k in keys):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Deze functie staat niet aan voor jou")
        return user

    return check
