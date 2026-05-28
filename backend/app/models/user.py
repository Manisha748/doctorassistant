from sqlalchemy import Column, String
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
import uuid

from app.core.database import Base
from app.models.base import (
    TimestampMixin,
    SoftDeleteMixin
)

class User(
    Base,
    TimestampMixin,
    SoftDeleteMixin
):

    __tablename__ = "users"

    id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4
    )

    role = Column(String, nullable=False)

    registration_number = Column(String)

    first_name = Column(String)

    last_name = Column(String)

    email = Column(
        String,
        unique=True,
        nullable=False
    )

    mobile_number = Column(String)

    qualification = Column(String)

    department = Column(String)

    password_hash = Column(String)

    patients = relationship(
        "Patient",
        back_populates="doctor"
    )

    # Update this relationship to use prescribed_by
    prescriptions = relationship(
        "Prescription",
        back_populates="doctor",
        foreign_keys="[Prescription.prescribed_by]"  # Add this line
    )