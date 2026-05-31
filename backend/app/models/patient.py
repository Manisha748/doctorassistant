from sqlalchemy import (
    Column,
    String,
    Integer,
    Date,
    ForeignKey
)

from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship

import uuid

from app.core.database import Base
from app.models.base import (
    TimestampMixin,
    SoftDeleteMixin
)

from app.models.user import User 

class Patient(
    Base,
    TimestampMixin,
    SoftDeleteMixin
):

    __tablename__ = "patients"

    id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4
    )

    first_name = Column(String, nullable=False)

    last_name = Column(String, nullable=False)

    dob = Column(Date)

    age = Column(Integer)

    gender = Column(String)

    mobile_number = Column(String)

    address = Column(String)

    emergency_contact = Column(String)

    created_by = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id")
    )

    doctor = relationship(
        "User",
        back_populates="patients"
    )

    prescriptions = relationship(
        "Prescription",
        back_populates="patient",
        cascade="all, delete-orphan"
    )