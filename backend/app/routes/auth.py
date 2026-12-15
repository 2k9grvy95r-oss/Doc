import json
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import ad
from ..config import get_settings
from ..db import get_db
from ..models import User
from ..schemas import Token, UserOut
from ..security import create_token, get_current_user, verify_password

router = APIRouter(prefix="/api/auth", tags=["auth"])


def get_ad_authenticate():
    """Te vervangen in tests."""
    return ad.authenticate


@router.get("/config")
def auth_config() -> dict:
    """Voor het aanmeldscherm: kan je je aanmelden met je Windows-account?"""
    settings = get_settings()
    return {"ad": ad.enabled(settings), "domain": settings.ad_domain}


@router.post("/login", response_model=Token)
def login(
    form: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(get_db),
    ad_authenticate=Depends(get_ad_authenticate),
) -> Token:
    wrong = HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Verkeerde gebruikersnaam of wachtwoord")
    login_name = form.username.strip().lower()
    local = db.scalar(select(User).where(User.email == login_name, User.auth_source == "local"))
    if local is not None:
        if not local.is_active or not verify_password(form.password, local.password_hash):
            raise wrong
        return Token(access_token=create_token(local))

    settings = get_settings()
    if not ad.enabled(settings):
        raise wrong
    # Al eens aangemeld via AD: dan kennen we de Windows-gebruikersnaam bij dit e-mailadres.
    known = db.scalar(select(User).where(User.auth_source == "ad", User.email == login_name))
    known_username = known.username if known is not None and known.ad_groups not in ("", "[]") else None
    try:
        found = ad_authenticate(settings, form.username, form.password, known_username=known_username)
    except ad.AdError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc))
    if found is None:
        raise wrong
    # Eerste aanmelding: gebruiker aanmaken; daarna naam, e-mail en beheerdersrol bijwerken uit AD.
    user = db.scalar(select(User).where(User.auth_source == "ad", User.username == found.username))
    if user is None and found.email:
        # Eerst aangemaakt via "Aanmelden met Microsoft": zelfde persoon, herkend aan het e-mailadres.
        user = db.scalar(select(User).where(User.auth_source == "ad", User.email == found.email.lower()))
        if user is not None:
            user.username = found.username
    if user is None:
        if db.scalar(select(User).where(User.email == found.email)):
            raise HTTPException(status_code=status.HTTP_409_CONFLICT,
                                detail="Er bestaat al een gewone gebruiker met dit e-mailadres; vraag de beheerder die te verwijderen")
        user = User(auth_source="ad", username=found.username, email=found.email, name=found.name,
                    password_hash="", is_admin=found.is_admin, is_active=True)
        db.add(user)
    else:
        user.name, user.email = found.name, found.email
        if settings.ad_admin_group:
            user.is_admin = found.is_admin
    user.ad_groups = json.dumps(found.groups)
    if not user.is_active:
        raise wrong
    db.commit()
    return Token(access_token=create_token(user))


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)) -> User:
    return user
