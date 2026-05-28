from sqlalchemy import (
    Column,
    String,
    ForeignKey,
    Text
)

from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship

import uuid

from app.core.database import Base
from app.models.base import (
    TimestampMixin,
    SoftDeleteMixin
)


class Prescription(
    Base,
    TimestampMixin,
    SoftDeleteMixin
):

    __tablename__ = "prescriptions"

    id = Column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4
    )

    patient_id = Column(
        UUID(as_uuid=True),
        ForeignKey("patients.id")
    )

    # Changed from doctor_id to prescribed_by to match database
    prescribed_by = Column(
        UUID(as_uuid=True),
        ForeignKey("users.id")
    )

    drug_name = Column(String, nullable=False)

    drug_type = Column(String)

    dosage = Column(String)

    duration = Column(String)

    method = Column(String)

    quantity = Column(String)

    unit = Column(String)

    notes = Column(Text)

    patient = relationship(
        "Patient",
        back_populates="prescriptions"
    )

    doctor = relationship(
        "User",
        back_populates="prescriptions",
        foreign_keys=[prescribed_by]  # Specify the foreign key
    )