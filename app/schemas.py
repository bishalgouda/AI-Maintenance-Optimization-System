from typing import Annotated, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, FiniteFloat, StringConstraints


class Payload(BaseModel):
    model_config = ConfigDict(extra="forbid", from_attributes=True)


class Login(Payload):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)


Role = Literal["admin", "engineer", "operator"]


class UserCreate(Payload):
    username: Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[A-Za-z0-9_.-]{1,64}$")]
    password: str = Field(min_length=16, max_length=256, repr=False)
    role: Role


class UserOut(Payload):
    id: int
    username: str
    role: Role


class Token(Payload):
    access_token: str
    token_type: str = "bearer"


class MachineIn(Payload):
    code: Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[A-Z0-9_-]{1,64}$")]
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
    family: Literal["FD001"] = "FD001"


class MachineOut(MachineIn):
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
