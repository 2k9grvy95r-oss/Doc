from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..features import ALL_USERS, DEPARTMENT_FEATURES, FEATURES, KEYS, effective, from_groups, grants, group_value, user_groups, user_override
from ..models import FeatureGrant, User
from ..security import get_current_user, require_admin

router = APIRouter(prefix="/api/features", tags=["features"])


class GroupGrant(BaseModel):
    group: str = Field(min_length=1, max_length=255)
    feature: str
    enabled: bool


class UserGrant(BaseModel):
    user_id: int
    feature: str
    enabled: bool | None  # None = zoals de groep




def _feature(key: str) -> str:
    if key not in KEYS:
        raise HTTPException(status_code=400, detail=f"Onbekende functie {key}")
    return key


@router.get("/me")
def my_features(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> dict[str, bool]:
    return effective(db, user)


@router.get("/matrix", dependencies=[Depends(require_admin)])
def matrix(db: Session = Depends(get_db)):
    rows = grants(db)
    users = db.scalars(select(User).order_by(User.name)).all()
    names = sorted({r.subject for r in rows if r.subject_type == "group" and r.subject != ALL_USERS}, key=str.lower)
    known = sorted({g for u in users for g in user_groups(u)} - set(names), key=str.lower)
    return {
        "features": FEATURES,
        "departments": DEPARTMENT_FEATURES,
        "groups": [
            {"group": g, "label": "Alle gebruikers" if g == ALL_USERS else g,
             "values": {k: bool(group_value(rows, g, k)) for k in KEYS}}
            for g in [ALL_USERS, *names]
        ],
        "known_groups": known,  # AD-groepen van gebruikers die zich al aanmeldden
        "users": [
            {"id": u.id, "name": u.name, "is_admin": u.is_admin, "groups": user_groups(u), "active": u.is_active,
             "own": {k: v for k in KEYS if (v := user_override(rows, u, k)) is not None},
             "inherited": {k: True if u.is_admin else from_groups(rows, u, k) for k in KEYS}}
            for u in users
        ],
    }


def _grant(db: Session, subject_type: str, subject: str, feature: str) -> FeatureGrant | None:
    return db.scalar(select(FeatureGrant).where(
        FeatureGrant.subject_type == subject_type, FeatureGrant.subject == subject, FeatureGrant.feature == feature))


@router.put("/group", dependencies=[Depends(require_admin)])
def set_group(body: GroupGrant, db: Session = Depends(get_db)):
    group = body.group.strip()
    feature = _feature(body.feature)
    # Een nieuwe groep krijgt meteen een rij per functie (uit), zodat ze in het overzicht verschijnt.
    if group != ALL_USERS and not db.scalar(select(FeatureGrant).where(
            FeatureGrant.subject_type == "group", FeatureGrant.subject == group)):
        for k in KEYS:
            db.add(FeatureGrant(subject_type="group", subject=group, feature=k, enabled=False))
        db.flush()
    g = _grant(db, "group", group, feature)
    if g is None:
        db.add(FeatureGrant(subject_type="group", subject=group, feature=feature, enabled=body.enabled))
    else:
        g.enabled = body.enabled
    db.commit()
    return {"ok": True}


@router.delete("/group/{group}", dependencies=[Depends(require_admin)])
def remove_group(group: str, db: Session = Depends(get_db)):
    if group == ALL_USERS:
        raise HTTPException(status_code=400, detail="Alle gebruikers kan niet weg")
    for g in db.scalars(select(FeatureGrant).where(FeatureGrant.subject_type == "group", FeatureGrant.subject == group)):
        db.delete(g)
    db.commit()
    return {"ok": True}


@router.put("/user", dependencies=[Depends(require_admin)])
def set_user(body: UserGrant, db: Session = Depends(get_db)):
    if db.get(User, body.user_id) is None:
        raise HTTPException(status_code=404, detail="Gebruiker niet gevonden")
    feature = _feature(body.feature)
    g = _grant(db, "user", str(body.user_id), feature)
    if body.enabled is None:
        if g is not None:
            db.delete(g)
    elif g is None:
        db.add(FeatureGrant(subject_type="user", subject=str(body.user_id), feature=feature, enabled=body.enabled))
    else:
        g.enabled = body.enabled
    db.commit()
    return {"ok": True}
