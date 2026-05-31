"""
Prescription service - Contains all business logic for prescription operations
"""

from uuid import uuid4
import re
from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.user import User
from app.models.prescription import Prescription
from app.models.patient import Patient


class PrescriptionService:
    def __init__(self, db: Session, current_user: User):
        self.db = db
        self.current_user = current_user
    
    def validate_prescription_data(self, payload: dict):
        """Validate all mandatory fields for prescription"""
        missing_fields = []
        
        # Check mandatory fields
        if not payload.get("patient_id"):
            missing_fields.append("patient_id")
        if not payload.get("drug_name"):
            missing_fields.append("drug_name")
        
        # Validate dosage format if provided
        dosage = payload.get("dosage")
        if dosage and not re.match(r'^\d+(\.\d+)?\s*(mg|g|ml|tablet|capsule)$', dosage, re.IGNORECASE):
            raise HTTPException(
                status_code=400, 
                detail="Invalid dosage format. Examples: '500mg', '10ml', '2tablet'"
            )
        
        # Validate duration format if provided
        duration = payload.get("duration")
        if duration and not re.match(r'^\d+\s*(days?|weeks?)$', duration, re.IGNORECASE):
            raise HTTPException(
                status_code=400, 
                detail="Invalid duration format. Examples: '5 days', '2 weeks'"
            )
        
        # Validate quantity if provided
        quantity = payload.get("quantity")
        if quantity:
            try:
                int(quantity)
            except (ValueError, TypeError):
                raise HTTPException(status_code=400, detail="Quantity must be a number")
        
        # Validate method if provided
        method = payload.get("method")
        if method:
            valid_methods = ['oral', 'topical', 'intravenous', 'intramuscular', 'subcutaneous']
            if method.lower() not in valid_methods:
                raise HTTPException(
                    status_code=400, 
                    detail=f"Method must be one of: {', '.join(valid_methods)}"
                )
        
        if missing_fields:
            raise HTTPException(
                status_code=400, 
                detail=f"Missing mandatory fields: {', '.join(missing_fields)}"
            )
        
        return payload
    
    def create_prescription(self, payload: dict):
        """Create a new prescription with validation"""
        # Validate mandatory fields
        self.validate_prescription_data(payload)
        
        # Check if patient exists
        patient = self.db.query(Patient).filter(Patient.id == payload.get("patient_id")).first()
        if not patient:
            raise HTTPException(status_code=404, detail="Patient not found")
        
        # Auto-capitalize drug name
        drug_name = payload["drug_name"].capitalize()
        
        prescription = Prescription(
            id=uuid4(),
            patient_id=payload["patient_id"],
            prescribed_by=self.current_user.id,
            drug_name=drug_name,
            drug_type=payload.get("drug_type"),
            dosage=payload.get("dosage"),
            duration=payload.get("duration"),
            method=payload.get("method"),
            quantity=payload.get("quantity"),
            unit=payload.get("unit"),
            notes=payload.get("notes")
        )
        
        self.db.add(prescription)
        self.db.commit()
        self.db.refresh(prescription)
        
        # Build response message
        response_msg = f"✅ Prescription created for {patient.first_name} {patient.last_name}!"
        response_msg += f"\n💊 Drug: {drug_name}"
        if payload.get("dosage"):
            response_msg += f"\n📊 Dosage: {payload['dosage']}"
        if payload.get("duration"):
            response_msg += f"\n⏰ Duration: {payload['duration']}"
        if payload.get("method"):
            response_msg += f"\n💉 Method: {payload['method']}"
        if payload.get("quantity"):
            response_msg += f"\n🔢 Quantity: {payload['quantity']} {payload.get('unit', '')}"
        
        return {
            "message": response_msg,
            "prescription_id": str(prescription.id),
            "patient_name": f"{patient.first_name} {patient.last_name}",
            "drug_name": drug_name
        }