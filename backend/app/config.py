from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Instellingen, gelezen uit omgevingsvariabelen of het bestand .env."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8-sig", extra="ignore")

    database_url: str = "sqlite:///./docapp.db"
    secret_key: str = "dev-only-change-me"
    token_minutes: int = 480

    erp_mode: Literal["demo", "odbc"] = "demo"
    erp_odbc_connection: str = ""
    erp_company: str = ""
    erp_schema: str = "PUB"
    erp_adeq_connection: str = ""
    erp_language: str = "N"
    erp_spec_group_type: str = "E-SHOP"
    # Eenheid in ItemUnit die als verpakking op de DoC komt.
    erp_package_unit: str = "VERP"
    # Planning Tunis: productieorders van dit type (MnfType, leeg = alle) die nog niet in deze fase staan.
    erp_mnf_type: str = "TN"
    erp_mnf_closed_status: str = "70"
    # Leveringsslots: bestelbonnen (PoMst) in deze fasen (PoStat, komma-gescheiden) worden niet getoond,
    # en enkel bestelbonnen van de laatste zoveel dagen.
    erp_po_closed_statuses: str = ""
    erp_po_lookback_days: int = 730
    # Vertegenwoordigers: fasen (OrdStat / OffStat, komma-gescheiden) van afgewerkte orders en offertes.
    # Leeg bij orders = open als een orderlijn nog niet volledig geleverd is.
    erp_order_closed_statuses: str = ""
    erp_quote_closed_statuses: str = ""
    # RecCode/Company-waarden van de vorige keer, zodat de app na een herstart meteen snel is.
    erp_cache_file: str = "erp-cache.json"

    # Leveranciersportaal: hoe lang een leverancier aangemeld blijft (minuten).
    supplier_token_minutes: int = 720

    # Aanmelden met het Windows-account (Active Directory via LDAP). Leeg = uit.
    ad_server: str = ""  # bv. ldaps://dc01.dmcorne.local of ldap://dmcorne.local
    ad_domain: str = ""  # DNS-naam van het domein, bv. dmcorne.local
    ad_base_dn: str = ""  # leeg = afgeleid van ad_domain (DC=dmcorne,DC=local)
    ad_group: str = ""  # enkel leden van deze AD-groep mogen binnen (leeg = alle domeingebruikers)
    ad_admin_group: str = ""  # leden van deze groep worden beheerder in de app
    # Optioneel opzoekaccount (bv. svc-portaal@corne.local) om bij een e-mailadres de Windows-gebruikersnaam
    # te vinden. Zonder dit account werkt aanmelden met e-mail enkel als het e-mailadres ook de UPN is,
    # als de gebruikersnaam gelijk is aan het deel voor de @, of na één aanmelding met de gebruikersnaam.
    ad_bind_user: str = ""
    ad_bind_password: str = ""

    # Documentenarchief: map waar de bestanden bewaard worden (bv. D:\\Archief op de server).
    archive_dir: str = "./archief"
    archive_max_mb: int = 200

    # Facturenmailbox (Microsoft 365 via Microsoft Graph, alleen lezen). Leeg = uit.
    graph_tenant_id: str = ""
    graph_client_id: str = ""
    graph_client_secret: str = ""
    invoice_mailbox: str = ""  # bv. facturen@acepackaging.be
    invoice_mail_folder: str = "inbox"
    invoice_mail_days: int = 30  # mails van de laatste zoveel dagen bekijken
    invoice_poll_minutes: int = 10

    # Aanmelden met Microsoft (Office 365, Entra ID), o.a. voor de vertegenwoordigers van buitenaf.
    # Leeg tenant/client = die van de facturenmailbox (GRAPH_...). Redirect-URI = het https-adres
    # achter de reverse proxy + /api/auth/microsoft/callback, zoals ingesteld in de app-registratie.
    ms_login_tenant_id: str = ""
    ms_login_client_id: str = ""
    ms_login_client_secret: str = ""
    ms_login_redirect_uri: str = ""

    # AI voor het lezen van regelgevingen en leveranciers-DoC's (Claude API).
    # De sleutel typt de beheerder zelf in .env op de server.
    anthropic_api_key: str = ""
    ai_model: str = "claude-opus-5-5"
    ai_effort: Literal["low", "medium", "high", "xhigh", "max"] = "high"


@lru_cache
def get_settings() -> Settings:
    return Settings()
