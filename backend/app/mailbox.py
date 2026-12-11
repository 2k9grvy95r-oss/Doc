"""Facturen ophalen uit de facturenmailbox (Microsoft 365, via Microsoft Graph).

De app leest de mailbox alleen; ze verplaatst of wist geen mails. Welke mails al verwerkt zijn,
staat in de tabel invoice_mails.

Instellen (één keer, door een beheerder van Microsoft 365):
1. Entra ID > App-registraties > Nieuwe registratie "ACE Portaal facturen".
2. API-machtigingen > Microsoft Graph > Toepassingsmachtigingen > Mail.Read, en "Beheerderstoestemming verlenen".
3. Certificaten en geheimen > nieuw clientgeheim.
4. Beperk de app tot de facturenmailbox (Exchange Online PowerShell):
   New-ApplicationAccessPolicy -AppId <client-id> -PolicyScopeGroupId facturen@bedrijf.be -AccessRight RestrictAccess
5. In .env op de server: GRAPH_TENANT_ID, GRAPH_CLIENT_ID, GRAPH_CLIENT_SECRET, INVOICE_MAILBOX.
"""

from __future__ import annotations

import base64
import json
import logging
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import invoices
from .config import get_settings
from .erp.base import ErpSource
from .models import InvoiceMail
from .peppol import PeppolError, looks_like_ubl, parse

log = logging.getLogger("docapp.mailbox")
GRAPH = "https://graph.microsoft.com/v1.0"
MAX_ATTACHMENT = 25 * 1024 * 1024
_lock = threading.Lock()
status: dict = {"last_run": None, "last_error": "", "last_result": ""}


class MailboxError(Exception):
    pass


def configured() -> bool:
    s = get_settings()
    return bool(s.graph_tenant_id and s.graph_client_id and s.graph_client_secret and s.invoice_mailbox)


def _http(url: str, data: bytes | None = None, headers: dict | None = None) -> dict:
    req = urllib.request.Request(url, data=data, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=60) as res:
            return json.loads(res.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")[:500]
        raise MailboxError(f"Microsoft 365 gaf fout {exc.code}: {body}") from exc
    except urllib.error.URLError as exc:
        raise MailboxError(f"Microsoft 365 niet bereikbaar: {exc.reason}") from exc


def _token() -> str:
    s = get_settings()
    data = urllib.parse.urlencode({
        "client_id": s.graph_client_id, "client_secret": s.graph_client_secret,
        "scope": "https://graph.microsoft.com/.default", "grant_type": "client_credentials",
    }).encode()
    url = f"https://login.microsoftonline.com/{urllib.parse.quote(s.graph_tenant_id)}/oauth2/v2.0/token"
    return _http(url, data, {"Content-Type": "application/x-www-form-urlencoded"})["access_token"]


def _messages(token: str, since: datetime) -> list[dict]:
    s = get_settings()
    box = urllib.parse.quote(s.invoice_mailbox)
    folder = urllib.parse.quote(s.invoice_mail_folder or "inbox")
    query = urllib.parse.urlencode({
        "$filter": f"receivedDateTime ge {since.strftime('%Y-%m-%dT%H:%M:%SZ')} and hasAttachments eq true",
        "$select": "id,subject,from,receivedDateTime,internetMessageId",
        "$orderby": "receivedDateTime asc", "$top": "50",
    })
    url: str | None = f"{GRAPH}/users/{box}/mailFolders/{folder}/messages?{query}"
    out: list[dict] = []
    while url and len(out) < 2000:
        page = _http(url, headers={"Authorization": f"Bearer {token}"})
        out += page.get("value", [])
        url = page.get("@odata.nextLink")
    return out


def _attachments(token: str, message_id: str) -> list[tuple[str, str, bytes]]:
    box = urllib.parse.quote(get_settings().invoice_mailbox)
    url = f"{GRAPH}/users/{box}/messages/{urllib.parse.quote(message_id)}/attachments"
    files = []
    for a in _http(url, headers={"Authorization": f"Bearer {token}"}).get("value", []):
        if a.get("@odata.type") != "#microsoft.graph.fileAttachment" or (a.get("size") or 0) > MAX_ATTACHMENT:
            continue
        files.append((a.get("name") or "bijlage", (a.get("contentType") or "").lower(),
                      base64.b64decode(a.get("contentBytes") or "")))
    return files


def process_message(db: Session, erp: ErpSource, files: list[tuple[str, str, bytes]], *, mail_id: str,
                    mail_from: str, subject: str, received_at: datetime | None) -> str:
    """Maak facturen uit de bijlagen van één mail. Geeft een korte uitleg terug voor het logboek."""
    xmls = [(n, c) for n, ct, c in files if (n.lower().endswith(".xml") or "xml" in ct) and looks_like_ubl(c)]
    pdfs = [(n, c) for n, ct, c in files if n.lower().endswith(".pdf") or ct == "application/pdf"]
    made, skipped, errors = 0, 0, []
    for name, content in xmls:
        try:
            parsed = parse(content)
        except PeppolError as exc:
            errors.append(f"{name}: {exc}")
            continue
        # De leesbare pdf: meegestuurd in de XML, anders de enige pdf in de mail.
        pdf = None if parsed.pdf else (pdfs[0] if len(pdfs) == 1 else None)
        inv = invoices.create(db, erp, "mailbox", parsed, pdf=pdf[1] if pdf else None, pdf_name=pdf[0] if pdf else "",
                              xml=content, mail_id=mail_id, mail_from=mail_from, mail_subject=subject,
                              received_at=received_at)
        made, skipped = (made + 1, skipped) if inv else (made, skipped + 1)
    if not xmls:
        for name, content in pdfs:
            inv = invoices.create(db, erp, "mailbox", None, pdf=content, pdf_name=name, mail_id=mail_id,
                                  mail_from=mail_from, mail_subject=subject, received_at=received_at)
            made += 1
            if inv is not None and inv.ai_status == "nieuw":
                from .ai import get_ai

                try:
                    invoices.read_with_ai(db, erp, get_ai(), inv)
                except Exception as exc:  # de mail blijft verwerkt; de inboeker kan opnieuw laten lezen
                    log.warning("Pdf-factuur niet gelezen: %s", exc)
                    inv.ai_status, inv.ai_note = "fout", str(exc)[:2000]
    parts = [f"{made} factuur/facturen"]
    if skipped:
        parts.append(f"{skipped} al gekend")
    if errors:
        parts.append("fouten: " + "; ".join(errors))
    if not xmls and not pdfs:
        parts = ["geen factuur in de bijlagen"]
    return ", ".join(parts)


def fetch(db: Session, erp: ErpSource) -> str:
    """Nieuwe mails ophalen en verwerken. Eén tegelijk."""
    if not configured():
        raise MailboxError("De facturenmailbox is niet ingesteld (GRAPH_... en INVOICE_MAILBOX in .env)")
    if not _lock.acquire(blocking=False):
        return "Wordt al opgehaald"
    try:
        token = _token()
        since = datetime.now(timezone.utc) - timedelta(days=max(1, get_settings().invoice_mail_days))
        made = 0
        for m in _messages(token, since):
            key = m.get("internetMessageId") or m["id"]
            if db.scalar(select(InvoiceMail).where(InvoiceMail.message_id == key)):
                continue
            received = None
            if m.get("receivedDateTime"):
                received = datetime.fromisoformat(m["receivedDateTime"].replace("Z", "+00:00"))
            sender = ((m.get("from") or {}).get("emailAddress") or {}).get("address", "")
            files = _attachments(token, m["id"])
            result = process_message(db, erp, files, mail_id=key, mail_from=sender, subject=m.get("subject") or "",
                                     received_at=received)
            db.add(InvoiceMail(message_id=key, received_at=received, result=result))
            db.commit()
            made += 1
        text = f"{made} nieuwe mail(s) verwerkt"
        status.update(last_run=datetime.now(timezone.utc).isoformat(), last_error="", last_result=text)
        return text
    except MailboxError as exc:
        db.rollback()
        status.update(last_run=datetime.now(timezone.utc).isoformat(), last_error=str(exc))
        raise
    finally:
        _lock.release()


def keep_polling(stop: threading.Event, session_factory, erp_factory) -> None:
    """Achtergrondtaak: elke INVOICE_POLL_MINUTES de mailbox lezen (als ze ingesteld is)."""
    while not stop.is_set():
        if configured():
            try:
                with session_factory() as db:
                    fetch(db, erp_factory())
            except Exception:  # Microsoft 365 of het ERP kan even weg zijn; later opnieuw
                log.exception("Facturenmailbox lezen mislukt")
        stop.wait(max(1, get_settings().invoice_poll_minutes) * 60)
        time.sleep(0)
