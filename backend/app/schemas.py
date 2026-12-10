from datetime import date
from pydantic import BaseModel, ConfigDict, Field


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    name: str
    is_admin: bool
    is_active: bool
    auth_source: str = "local"
    username: str = ""


class UserUpdate(BaseModel):
    is_admin: bool | None = None
    is_active: bool | None = None


class UserCreate(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    name: str = Field(min_length=1, max_length=255)
    password: str = Field(min_length=10)
    is_admin: bool = False


class ArticleSummary(BaseModel):
    item_num: str
    description: str
    description2: str = ""
    groups: list[str] = []


class ArticleSpec(BaseModel):
    spec_id: str
    name: str = ""
    value: str
    # Per taal ("nl", "fr", "en"); ontbrekende talen zijn niet ingevuld.
    names: dict[str, str] = {}
    values: dict[str, str] = {}


class SupplierSummary(BaseModel):
    supplier_num: str
    name: str
    blocked: bool = False


class SupplierItem(BaseModel):
    """Een ACE-artikel dat bij een leverancier gekocht wordt (odisy SuppItem)."""

    item_num: str
    description: str = ""
    supplier_item_num: str = ""
    supplier_description: str = ""
    groups: list[str] = []


class Packaging(BaseModel):
    """De verpakkingseenheid (ItemUnit met eenheid VERP) in het ERP."""

    unit: str
    quantity: float | None = None  # aantal voorraadeenheden per verpakking
    gross_weight: float | None = None
    net_weight: float | None = None


class ArticleDetail(ArticleSummary):
    stock_unit: str = ""
    weight: float | None = None
    origin_country: str = ""
    ean_codes: list[str] = []
    specifications: list[ArticleSpec] = []
    # Omschrijvingen per taal ("nl", "fr", "en") uit adeq Descrip.
    descriptions: dict[str, str] = {}
    descriptions2: dict[str, str] = {}
    packaging: Packaging | None = None


class ProductionOrder(BaseModel):
    """Productieorder (odisy MnfOrdM)."""

    order_num: str
    item_num: str
    status: str = ""
    order_date: date | None = None
    plan_date: date | None = None
    plan_week: int | None = None
    shift: str = ""
    finish_date: date | None = None
    plan_qty: float | None = None
    done_qty: float | None = None
    unit: str = ""
    customer_order: str = ""
    group: str = ""


class MachineLoad(BaseModel):
    """Geplande capaciteit per machine en dag (odisy MnfCapD)."""

    day: date
    machine: str
    available: float = 0
    planned: float = 0
