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


def base_dn(settings: Settings) -> str:
    return settings.ad_base_dn or ",".join(f"DC={part}" for part in settings.ad_domain.split("."))


def authenticate(settings: Settings, login: str, password: str) -> AdUser | None:
    """None bij een verkeerde naam/wachtwoord of als de gebruiker niet in de groep zit."""
    import ldap3
    from ldap3.core.exceptions import LDAPBindError, LDAPException, LDAPInvalidCredentialsResult
    from ldap3.utils.conv import escape_filter_chars

    if not password or not login.strip():
        return None  # een lege naam of wachtwoord is in AD een anonieme aanmelding
    bind_name, sam = split_login(login, settings.ad_domain)
    server = ldap3.Server(settings.ad_server, connect_timeout=5, get_info=ldap3.NONE)
    try:
        conn = ldap3.Connection(server, user=bind_name, password=password, authentication=ldap3.SIMPLE,
                                receive_timeout=10, raise_exceptions=True)
        conn.bind()
    except (LDAPBindError, LDAPInvalidCredentialsResult) as exc:
        # Met raise_exceptions=True geeft een verkeerd wachtwoord LDAPInvalidCredentialsResult.
        log.warning("AD-aanmelding geweigerd voor %s: %s", bind_name, exc)
        return None
    except LDAPException as exc:
        raise AdError(f"Active Directory niet bereikbaar: {exc}") from exc
    try:
        base = base_dn(settings)
        conn.search(base, f"(&(objectClass=user)(sAMAccountName={escape_filter_chars(sam)}))",
                    attributes=["sAMAccountName", "displayName", "mail", "userPrincipalName"])
        if not conn.entries:
            log.warning("AD-gebruiker %s niet gevonden onder %s", sam, base)
            return None
        entry = conn.entries[0]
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
