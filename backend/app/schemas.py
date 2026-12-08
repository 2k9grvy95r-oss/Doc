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


class ArticleDetail(ArticleSummary):
    stock_unit: str = ""
    weight: float | None = None
    origin_country: str = ""
    ean_codes: list[str] = []
    specifications: list[ArticleSpec] = []
