"""Aanmelden met het Windows-account via Active Directory (LDAP).

De app heeft geen eigen AD-account nodig: ze meldt zich bij de domeincontroller aan met
de gebruikersnaam en het wachtwoord die de gebruiker intypt, en leest daarna diens naam,
e-mailadres en groepslidmaatschap (ook geneste groepen).

Gebruik bij voorkeur ldaps:// (versleuteld); met ldap:// gaat het wachtwoord onversleuteld
over het interne netwerk.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import logging

from .config import Settings

log = logging.getLogger("docapp.ad")

# Zoekt ook in geneste groepen (LDAP_MATCHING_RULE_IN_CHAIN).
IN_CHAIN = "1.2.840.113556.1.4.1941"


class AdError(Exception):
    """AD is niet bereikbaar of verkeerd ingesteld."""


@dataclass
class AdUser:
    username: str
    name: str
    email: str
    is_admin: bool
    groups: list[str] = field(default_factory=list)


def enabled(settings: Settings) -> bool:
    return bool(settings.ad_server and settings.ad_domain)


def split_login(login: str, domain: str) -> tuple[str, str]:
    """Geeft (bind-naam, sAMAccountName) voor "jan", "DOMEIN\\jan" of "jan@domein"."""
    login = login.strip()
    if "\\" in login:
        sam = login.split("\\", 1)[1]
        return f"{sam}@{domain}", sam
    if "@" in login:
        return login, login.split("@", 1)[0]
    return f"{login}@{domain}", login


def is_email(login: str, domain: str) -> bool:
    """Een e-mailadres buiten het AD-domein, bv. jan@acepackaging.be bij domein corne.local."""
    login = login.strip()
    return "@" in login and "\\" not in login and login.split("@", 1)[1].lower() != domain.lower()


def base_dn(settings: Settings) -> str:
    return settings.ad_base_dn or ",".join(f"DC={part}" for part in settings.ad_domain.split("."))


def _email_filter(email: str) -> str:
    from ldap3.utils.conv import escape_filter_chars

    e = escape_filter_chars(email)
    return f"(|(mail={e})(userPrincipalName={e})(proxyAddresses=smtp:{e}))"


def find_sam_by_email(settings: Settings, email: str) -> str | None:
    """Zoekt met het opzoekaccount (AD_BIND_USER) de Windows-gebruikersnaam bij een e-mailadres."""
    import ldap3
    from ldap3.core.exceptions import LDAPException

    server = ldap3.Server(settings.ad_server, connect_timeout=5, get_info=ldap3.NONE)
    try:
        conn = ldap3.Connection(server, user=settings.ad_bind_user, password=settings.ad_bind_password,
                                authentication=ldap3.SIMPLE, receive_timeout=10, raise_exceptions=True)
        conn.bind()
    except LDAPException as exc:
        raise AdError(f"Opzoekaccount AD_BIND_USER kan zich niet aanmelden bij Active Directory: {exc}") from exc
    try:
        conn.search(base_dn(settings), f"(&(objectClass=user){_email_filter(email)})", attributes=["sAMAccountName"])
        if not conn.entries:
            return None
        entry = conn.entries[0]
        return str(entry["sAMAccountName"].value) if "sAMAccountName" in entry else None
    except LDAPException as exc:
        raise AdError(f"Fout bij het opzoeken in Active Directory: {exc}") from exc
    finally:
        conn.unbind()


def _candidates(settings: Settings, login: str, known_username: str | None) -> list[tuple[str, str, bool]]:
    """Mogelijke aanmeldnamen: (bind-naam, sAMAccountName, moet het e-mailadres nog nagekeken worden)."""
    domain = settings.ad_domain
    if not is_email(login, domain):
        bind_name, sam = split_login(login, domain)
        return [(bind_name, sam, False)]
    login = login.strip()
    local = login.split("@", 1)[0]
    if settings.ad_bind_user:
        sam = find_sam_by_email(settings, login)
        if sam:
            return [(f"{sam}@{domain}", sam, False)]
    # Zonder opzoekaccount: het e-mailadres als UPN (als dat achtervoegsel in AD bestaat), de gebruikersnaam
    # van een vorige aanmelding, en het deel voor de @. Bij dat laatste moet het e-mailadres kloppen.
    found = [(login, local, False)]
    if known_username:
        found.append((f"{known_username}@{domain}", known_username, False))
    found.append((f"{local}@{domain}", local, True))
    unique, seen = [], set()
    for c in found:
        if c[0].lower() not in seen:
            seen.add(c[0].lower())
            unique.append(c)
    return unique


def authenticate(settings: Settings, login: str, password: str, known_username: str | None = None) -> AdUser | None:
    """None bij een verkeerde naam/wachtwoord of als de gebruiker niet in de groep zit.

    login mag "jan", "DOMEIN\\jan", "jan@domein.local" of het e-mailadres zijn. known_username is de
    Windows-gebruikersnaam die de app al kent voor dat e-mailadres (van een vorige aanmelding).
    """
    import ldap3
    from ldap3.core.exceptions import LDAPBindError, LDAPException, LDAPInvalidCredentialsResult
    from ldap3.utils.conv import escape_filter_chars

    if not password or not login.strip():
        return None  # een lege naam of wachtwoord is in AD een anonieme aanmelding
    server = ldap3.Server(settings.ad_server, connect_timeout=5, get_info=ldap3.NONE)
    conn = None
    for bind_name, sam, check_email in _candidates(settings, login, known_username):
        try:
            conn = ldap3.Connection(server, user=bind_name, password=password, authentication=ldap3.SIMPLE,
                                    receive_timeout=10, raise_exceptions=True)
            conn.bind()
            break
        except (LDAPBindError, LDAPInvalidCredentialsResult) as exc:
            # Met raise_exceptions=True geeft een verkeerd wachtwoord LDAPInvalidCredentialsResult.
            log.warning("AD-aanmelding geweigerd voor %s: %s", bind_name, exc)
            conn = None
        except LDAPException as exc:
            raise AdError(f"Active Directory niet bereikbaar: {exc}") from exc
    if conn is None:
        return None
    try:
        base = base_dn(settings)
        who = f"(sAMAccountName={escape_filter_chars(sam)})"
        if "@" in bind_name and bind_name.lower() != f"{sam}@{settings.ad_domain}".lower():
            who = f"(|{who}(userPrincipalName={escape_filter_chars(bind_name)}))"
        conn.search(base, f"(&(objectClass=user){who})",
                    attributes=["sAMAccountName", "displayName", "mail", "userPrincipalName", "proxyAddresses"])
        if not conn.entries:
            log.warning("AD-gebruiker %s niet gevonden onder %s", bind_name, base)
            return None
        entry = conn.entries[0]
        if check_email:
            # Aangemeld met het deel voor de @: enkel goed als het e-mailadres ook echt van deze gebruiker is.
            typed = login.strip().lower()
            values = entry["proxyAddresses"].value if "proxyAddresses" in entry else None
            addresses = {str(v).lower().removeprefix("smtp:") for v in (values if isinstance(values, list) else [values]) if v}
            for name in ("mail", "userPrincipalName"):
                if name in entry and entry[name].value:
                    addresses.add(str(entry[name].value).lower())
            if typed not in addresses:
                log.warning("E-mailadres %s hoort niet bij AD-gebruiker %s", typed, sam)
                return None
        user_dn = entry.entry_dn

        def member_of(group: str) -> bool:
            conn.search(base, f"(&(objectClass=group)(cn={escape_filter_chars(group)}))", attributes=["cn"])
            if not conn.entries:
                raise AdError(f"AD-groep {group!r} niet gevonden")
            group_dn = conn.entries[0].entry_dn
            conn.search(
                base,
                f"(&(distinguishedName={escape_filter_chars(user_dn)})(memberOf:{IN_CHAIN}:={escape_filter_chars(group_dn)}))",
                attributes=["cn"],
            )
            return bool(conn.entries)

        def attr(name: str) -> str:
            value = entry[name].value if name in entry else None
            return str(value).strip() if value else ""

        username = attr("sAMAccountName") or sam
        is_admin = bool(settings.ad_admin_group) and member_of(settings.ad_admin_group)
        # Beheerders mogen altijd binnen, ook als ze niet apart in de gebruikersgroep zitten.
        if settings.ad_group and not is_admin and not member_of(settings.ad_group):
            log.warning("AD-gebruiker %s is geen lid van %s", username, settings.ad_group)
            return None
        # Alle groepen (ook geneste), voor de functies per AD-groep.
        conn.search(base, f"(&(objectClass=group)(member:{IN_CHAIN}:={escape_filter_chars(user_dn)}))",
                    attributes=["cn"])
        groups = sorted({str(e.cn.value) for e in conn.entries if e.cn.value})
        return AdUser(
            groups=groups,
            username=username.lower(),
            name=attr("displayName") or username,
            email=(attr("mail") or attr("userPrincipalName") or f"{username}@{settings.ad_domain}").lower(),
            is_admin=is_admin,
        )
    except LDAPException as exc:
        raise AdError(f"Fout bij het lezen uit Active Directory: {exc}") from exc
    finally:
        conn.unbind()
