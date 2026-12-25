from typing import Annotated, Literal

from pydantic import field_validator, AwareDatetime, BaseModel, ConfigDict, Field, FiniteFloat, StringConstraints


class Payload(BaseModel):
    model_config = ConfigDict(extra="forbid", from_attributes=True)

    @field_validator("*", mode="before")
    @classmethod
    def reject_null_bytes(cls, value):
        if isinstance(value, str) and "\x00" in value:
            raise ValueError("Invalid control character")
        return value


class Login(Payload):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)


Role = Literal["admin", "engineer", "operator"]


class UserCreate(Payload):
    username: Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[A-Za-z0-9_.-]{1,64}$")]
    password: str = Field(min_length=16, max_length=256, repr=False)
    role: Role


    @field_validator("password")
    @classmethod
    def valid_password(cls, value):
        if not value.strip() or not value.isprintable():
            raise ValueError("Choose a printable password")
        return value


class UserOut(Payload):
    id: int
    username: str
    role: Role


class ManagedUser(UserOut):
    active: bool


class UserUpdate(Payload):
    role: Role | None = None
    active: bool | None = None


class Token(Payload):
    access_token: str
    token_type: str = "bearer"


Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Status = Literal["unknown", "operational", "under_maintenance", "offline"]


class MachineUpdate(Payload):
    name: Label | None = None
    machine_type: Label | None = None
    location: Label | None = None
    operational_status: Status | None = None
    active: bool | None = None


class MachineIn(Payload):
    machine_type: Label = "Turbofan"
    location: Label = "Unspecified"
    operational_status: Status = "unknown"
    code: Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[A-Z0-9_-]{1,64}$")]
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    family: Literal["FD001"] = "FD001"


class MachineOut(MachineIn):
    active: bool
    id: int


Measurement = Annotated[FiniteFloat, Field(strict=True)]


class Sensors(Payload):
    sensor_2: Measurement
    sensor_3: Measurement
    sensor_4: Measurement
    sensor_7: Measurement
    sensor_11: Measurement
    sensor_15: Measurement


class ReadingIn(Payload):
    cycle: int = Field(strict=True, ge=1, le=2147483647)
    observed_at: AwareDatetime
    sensors: Sensors


class ReadingOut(ReadingIn):
    id: int
    machine_id: int
