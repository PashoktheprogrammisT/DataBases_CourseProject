import re
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_validator,
)

Id = Annotated[int, Field(gt=0, le=2147483647)]
BodyId = Annotated[int, Field(strict=True, gt=0, le=2147483647)]
Name = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=2, max_length=100)
]
Weight = Annotated[Decimal, Field(gt=0, le=1000, decimal_places=3)]


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Person(Model):
    name: Name
    phone: str = Field(pattern=r"^\+7[0-9]{10}$")

    @field_validator("phone", mode="before")
    @classmethod
    def normalize(cls, value):
        return (
            re.sub(r"[ ()-]", "", value) if isinstance(value, str) else value
        )


class Courier(Person):
    active: bool


class District(Model):
    name: Name = Field(max_length=80)


class Address(Model):
    district_id: BodyId
    address: Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=3, max_length=150),
    ]


class Tariff(District):
    base: Decimal = Field(gt=0, le=100000, decimal_places=2)
    per_kg: Decimal = Field(ge=0, le=10000, decimal_places=2)
    max_kg: Weight


class Parcel(Model):
    description: Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=1, max_length=100),
    ]
    weight: Weight


class Order(Model):
    client_id: BodyId
    pickup: Address
    dropoff: Address
    tariff_id: BodyId
    comment: str = Field(default="", max_length=300)
    items: list[Parcel] = Field(min_length=1, max_length=50)


class OrderUpdate(Order):
    version: BodyId


class Assignment(Model):
    courier_id: BodyId


class Payment(Model):
    amount: Decimal = Field(gt=0, lt=100000000, decimal_places=2)
    method: Literal["cash", "card"]


class Record(BaseModel):
    id: int


class Event(BaseModel):
    status: str
    changed_at: datetime


class Details(Record):
    version: int
    client_id: int
    client: str
    phone: str
    courier: str | None
    courier_id: int | None
    created_at: datetime
    status: str
    tariff: str
    tariff_id: int
    cost: Decimal
    comment: str
    pickup: str
    pickup_area: str
    pickup_district_id: int
    dropoff: str
    district: str
    district_id: int
    items: list[Parcel]
    history: list[Event]
    payment: dict[str, Any] | None


class Paging(Model):
    q: str = Field("", max_length=100)
    sort: int | None = Field(None, ge=1)
    direction: Literal["asc", "desc"] | None = None
    page: int = Field(1, ge=1)


class Filters(Paging):
    status: (
        Literal[
            "new",
            "assigned",
            "transit",
            "delivered",
            "cancelled",
            "working",
            "closed",
        ]
        | None
    ) = None
    district_id: Id | None = None
    since: date | None = None
    until: date | None = None


class ReportFilter(Paging):
    client_id: Id | None = None


class Page(BaseModel):
    headers: list[str]
    data: list[dict[str, Any]]
    page: int
    pages: int
    count: int
    sort: int
    direction: str


class Imported(BaseModel):
    count: int
    errors: list[str]
