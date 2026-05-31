"""
Patient service - Contains all business logic for patient CRUD operations
"""

from uuid import uuid4
from datetime import date
import re
from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.user import User
from app.models.patient import Patient


class PatientService:
    def __init__(self, db: Session, current_user: User):
        self.db = db
        self.current_user = current_user
    
    @staticmethod
    def calculate_age(born: date) -> int:
        """Calculate age from date of birth"""
        today = date.today()
        return today.year - born.year - ((today.month, today.day) < (born.month, born.day))
    
    def validate_patient_data(self, payload: dict):
        """Validate all mandatory fields"""
        missing_fields = []
        
        # Check mandatory fields
        if not payload.get("first_name"):
            missing_fields.append("first_name")
        if not payload.get("last_name"):
            missing_fields.append("last_name")
        if not payload.get("dob"):
            missing_fields.append("dob (date of birth)")
        if not payload.get("gender"):
            missing_fields.append("gender")
        if not payload.get("mobile_number"):
            missing_fields.append("mobile_number")
        if not payload.get("address"):
            missing_fields.append("address")
        if not payload.get("emergency_contact"):
            missing_fields.append("emergency_contact")
        
        if missing_fields:
            raise HTTPException(
                status_code=400, 
                detail=f"Missing mandatory fields: {', '.join(missing_fields)}"
            )
        
        # Validate mobile number (10 digits)
        mobile = payload.get("mobile_number")
        if mobile and not re.match(r'^\d{10}$', mobile):
            raise HTTPException(status_code=400, detail="Mobile number must be exactly 10 digits")
        
        # Validate emergency contact (10 digits)
        emergency = payload.get("emergency_contact")
        if emergency and not re.match(r'^\d{10}$', emergency):
            raise HTTPException(status_code=400, detail="Emergency contact must be exactly 10 digits")
        
        # Validate gender
        gender = payload.get("gender")
        if gender and gender.lower() not in ['male', 'female', 'other']:
            raise HTTPException(status_code=400, detail="Gender must be Male, Female, or Other")
        
        # Validate DOB (not in future)
        dob = payload.get("dob")
        if dob:
            try:
                if isinstance(dob, str):
                    dob = date.fromisoformat(dob)
                if dob > date.today():
                    raise HTTPException(status_code=400, detail="Date of birth cannot be in the future")
            except:
                raise HTTPException(status_code=400, detail="Invalid date format. Use YYYY-MM-DD")
        
        return payload
    
    def create_patient(self, payload: dict):
        """Create a new patient with validation"""
        # Validate all mandatory fields
        self.validate_patient_data(payload)
        
        # Calculate age from DOB if provided
        age = None
        dob = payload.get("dob")
        if dob:
            if isinstance(dob, str):
                dob = date.fromisoformat(dob)
            age = self.calculate_age(dob)
        
        patient = Patient(
            id=uuid4(),
            first_name=payload["first_name"],
            last_name=payload["last_name"],
            age=age,  # Auto-calculated from DOB
            gender=payload["gender"],
            mobile_number=payload["mobile_number"],
            dob=dob,
            address=payload["address"],
            emergency_contact=payload["emergency_contact"],
            created_by=self.current_user.id
        )
        
        self.db.add(patient)
        self.db.commit()
        self.db.refresh(patient)
        
        return {
            "message": "Patient created successfully",
            "patient_id": str(patient.id),
            "age": age
        }