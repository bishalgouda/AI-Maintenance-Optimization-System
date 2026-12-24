from sqlalchemy import JSON, Boolean, Float, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True)
    active: Mapped[bool] = mapped_column(default=True)
    password_hash: Mapped[str]
    role: Mapped[str] = mapped_column(default="engineer")


class Machine(Base):
    __tablename__ = "machines"
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(64), unique=True)
    name: Mapped[str]
    family: Mapped[str]
    machine_type: Mapped[str] = mapped_column(default="Turbofan")
    location: Mapped[str] = mapped_column(default="Unspecified")
    operational_status: Mapped[str] = mapped_column(default="unknown")
    active: Mapped[bool] = mapped_column(default=True)


class Reading(Base):
    __tablename__ = "readings"
    __table_args__ = (UniqueConstraint("machine_id", "cycle"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    machine_id: Mapped[int] = mapped_column(ForeignKey("machines.id"))
    cycle: Mapped[int]
    observed_at: Mapped[str]  # UTC ISO-8601, including offset
    sensors: Mapped[dict] = mapped_column(JSON)


class Assessment(Base):
    __tablename__ = "assessments"
    id: Mapped[int] = mapped_column(primary_key=True)
    reading_id: Mapped[int] = mapped_column(ForeignKey("readings.id"), unique=True)
    model_version: Mapped[str]
    anomaly: Mapped[bool] = mapped_column(Boolean)
    failure_score: Mapped[float] = mapped_column(Float)
    deviations: Mapped[dict] = mapped_column(JSON)


class Recommendation(Base):
    __tablename__ = "recommendations"
    id: Mapped[int] = mapped_column(primary_key=True)
    assessment_id: Mapped[int] = mapped_column(ForeignKey("assessments.id"))
    mode: Mapped[str]
    evidence: Mapped[list] = mapped_column(JSON)
    body: Mapped[str] = mapped_column(Text)


class MaintenanceRecord(Base):
    __tablename__ = "maintenance_records"
    id: Mapped[int] = mapped_column(primary_key=True)
    recommendation_id: Mapped[int] = mapped_column(ForeignKey("recommendations.id"))
    technician_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    action: Mapped[str] = mapped_column(Text)
    kind: Mapped[str]
    status: Mapped[str]
    recorded_at: Mapped[str]


class EvidenceSnapshot(Base):
    __tablename__ = "evidence_snapshots"
    __table_args__ = (UniqueConstraint("assessment_id","index_version","top_k"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    assessment_id: Mapped[int] = mapped_column(ForeignKey("assessments.id"))
    index_version: Mapped[str]
    top_k: Mapped[int]
    created_at: Mapped[str]
    payload: Mapped[dict] = mapped_column(JSON)


class RecommendationReview(Base):
    __tablename__ = "recommendation_reviews"
    recommendation_id: Mapped[int] = mapped_column(ForeignKey("recommendations.id"), primary_key=True)
    snapshot_id: Mapped[int] = mapped_column(ForeignKey("evidence_snapshots.id"), unique=True)
    created_at: Mapped[str]
    prompt_version: Mapped[str]
    requested_model: Mapped[str]
    provider_version: Mapped[str | None]
    status: Mapped[str] = mapped_column(default="pending")
    reviewer_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    comment: Mapped[str | None]
    reviewed_at: Mapped[str | None]


class ActionRequest(Base):
    __tablename__ = "action_requests"
    request_id: Mapped[str] = mapped_column(primary_key=True)
    record_id: Mapped[int] = mapped_column(ForeignKey("maintenance_records.id"), unique=True)
