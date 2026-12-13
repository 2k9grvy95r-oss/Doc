"""Aanmelden met Microsoft (Office 365 / Entra ID), met de MFA die Microsoft zelf vraagt.

OpenID Connect "authorization code" met PKCE. De app krijgt nooit een wachtwoord te zien.
Het id_token komt rechtstreeks van Microsofts token-adres over https (met ons clientgeheim),
dus we controleren de inhoud (aud, tid, nonce, vervaldatum) maar niet opnieuw de handtekening
(OpenID Connect Core 3.1.3.7).

Instellen in Entra ID (zie deploy/windows/README.md): app-registratie, type "Web", redirect-URI
= MS_LOGIN_REDIRECT_URI, clientgeheim. De AD-accounts zijn dezelfde als in Office 365, dus iemand
wordt herkend aan zijn e-mailadres.
"""

from __future__ import annotations

import base64
import hashlib
import json
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Callable

import jwt
from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import get_db
from ..models import User
from ..security import ALGORITHM, create_token

router = APIRouter(prefix="/api/auth/microsoft", tags=["auth"])
COOKIE = "ms_login"
# Waar je na het aanmelden terechtkomt.
APPS = {"rep": "/vertegenwoordiger", "portaal": "/"}


class MsLoginError(Exception):
    pass


def ms_settings() -> dict[str, str]:
    s = get_settings()
    return {
        "tenant": s.ms_login_tenant_id or s.graph_tenant_id,
        "client_id": s.ms_login_client_id or s.graph_client_id,
        "secret": s.ms_login_client_secret or s.graph_client_secret,
        "redirect_uri": s.ms_login_redirect_uri,
    }


def enabled() -> bool:
    c = ms_settings()
    return all(c.values())


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def exchange_code(code: str, verifier: str) -> dict:
    """Wisselt de code in bij Microsoft voor een id_token. Te vervangen in tests."""
    c = ms_settings()
    data = urllib.parse.urlencode({
        "client_id": c["client_id"], "client_secret": c["secret"], "grant_type": "authorization_code",
        "code": code, "redirect_uri": c["redirect_uri"], "code_verifier": verifier, "scope": "openid profile email",
    }).encode()
    url = f"https://login.microsoftonline.com/{urllib.parse.quote(c['tenant'])}/oauth2/v2.0/token"
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/x-www-form-urlencoded"})
    try:
        with urllib.request.urlopen(req, timeout=30) as res:
            body = json.loads(res.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:300]
        raise MsLoginError(f"Microsoft weigerde de aanmelding ({exc.code}): {detail}") from exc
    except urllib.error.URLError as exc:
        raise MsLoginError(f"Microsoft is niet bereikbaar: {exc.reason}") from exc
    token = body.get("id_token")
    if not token:
        raise MsLoginError("Microsoft gaf geen id_token terug")
    return jwt.decode(token, options={"verify_signature": False})


def get_exchange() -> Callable[[str, str], dict]:
    return exchange_code


def _back(app: str, **fragment: str) -> RedirectResponse:
    target = APPS.get(app, "/vertegenwoordiger")
    res = RedirectResponse(f"{target}#{urllib.parse.urlencode(fragment)}", status_code=303)
    res.delete_cookie(COOKIE, path="/api/auth/microsoft")
    return res


@router.get("/config")
def config() -> dict:
    return {"enabled": enabled()}


@router.get("/start")
def start(app: str = Query("rep", pattern="^(rep|portaal)$")) -> RedirectResponse:
    if not enabled():
        return _back(app, fout="Aanmelden met Microsoft is nog niet ingesteld op de server.")
    c = ms_settings()
    verifier = _b64(secrets.token_bytes(48))
    state, nonce = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
    query = urllib.parse.urlencode({
        "client_id": c["client_id"], "response_type": "code", "redirect_uri": c["redirect_uri"],
        "response_mode": "query", "scope": "openid profile email", "state": state, "nonce": nonce,
        "code_challenge": _b64(hashlib.sha256(verifier.encode()).digest()), "code_challenge_method": "S256",
        "prompt": "select_account",
    })
    res = RedirectResponse(
        f"https://login.microsoftonline.com/{urllib.parse.quote(c['tenant'])}/oauth2/v2.0/authorize?{query}",
        status_code=303)
    cookie = jwt.encode({"state": state, "nonce": nonce, "verifier": verifier, "app": app,
                         "exp": int(time.time()) + 600}, get_settings().secret_key, algorithm=ALGORITHM)
    res.set_cookie(COOKIE, cookie, max_age=600, httponly=True, samesite="lax",
                   secure=c["redirect_uri"].startswith("https://"), path="/api/auth/microsoft")
    return res


def _user_for(db: Session, claims: dict) -> User:
    email = str(claims.get("preferred_username") or claims.get("upn") or claims.get("email") or "").strip().lower()
    if "@" not in email:
        raise MsLoginError("Microsoft gaf geen e-mailadres terug")
    user = db.scalar(select(User).where(func.lower(User.email) == email))
    if user is None:
        # Zelfde account als in Windows (AD); bij een latere aanmelding op het netwerk wordt het aangevuld.
        user = User(auth_source="ad", username=email.split("@")[0], email=email,
                    name=str(claims.get("name") or email), password_hash="", is_admin=False, is_active=True)
        db.add(user)
        db.flush()
    return user


@router.get("/callback")
def callback(request: Request, code: str = "", state: str = "", error: str = "", error_description: str = "",
             db: Session = Depends(get_db), exchange=Depends(get_exchange)) -> RedirectResponse:
    try:
        saved = jwt.decode(request.cookies.get(COOKIE, ""), get_settings().secret_key, algorithms=[ALGORITHM])
    except jwt.PyJWTError:
        return _back("rep", fout="De aanmelding duurde te lang of is onderbroken. Probeer opnieuw.")
    app = saved.get("app", "rep")
    if error:
        return _back(app, fout=f"Microsoft: {error_description or error}"[:300])
    if not code or not secrets.compare_digest(state, str(saved.get("state", ""))):
        return _back(app, fout="Ongeldige aanmelding. Probeer opnieuw.")
    c = ms_settings()
    try:
        claims = exchange(code, saved["verifier"])
        if claims.get("aud") != c["client_id"]:
            raise MsLoginError("Het antwoord van Microsoft is niet voor deze app")
        if claims.get("nonce") != saved.get("nonce"):
            raise MsLoginError("Ongeldige aanmelding (nonce)")
        if int(claims.get("exp", 0)) < time.time() - 60:
            raise MsLoginError("De aanmelding is verlopen")
        tid = str(claims.get("tid", ""))
        if c["tenant"].count("-") == 4 and tid.lower() != c["tenant"].lower():
            raise MsLoginError("Dit account hoort niet bij ACE")
        user = _user_for(db, claims)
    except MsLoginError as exc:
        return _back(app, fout=str(exc))
    if not user.is_active:
        return _back(app, fout="Je account staat uit in het portaal. Vraag het aan de beheerder.")
    if getattr(request.app.state, "remote_only", False) and not user.remote_access:
        db.commit()
        return _back(app, fout="Je mag nog niet van buitenaf aanmelden. Vraag het aan de beheerder.")
    db.commit()
    return _back(app, token=create_token(user))
