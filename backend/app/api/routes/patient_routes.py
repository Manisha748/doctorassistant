"""
Patients CRUD routes
"""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.dependencies import get_db, get_current_user
from app.models.user import User
from app.services.patient_service import PatientService

router = APIRouter()


@router.post("/")
def create_patient(
    payload: dict,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """Create a new patient"""
    service = PatientService(db, current_user)
    return service.create_patient(payload)