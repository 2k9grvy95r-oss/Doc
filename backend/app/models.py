from datetime import date, datetime, timezone

from sqlalchemy import Boolean, Date, DateTime, Float, ForeignKey, Integer, LargeBinary, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def _now() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(255))
    password_hash: Mapped[str] = mapped_column(String(255))
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    auth_source: Mapped[str] = mapped_column(String(10), default="local")  # local of ad
    username: Mapped[str] = mapped_column(String(255), default="", index=True)  # Windows-gebruikersnaam (AD)
    ad_groups: Mapped[str] = mapped_column(Text, default="[]")  # JSON-lijst, bijgewerkt bij elke AD-aanmelding
    # Vertegenwoordigers: adresnummer van de vertegenwoordiger in Adequat (CustMst.SalesRep),
    # welke klanten hij ziet ("own" = enkel de zijne, "all" = alle) en of hij van buitenaf mag aanmelden.
    sales_rep: Mapped[str] = mapped_column(String(20), default="")
    sales_scope: Mapped[str] = mapped_column(String(10), default="own")
    remote_access: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class FeatureGrant(Base):
    """Een functie (app) aan of uit voor een AD-groep ("*" = alle gebruikers) of voor één gebruiker."""

    __tablename__ = "feature_grants"
    __table_args__ = (UniqueConstraint("subject_type", "subject", "feature"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    subject_type: Mapped[str] = mapped_column(String(10))  # group of user
    subject: Mapped[str] = mapped_column(String(255))  # groepsnaam, of gebruikers-id
    feature: Mapped[str] = mapped_column(String(50))
    enabled: Mapped[bool] = mapped_column(Boolean)


class TemplateSet(Base):
    """Een sjabloon met een naam (bv. "ACE standaard DoC"), met een Word-bestand per taal.

    design is het ontwerp uit de sjabloonmaker (JSON); leeg als het sjabloon enkel uit
    opgeladen Word-bestanden bestaat.
    """

    __tablename__ = "template_sets"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(255), unique=True)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)
    design: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_by: Mapped[str] = mapped_column(String(255), default="")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    files: Mapped[list["DocTemplate"]] = relationship(
        back_populates="template_set", cascade="all, delete-orphan", order_by="DocTemplate.id"
    )


class DocTemplate(Base):
    """Word-sjabloon per taal binnen een sjabloon; de laatst opgeladen versie is in gebruik."""

    __tablename__ = "doc_templates"

    id: Mapped[int] = mapped_column(primary_key=True)
    template_set_id: Mapped[int | None] = mapped_column(
        ForeignKey("template_sets.id", ondelete="CASCADE"), index=True, nullable=True
    )
    template_set: Mapped[TemplateSet | None] = relationship(back_populates="files")
    language: Mapped[str] = mapped_column(String(2), index=True)
    filename: Mapped[str] = mapped_column(String(255))
    content: Mapped[bytes] = mapped_column(LargeBinary)
    uploaded_by: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class Regulation(Base):
    """Een opgeladen regelgeving (bv. Verordening (EU) 10/2011) met de eisen die eruit gehaald zijn."""

    __tablename__ = "regulations"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(255))
    reference: Mapped[str] = mapped_column(String(255), default="")
    applies_from: Mapped[date | None] = mapped_column(Date, nullable=True)
    transition_end: Mapped[date | None] = mapped_column(Date, nullable=True)
    filename: Mapped[str] = mapped_column(String(255))
    content: Mapped[bytes] = mapped_column(LargeBinary)
    status: Mapped[str] = mapped_column(String(20), default="nieuw")  # nieuw, bezig, klaar, fout
    error: Mapped[str] = mapped_column(Text, default="")
    archived: Mapped[bool] = mapped_column(Boolean, default=False)
    uploaded_by: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    requirements: Mapped[list["Requirement"]] = relationship(
        back_populates="regulation", cascade="all, delete-orphan", order_by="Requirement.id"
    )


class Requirement(Base):
    """Een eis uit een regelgeving. De AI stelt de ernst voor; een gebruiker kan die aanpassen."""

    __tablename__ = "requirements"

    id: Mapped[int] = mapped_column(primary_key=True)
    regulation_id: Mapped[int] = mapped_column(ForeignKey("regulations.id", ondelete="CASCADE"), index=True)
    code: Mapped[str] = mapped_column(String(100), default="")
    title: Mapped[str] = mapped_column(String(500))
    text: Mapped[str] = mapped_column(Text, default="")
    citation: Mapped[str] = mapped_column(Text, default="")
    ai_severity: Mapped[str] = mapped_column(String(20), default="hoog")  # kritiek, hoog, beperkt
    severity: Mapped[str] = mapped_column(String(20), default="hoog")
    severity_note: Mapped[str] = mapped_column(Text, default="")

    regulation: Mapped[Regulation] = relationship(back_populates="requirements")


class Dossier(Base):
    """Map per leverancier en productsoort, met de leveranciers-DoC's (versies) en de gekoppelde artikels."""

    __tablename__ = "dossiers"

    id: Mapped[int] = mapped_column(primary_key=True)
    supplier_name: Mapped[str] = mapped_column(String(255), index=True)
    supplier_num: Mapped[str] = mapped_column(String(50), default="")
    name: Mapped[str] = mapped_column(String(255))
    archived: Mapped[bool] = mapped_column(Boolean, default=False)
    template_set_id: Mapped[int | None] = mapped_column(
        ForeignKey("template_sets.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    items: Mapped[list["DossierItem"]] = relationship(
        back_populates="dossier", cascade="all, delete-orphan", order_by="DossierItem.item_num"
    )
    documents: Mapped[list["SupplierDoc"]] = relationship(
        back_populates="dossier", cascade="all, delete-orphan", order_by="SupplierDoc.version.desc()"
    )


class DossierItem(Base):
    __tablename__ = "dossier_items"
    __table_args__ = (UniqueConstraint("dossier_id", "item_num"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    dossier_id: Mapped[int] = mapped_column(ForeignKey("dossiers.id", ondelete="CASCADE"), index=True)
    item_num: Mapped[str] = mapped_column(String(50), index=True)
    description: Mapped[str] = mapped_column(String(255), default="")

    dossier: Mapped[Dossier] = relationship(back_populates="items")


class SupplierDoc(Base):
    """Eén versie van de leveranciers-DoC: het document plus bijlagen, en de analyse ervan."""

    __tablename__ = "supplier_docs"

    id: Mapped[int] = mapped_column(primary_key=True)
    dossier_id: Mapped[int] = mapped_column(ForeignKey("dossiers.id", ondelete="CASCADE"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    uploaded_by: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    status: Mapped[str] = mapped_column(String(20), default="nieuw")  # nieuw, bezig, klaar, fout
    error: Mapped[str] = mapped_column(Text, default="")
    analysis: Mapped[str] = mapped_column(Text, default="")  # JSON van de AI
    overrides: Mapped[str] = mapped_column(Text, default="")  # JSON: {veld: {taal: tekst}} door gebruikers
    analyzed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    dossier: Mapped[Dossier] = relationship(back_populates="documents")
    files: Mapped[list["SupplierFile"]] = relationship(
        back_populates="doc", cascade="all, delete-orphan", order_by="SupplierFile.id"
    )
    questions: Mapped[list["Question"]] = relationship(
        back_populates="doc", cascade="all, delete-orphan", order_by="Question.id"
    )
    blocks: Mapped[list["SupplierBlock"]] = relationship(
        back_populates="doc", cascade="all, delete-orphan", order_by="SupplierBlock.id"
    )


class SupplierFile(Base):
    __tablename__ = "supplier_files"

    id: Mapped[int] = mapped_column(primary_key=True)
    doc_id: Mapped[int] = mapped_column(ForeignKey("supplier_docs.id", ondelete="CASCADE"), index=True)
    filename: Mapped[str] = mapped_column(String(255))
    media_type: Mapped[str] = mapped_column(String(100))
    content: Mapped[bytes] = mapped_column(LargeBinary)

    doc: Mapped[SupplierDoc] = relationship(back_populates="files")


class SupplierBlock(Base):
    """Een stuk van de leveranciers-DoC dat de gebruiker aanduidde, om als blok in het sjabloon te zetten.

    Positie als fractie (0..1) van de pagina. mode "text": de tekst (per taal aanpasbaar);
    mode "image": een uitsnede van het kader, bv. een tabel die ongewijzigd mee moet.
    """

    __tablename__ = "supplier_blocks"

    id: Mapped[int] = mapped_column(primary_key=True)
    doc_id: Mapped[int] = mapped_column(ForeignKey("supplier_docs.id", ondelete="CASCADE"), index=True)
    file_id: Mapped[int] = mapped_column(ForeignKey("supplier_files.id", ondelete="CASCADE"))
    page: Mapped[int] = mapped_column(Integer, default=0)
    x: Mapped[float] = mapped_column()
    y: Mapped[float] = mapped_column()
    w: Mapped[float] = mapped_column()
    h: Mapped[float] = mapped_column()
    slot: Mapped[str] = mapped_column(String(80))  # naam van het sjabloonblok
    mode: Mapped[str] = mapped_column(String(10), default="text")  # text, image
    original: Mapped[str] = mapped_column(Text, default="")
    text_nl: Mapped[str] = mapped_column(Text, default="")
    text_fr: Mapped[str] = mapped_column(Text, default="")
    text_en: Mapped[str] = mapped_column(Text, default="")
    image: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)  # PNG van het kader
    doubt: Mapped[str] = mapped_column(Text, default="")  # twijfel van de AI bij het vertalen
    created_by: Mapped[str] = mapped_column(String(255), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    doc: Mapped[SupplierDoc] = relationship(back_populates="blocks")


class Question(Base):
    """Een vraag bij twijfel. Het antwoord gaat mee in de volgende analyse."""

    __tablename__ = "questions"

    id: Mapped[int] = mapped_column(primary_key=True)
    doc_id: Mapped[int] = mapped_column(ForeignKey("supplier_docs.id", ondelete="CASCADE"), index=True)
    topic: Mapped[str] = mapped_column(String(255), default="")
    question: Mapped[str] = mapped_column(Text)
    options: Mapped[str] = mapped_column(Text, default="[]")  # JSON-lijst
    file: Mapped[str] = mapped_column(String(255), default="")  # waar het stuk staat
    page: Mapped[int] = mapped_column(Integer, default=0)  # vanaf 1; 0 = onbekend
    quote: Mapped[str] = mapped_column(Text, default="")
    answer: Mapped[str] = mapped_column(Text, default="")
    answered_by: Mapped[str] = mapped_column(String(255), default="")
    answered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    doc: Mapped[SupplierDoc] = relationship(back_populates="questions")


class ArchiveDoc(Base):
    """Een document in het archief (foto, technische fiche, CMR, zendnota, ...), met versies."""

    __tablename__ = "archive_docs"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(500), index=True)
    doc_type: Mapped[str] = mapped_column(String(30), index=True)
    department: Mapped[str] = mapped_column(String(30), index=True, default="")
    note: Mapped[str] = mapped_column(Text, default="")
    source_path: Mapped[str] = mapped_column(String(1000), default="")  # oorspronkelijke plaats (netwerkschijf)
    retention_until: Mapped[date | None] = mapped_column(Date, nullable=True)
    deleted: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    created_by: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    versions: Mapped[list["ArchiveVersion"]] = relationship(
        back_populates="doc", cascade="all, delete-orphan", order_by="ArchiveVersion.version.desc()"
    )
    links: Mapped[list["ArchiveLink"]] = relationship(
        back_populates="doc", cascade="all, delete-orphan", order_by="ArchiveLink.id"
    )


class ArchiveVersion(Base):
    __tablename__ = "archive_versions"

    id: Mapped[int] = mapped_column(primary_key=True)
    doc_id: Mapped[int] = mapped_column(ForeignKey("archive_docs.id", ondelete="CASCADE"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    filename: Mapped[str] = mapped_column(String(500))
    media_type: Mapped[str] = mapped_column(String(150))
    size: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    text: Mapped[str] = mapped_column(Text, default="")  # gelezen tekst, om in te zoeken
    uploaded_by: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    doc: Mapped[ArchiveDoc] = relationship(back_populates="versions")


class ArchiveLink(Base):
    """Koppeling van een document aan een artikel, klant, leverancier, order of zending."""

    __tablename__ = "archive_links"
    __table_args__ = (UniqueConstraint("doc_id", "kind", "key"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    doc_id: Mapped[int] = mapped_column(ForeignKey("archive_docs.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(20), index=True)
    key: Mapped[str] = mapped_column(String(100), index=True)
    label: Mapped[str] = mapped_column(String(255), default="")

    doc: Mapped[ArchiveDoc] = relationship(back_populates="links")


class AuditLog(Base):
    """Wie deed wat met een document (opladen, openen, wijzigen, verwijderen)."""

    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(primary_key=True)
    doc_id: Mapped[int | None] = mapped_column(Integer, index=True, nullable=True)
    user: Mapped[str] = mapped_column(String(255))
    action: Mapped[str] = mapped_column(String(30))
    detail: Mapped[str] = mapped_column(Text, default="")
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, index=True)


class PlanEntry(Base):
    """Wat Tunis per productieorder (POT) invult; de rest komt uit het ERP."""

    __tablename__ = "plan_entries"

    order_num: Mapped[str] = mapped_column(String(20), primary_key=True)
    in_production: Mapped[float | None] = mapped_column(nullable=True)
    at_girls: Mapped[float | None] = mapped_column(nullable=True)
    ready: Mapped[float | None] = mapped_column(nullable=True)
    urgent: Mapped[bool] = mapped_column(Boolean, default=False)
    remark: Mapped[str] = mapped_column(Text, default="")
    latest_departure: Mapped[date | None] = mapped_column(Date, nullable=True)
    machine: Mapped[str] = mapped_column(String(30), default="")
    sequence: Mapped[int | None] = mapped_column(Integer, nullable=True)
    updated_by: Mapped[str] = mapped_column(String(255), default="")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class PlanChange(Base):
    """Geschiedenis: wie wijzigde wat aan de planning."""

    __tablename__ = "plan_changes"

    id: Mapped[int] = mapped_column(primary_key=True)
    order_num: Mapped[str] = mapped_column(String(20), index=True, default="")
    truck_id: Mapped[int | None] = mapped_column(Integer, index=True, nullable=True)
    field: Mapped[str] = mapped_column(String(50))
    old: Mapped[str] = mapped_column(Text, default="")
    new: Mapped[str] = mapped_column(Text, default="")
    user: Mapped[str] = mapped_column(String(255))
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, index=True)


class Truck(Base):
    """Camion van Tunis naar Diest met zijn paklijst."""

    __tablename__ = "trucks"

    id: Mapped[int] = mapped_column(primary_key=True)
    number: Mapped[str] = mapped_column(String(20), index=True)
    plate: Mapped[str] = mapped_column(String(30), default="")
    departure: Mapped[date | None] = mapped_column(Date, nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="gepland")  # gepland, vertrokken, aangekomen
    remark: Mapped[str] = mapped_column(Text, default="")
    created_by: Mapped[str] = mapped_column(String(255), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    lines: Mapped[list["TruckLine"]] = relationship(back_populates="truck", cascade="all, delete-orphan",
                                                    order_by="TruckLine.position")


class TruckLine(Base):
    __tablename__ = "truck_lines"

    id: Mapped[int] = mapped_column(primary_key=True)
    truck_id: Mapped[int] = mapped_column(ForeignKey("trucks.id", ondelete="CASCADE"), index=True)
    position: Mapped[int] = mapped_column(Integer, default=0)
    order_num: Mapped[str] = mapped_column(String(20), index=True, default="")
    item_num: Mapped[str] = mapped_column(String(30), default="")
    description: Mapped[str] = mapped_column(String(255), default="")
    pallets: Mapped[int | None] = mapped_column(Integer, nullable=True)
    boxes_per_pallet: Mapped[int | None] = mapped_column(Integer, nullable=True)
    box_format: Mapped[str] = mapped_column(String(50), default="")
    layers: Mapped[int | None] = mapped_column(Integer, nullable=True)
    pieces_per_box: Mapped[float | None] = mapped_column(nullable=True)
    weight_per_box: Mapped[float | None] = mapped_column(nullable=True)
    pallet_ids: Mapped[str] = mapped_column(Text, default="")
    remark: Mapped[str] = mapped_column(String(255), default="")
    truck: Mapped[Truck] = relationship(back_populates="lines")


class PaperStock(Base):
    """Papier- en filmvoorraad in Tunis per GR-code (vroeger "stock Ridha")."""

    __tablename__ = "paper_stock"

    item_num: Mapped[str] = mapped_column(String(30), primary_key=True)
    description: Mapped[str] = mapped_column(String(255), default="")
    width_cm: Mapped[float | None] = mapped_column(nullable=True)
    grammage: Mapped[float | None] = mapped_column(nullable=True)
    rolls: Mapped[float | None] = mapped_column(nullable=True)
    stock_kg: Mapped[float | None] = mapped_column(nullable=True)
    remark: Mapped[str] = mapped_column(String(255), default="")
    updated_by: Mapped[str] = mapped_column(String(255), default="")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class PaperShipment(Base):
    """Papier of film onderweg naar Tunis (vroeger blad "Wesly")."""

    __tablename__ = "paper_shipments"

    id: Mapped[int] = mapped_column(primary_key=True)
    item_num: Mapped[str] = mapped_column(String(30), index=True)
    description: Mapped[str] = mapped_column(String(255), default="")
    kg: Mapped[float] = mapped_column(default=0)
    carrier: Mapped[str] = mapped_column(String(100), default="")
    sent: Mapped[date | None] = mapped_column(Date, nullable=True)
    eta: Mapped[date | None] = mapped_column(Date, nullable=True)
    arrived: Mapped[bool] = mapped_column(Boolean, default=False)
    created_by: Mapped[str] = mapped_column(String(255), default="")


class Machine(Base):
    __tablename__ = "machines"

    code: Mapped[str] = mapped_column(String(30), primary_key=True)
    name: Mapped[str] = mapped_column(String(100), default="")
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class ArticleProduction(Base):
    """Productiegegevens per artikel (vroeger "Ideal machine" en pcs/équipe)."""

    __tablename__ = "article_production"

    item_num: Mapped[str] = mapped_column(String(30), primary_key=True)
    machine: Mapped[str] = mapped_column(String(30), default="")
    glue1: Mapped[str] = mapped_column(String(50), default="")
    glue2: Mapped[str] = mapped_column(String(50), default="")
    bottom_glue: Mapped[str] = mapped_column(String(50), default="")
    pieces_per_shift: Mapped[float | None] = mapped_column(nullable=True)
    pieces_per_pallet: Mapped[float | None] = mapped_column(nullable=True)
    remark: Mapped[str] = mapped_column(Text, default="")
    updated_by: Mapped[str] = mapped_column(String(255), default="")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class ProductionRun(Base):
    """Registratie van een productierun (vroeger "renseignement sur les échantillons")."""

    __tablename__ = "production_runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    machine: Mapped[str] = mapped_column(String(30), index=True)
    item_num: Mapped[str] = mapped_column(String(30), index=True)
    order_num: Mapped[str] = mapped_column(String(20), index=True, default="")
    day: Mapped[date] = mapped_column(Date, index=True)
    quantity: Mapped[float] = mapped_column(default=0)
    hours: Mapped[float | None] = mapped_column(nullable=True)
    waste_kg: Mapped[float | None] = mapped_column(nullable=True)
    hot_glue: Mapped[str] = mapped_column(String(50), default="")
    soft_glue: Mapped[str] = mapped_column(String(50), default="")
    bottom_glue: Mapped[str] = mapped_column(String(50), default="")
    paraffin: Mapped[str] = mapped_column(String(100), default="")
    film: Mapped[str] = mapped_column(String(100), default="")
    paper: Mapped[str] = mapped_column(String(100), default="")
    remark: Mapped[str] = mapped_column(Text, default="")
    created_by: Mapped[str] = mapped_column(String(255), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


# --- Leveringsslots: leveranciers melden hun levering aan op een tijdslot aan een poort ---


class SupplierLogin(Base):
    """Aanmelding voor een leverancier uit het ERP (odisy Supplier). Losstaand van de interne gebruikers."""

    __tablename__ = "supplier_logins"

    id: Mapped[int] = mapped_column(primary_key=True)
    supplier_num: Mapped[str] = mapped_column(String(20), index=True)
    supplier_name: Mapped[str] = mapped_column(String(255), default="")
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(255), default="")
    password_hash: Mapped[str] = mapped_column(String(255))
    must_change_password: Mapped[bool] = mapped_column(Boolean, default=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_by: Mapped[str] = mapped_column(String(255), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    last_login: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class DockGate(Base):
    """Een laadpoort met de maximale lading per tijdslot."""

    __tablename__ = "dock_gates"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(50))
    kind: Mapped[str] = mapped_column(String(20), default="vrachtwagen")  # vrachtwagen, container, gemengd
    max_pallets: Mapped[int] = mapped_column(Integer, default=26)
    max_containers: Mapped[int] = mapped_column(Integer, default=0)
    position: Mapped[int] = mapped_column(Integer, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class DockConfig(Base):
    """Openingsuren en regels voor het boeken (één rij)."""

    __tablename__ = "dock_config"

    id: Mapped[int] = mapped_column(primary_key=True)
    day_start: Mapped[str] = mapped_column(String(5), default="07:00")
    day_end: Mapped[str] = mapped_column(String(5), default="17:00")
    slot_minutes: Mapped[int] = mapped_column(Integer, default=60)
    breaks: Mapped[str] = mapped_column(String(100), default="12:00-13:00")  # bv. "12:00-13:00, 15:30-15:45"
    weekdays: Mapped[str] = mapped_column(String(20), default="1,2,3,4,5")  # 1 = maandag
    days_ahead: Mapped[int] = mapped_column(Integer, default=28)
    min_notice_hours: Mapped[int] = mapped_column(Integer, default=12)
    closed_days: Mapped[str] = mapped_column(Text, default="")  # datums JJJJ-MM-DD, één per regel, met optionele reden


class Delivery(Base):
    """Een aangemelde levering (afspraak) op een tijdslot."""

    __tablename__ = "deliveries"

    id: Mapped[int] = mapped_column(primary_key=True)
    supplier_num: Mapped[str] = mapped_column(String(20), index=True)
    supplier_name: Mapped[str] = mapped_column(String(255), default="")
    day: Mapped[date] = mapped_column(Date, index=True)
    start: Mapped[str] = mapped_column(String(5))  # HH:MM
    gate_id: Mapped[int] = mapped_column(ForeignKey("dock_gates.id"), index=True)
    pallets: Mapped[int] = mapped_column(Integer, default=0)
    containers: Mapped[int] = mapped_column(Integer, default=0)
    carrier: Mapped[str] = mapped_column(String(255), default="")
    plate: Mapped[str] = mapped_column(String(50), default="")
    remark: Mapped[str] = mapped_column(Text, default="")
    po_nums: Mapped[str] = mapped_column(String(500), default="")  # bestelbonnummers, komma-gescheiden
    status: Mapped[str] = mapped_column(String(20), default="gepland", index=True)
    created_by: Mapped[str] = mapped_column(String(255), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_by: Mapped[str] = mapped_column(String(255), default="")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    arrived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    unloaded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


# ---------- Aankoopfacturen goedkeuren (afdeling Boekhouding) ----------


class InvoiceSupplier(Base):
    """Per leverancier: wie de facturen goedkeurt en inboekt, en of het goederen of diensten zijn."""

    __tablename__ = "invoice_suppliers"

    id: Mapped[int] = mapped_column(primary_key=True)
    supplier_num: Mapped[str] = mapped_column(String(20), unique=True, index=True)
    supplier_name: Mapped[str] = mapped_column(String(255), default="")
    kind: Mapped[str] = mapped_column(String(10), default="auto")  # auto, goederen, diensten
    approver_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    booker_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    updated_by: Mapped[str] = mapped_column(String(255), default="")
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class InvoiceSubstitute(Base):
    """Vervanging tijdens verlof: van..tot en met staan de facturen van de goedkeurder ook bij de vervanger."""

    __tablename__ = "invoice_substitutes"

    id: Mapped[int] = mapped_column(primary_key=True)
    approver_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    substitute_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    date_from: Mapped[date] = mapped_column(Date)
    date_to: Mapped[date] = mapped_column(Date)
    created_by: Mapped[str] = mapped_column(String(255), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class PurchaseInvoice(Base):
    """Een aankoopfactuur of creditnota uit de mailbox (Peppol-XML of pdf) of manueel opgeladen.

    status: niet_herkend (leverancier onbekend), te_keuren, op_wacht, goedgekeurd (klaar om in te boeken),
    ingeboekt (boekingsnummer ingevuld), geweigerd (geen factuur voor ACE / dubbel).
    """

    __tablename__ = "purchase_invoices"

    id: Mapped[int] = mapped_column(primary_key=True)
    source: Mapped[str] = mapped_column(String(10), default="pdf")  # peppol, pdf
    doc_type: Mapped[str] = mapped_column(String(10), default="factuur")  # factuur, creditnota
    mail_id: Mapped[str] = mapped_column(String(500), default="", index=True)
    mail_from: Mapped[str] = mapped_column(String(255), default="")
    mail_subject: Mapped[str] = mapped_column(String(500), default="")
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, index=True)
    supplier_num: Mapped[str] = mapped_column(String(20), default="", index=True)
    supplier_name: Mapped[str] = mapped_column(String(255), default="")
    supplier_vat: Mapped[str] = mapped_column(String(40), default="")
    invoice_number: Mapped[str] = mapped_column(String(100), default="", index=True)
    invoice_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    currency: Mapped[str] = mapped_column(String(3), default="EUR")
    total_excl: Mapped[float | None] = mapped_column(Float, nullable=True)
    total_vat: Mapped[float | None] = mapped_column(Float, nullable=True)
    total_incl: Mapped[float | None] = mapped_column(Float, nullable=True)
    po_num: Mapped[str] = mapped_column(String(50), default="")
    payment_ref: Mapped[str] = mapped_column(String(100), default="")  # gestructureerde mededeling
    kind: Mapped[str] = mapped_column(String(10), default="diensten")  # goederen, diensten
    status: Mapped[str] = mapped_column(String(15), default="te_keuren", index=True)
    remark: Mapped[str] = mapped_column(Text, default="")
    approved_by: Mapped[str] = mapped_column(String(255), default="")
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    hold_by: Mapped[str] = mapped_column(String(255), default="")
    hold_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    booking_number: Mapped[str] = mapped_column(String(50), default="")
    booked_by: Mapped[str] = mapped_column(String(255), default="")
    booked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    pdf_sha: Mapped[str] = mapped_column(String(64), default="")  # leesbare factuur (pdf) in de archiefmap
    pdf_name: Mapped[str] = mapped_column(String(255), default="")
    xml_sha: Mapped[str] = mapped_column(String(64), default="")  # Peppol-XML in de archiefmap
    # Pdf zonder Peppol: door de AI gelezen. "", bezig, handmatig (Claude Desktop), klaar, fout.
    ai_status: Mapped[str] = mapped_column(String(10), default="")
    ai_note: Mapped[str] = mapped_column(Text, default="")  # twijfels van de AI of de foutmelding
    archive_doc_id: Mapped[int | None] = mapped_column(Integer, nullable=True)  # na inboeken in het archief
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    lines: Mapped[list["PurchaseInvoiceLine"]] = relationship(
        back_populates="invoice", cascade="all, delete-orphan", order_by="PurchaseInvoiceLine.position"
    )
    events: Mapped[list["InvoiceEvent"]] = relationship(
        back_populates="invoice", cascade="all, delete-orphan", order_by="InvoiceEvent.id"
    )


class PurchaseInvoiceLine(Base):
    """Factuurlijn, met (bij goederen) de vergelijking met bestelbon en ontvangst, en het project."""

    __tablename__ = "purchase_invoice_lines"

    id: Mapped[int] = mapped_column(primary_key=True)
    invoice_id: Mapped[int] = mapped_column(ForeignKey("purchase_invoices.id", ondelete="CASCADE"), index=True)
    position: Mapped[int] = mapped_column(Integer, default=0)
    description: Mapped[str] = mapped_column(Text, default="")
    item_num: Mapped[str] = mapped_column(String(50), default="")  # ACE-artikel (koper) of gevonden via bestelbon
    supplier_item_num: Mapped[str] = mapped_column(String(100), default="")
    quantity: Mapped[float | None] = mapped_column(Float, nullable=True)
    unit: Mapped[str] = mapped_column(String(20), default="")
    unit_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    amount: Mapped[float | None] = mapped_column(Float, nullable=True)
    po_num: Mapped[str] = mapped_column(String(50), default="")
    po_line: Mapped[int | None] = mapped_column(Integer, nullable=True)
    ordered: Mapped[float | None] = mapped_column(Float, nullable=True)
    received: Mapped[float | None] = mapped_column(Float, nullable=True)
    po_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    match: Mapped[str] = mapped_column(String(10), default="")  # ok, verschil, leeg = niet vergeleken (diensten)
    match_note: Mapped[str] = mapped_column(Text, default="")
    project: Mapped[str] = mapped_column(String(255), default="")

    invoice: Mapped[PurchaseInvoice] = relationship(back_populates="lines")


class InvoiceEvent(Base):
    """Logboek per factuur: binnengekomen, goedgekeurd, op wacht, vrijgegeven, ingeboekt, ..."""

    __tablename__ = "invoice_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    invoice_id: Mapped[int] = mapped_column(ForeignKey("purchase_invoices.id", ondelete="CASCADE"), index=True)
    user: Mapped[str] = mapped_column(String(255))
    action: Mapped[str] = mapped_column(String(30))
    text: Mapped[str] = mapped_column(Text, default="")
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    invoice: Mapped[PurchaseInvoice] = relationship(back_populates="events")


class InvoiceMail(Base):
    """Mails uit de facturenmailbox die al verwerkt zijn (de app leest de mailbox alleen)."""

    __tablename__ = "invoice_mails"

    id: Mapped[int] = mapped_column(primary_key=True)
    message_id: Mapped[str] = mapped_column(String(500), unique=True)
    received_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    result: Mapped[str] = mapped_column(Text, default="")
    processed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class UserDashboard(Base):
    """Het eigen dashboard van een gebruiker: de gekozen tegels en blokken in zijn volgorde."""

    __tablename__ = "user_dashboards"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    layout: Mapped[str] = mapped_column(Text, default="[]")  # JSON-lijst met tegel-id's
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, onupdate=_now)


class VisitReport(Base):
    """Bezoekverslag van een vertegenwoordiger bij een klant (de klant zelf staat in Adequat)."""

    __tablename__ = "visit_reports"

    id: Mapped[int] = mapped_column(primary_key=True)
    customer_num: Mapped[str] = mapped_column(String(20), index=True)
    customer_name: Mapped[str] = mapped_column(String(255), default="")
    visit_date: Mapped[date] = mapped_column(Date, index=True)
    contact: Mapped[str] = mapped_column(String(255), default="")
    note: Mapped[str] = mapped_column(Text, default="")
    author_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now, onupdate=_now)

    author: Mapped[User] = relationship()
    photos: Mapped[list["VisitPhoto"]] = relationship(back_populates="report", cascade="all, delete-orphan",
                                                      order_by="VisitPhoto.id")
    actions: Mapped[list["FollowUp"]] = relationship(back_populates="report", order_by="FollowUp.id")


class VisitPhoto(Base):
    __tablename__ = "visit_photos"

    id: Mapped[int] = mapped_column(primary_key=True)
    report_id: Mapped[int] = mapped_column(ForeignKey("visit_reports.id", ondelete="CASCADE"), index=True)
    filename: Mapped[str] = mapped_column(String(255))
    media_type: Mapped[str] = mapped_column(String(100))
    size: Mapped[int] = mapped_column(Integer)
    content: Mapped[bytes] = mapped_column(LargeBinary)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)

    report: Mapped[VisitReport] = relationship(back_populates="photos")


class FollowUp(Base):
    """Opvolgactie (bv. "staal sturen"), meestal uit een bezoekverslag, voor een collega of jezelf."""

    __tablename__ = "follow_ups"

    id: Mapped[int] = mapped_column(primary_key=True)
    report_id: Mapped[int | None] = mapped_column(ForeignKey("visit_reports.id", ondelete="SET NULL"), index=True,
                                                  nullable=True)
    customer_num: Mapped[str] = mapped_column(String(20), default="", index=True)
    customer_name: Mapped[str] = mapped_column(String(255), default="")
    title: Mapped[str] = mapped_column(String(500))
    assignee_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    status: Mapped[str] = mapped_column(String(10), default="open", index=True)  # open, bezig, klaar
    seen: Mapped[bool] = mapped_column(Boolean, default=False)  # gezien door wie de actie kreeg
    created_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    done_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    report: Mapped[VisitReport | None] = relationship(back_populates="actions")
    assignee: Mapped[User] = relationship(foreign_keys=[assignee_id])
    created_by: Mapped[User] = relationship(foreign_keys=[created_by_id])
