"""
Query handlers for viewing and searching with interruption support
"""

from sqlalchemy.orm import Session
from typing import Dict, Any, Tuple

from app.models.patient import Patient
from app.models.prescription import Prescription
from app.schemas.chat_schema import ChatResponse
from app.utils.extraction_helper import (
    format_patient_display, format_prescription_display,
    find_patient_by_name, find_patients_by_name_partial,
    format_patient_list_for_selection
)
from app.core.memory_manager import update_memory, reset_memory
from app.core.intent_resolver import detect_interruption


def handle_view_patients(
    db: Session,
    patient_name: str = None,
    memory: Dict[str, Any] = None,
    user_id: str = None
) -> ChatResponse:
    """Handle view all patients with interruption support"""
    
    if memory and user_id:
        interruption = detect_interruption("view patients", memory.get('mode'))
        if interruption['action'] == 'cancel':
            reset_memory(user_id)
            return ChatResponse(response=interruption['message'], suggestions=["Add patient", "Add prescription"])
    
    patients = db.query(Patient).filter(Patient.is_deleted == False).limit(20).all()
    
    if patients:
        patient_list = "\n".join([format_patient_display(p) for p in patients])
        return ChatResponse(
            response=f"📋 Your patients ({len(patients)}):\n{patient_list}",
            suggestions=["Add patient", "Add prescription", "Statistics", "Search patient"]
        )
    
    return ChatResponse(
        response="📋 No patients yet. Say 'Add patient' to add one!",
        suggestions=["Add patient"]
    )


def handle_view_prescriptions(
    db: Session,
    patient_name: str = None,
    memory: Dict[str, Any] = None,
    user_id: str = None
) -> ChatResponse:
    """Handle view prescriptions (all or for specific patient) - FIXED with better lookup"""
    
    if memory and user_id:
        interruption = detect_interruption("view prescriptions", memory.get('mode'))
        if interruption['action'] == 'cancel':
            reset_memory(user_id)
            return ChatResponse(response=interruption['message'], suggestions=["Add patient", "Add prescription"])
    
    # IMPORTANT: Check if patient_name is provided and not empty
    if patient_name and patient_name.strip():
        # Better patient lookup - case insensitive and flexible
        search_name = patient_name.strip().lower()
        
        # Try multiple search strategies
        patients = []
        
        # Strategy 1: Partial match on first name OR last name
        patients = db.query(Patient).filter(
            (Patient.first_name.ilike(f"%{search_name}%")) |
            (Patient.last_name.ilike(f"%{search_name}%")),
            Patient.is_deleted == False
        ).all()
        
        # Strategy 2: If no results, try exact match on full name
        if not patients:
            patients = db.query(Patient).filter(
                (Patient.first_name + " " + Patient.last_name).ilike(f"%{search_name}%"),
                Patient.is_deleted == False
            ).all()
        
        if not patients:
            return ChatResponse(
                response=f"❌ Couldn't find patient '{patient_name}'. Try 'view patients' to see all patients.",
                suggestions=["View patients", "Search patients", "Cancel"]
            )
        
        if len(patients) > 1:
            # Multiple matches - show list
            patient_list = []
            for i, p in enumerate(patients, 1):
                patient_list.append(f"{i}. {p.first_name} {p.last_name} | Age: {p.age} | Mobile: {p.mobile_number}")
            return ChatResponse(
                response=f"🔍 Found {len(patients)} patients matching '{patient_name}':\n\n" + "\n".join(patient_list) +
                        f"\n\nPlease specify which patient's prescriptions to view (by number or full name).",
                suggestions=[f"{p.first_name} {p.last_name}" for p in patients[:3]] + ["Cancel"]
            )
        
        patient = patients[0]
        prescriptions = db.query(Prescription).filter(
            Prescription.patient_id == patient.id,
            Prescription.is_deleted == False
        ).all()
        
        if prescriptions:
            pres_list = []
            for p in prescriptions:
                pres_list.append(f"• {p.drug_name} | Dosage: {p.dosage or 'N/A'} | Duration: {p.duration or 'N/A'} | Method: {p.method or 'N/A'}")
            return ChatResponse(
                response=f"📋 {patient.first_name} {patient.last_name}'s prescriptions ({len(prescriptions)}):\n" + "\n".join(pres_list),
                suggestions=["Add prescription", "Update prescription", "View patients"]
            )
        return ChatResponse(
            response=f"📋 No prescriptions for {patient.first_name} {patient.last_name}. Say 'Add prescription' to add one.",
            suggestions=["Add prescription", "View patients"]
        )
    
    # Show all prescriptions (when no patient specified)
    prescriptions = db.query(Prescription).filter(Prescription.is_deleted == False).all()
    if prescriptions:
        pres_list = []
        for p in prescriptions[:20]:
            patient = db.query(Patient).filter(Patient.id == p.patient_id).first()
            patient_name_display = f"{patient.first_name} {patient.last_name}" if patient else "Unknown"
            pres_list.append(f"• {patient_name_display}: {p.drug_name} - {p.dosage or 'N/A'} ({p.duration or 'N/A'})")
        
        response_text = f"📋 All prescriptions ({len(prescriptions)}):\n" + "\n".join(pres_list)
        if len(prescriptions) > 20:
            response_text += f"\n\nShowing first 20 of {len(prescriptions)} prescriptions."
        
        return ChatResponse(
            response=response_text,
            suggestions=["Add prescription", "View patients", "View by patient"]
        )
    
    return ChatResponse(
        response="📋 No prescriptions found. Say 'Add prescription' to add one.",
        suggestions=["Add prescription", "View patients"]
    )


def handle_search_patient(
    search_term: str,
    db: Session,
    memory: Dict[str, Any],
    user_id: str
) -> ChatResponse:
    """Handle patient search with disambiguation and interruption support"""
    
    interruption = detect_interruption(search_term, memory.get('mode'))
    if interruption['action'] == 'cancel':
        reset_memory(user_id)
        return ChatResponse(response=interruption['message'], suggestions=["Add patient", "View patients"])
    
    elif interruption['action'] == 'back':
        reset_memory(user_id)
        return ChatResponse(response=interruption['message'], suggestions=["Add patient", "View patients"])
    
    if memory.get('pending_action') == 'disambiguate_search':
        return process_search_disambiguation(search_term, memory, db, user_id)
    
    patients = find_patients_by_name_partial(db, search_term)
    
    if not patients:
        return ChatResponse(
            response=f"🔍 No patients found matching '{search_term}'.",
            suggestions=["Search again", "View patients", "Add patient"]
        )
    
    if len(patients) == 1:
        patient = patients[0]
        return ChatResponse(
            response=f"🔍 Found patient:\n{format_patient_display(patient)}",
            suggestions=["View patients", "Add prescription", "Update patient", "Delete patient"]
        )
    
    # Multiple patients found
    update_memory(user_id, {
        'pending_action': 'disambiguate_search',
        'pending_search_term': search_term,
        'pending_search_patients': [{'id': str(p.id), 'name': f"{p.first_name} {p.last_name}", 'age': p.age, 'mobile': p.mobile_number} for p in patients]
    })
    
    return ChatResponse(
        response=f"🔍 Found {len(patients)} patients matching '{search_term}':\n\n{format_patient_list_for_selection(patients)}\n\nPlease provide more details (by number, name, age, or mobile number) to identify the correct patient.",
        suggestions=[f"{p.first_name} {p.last_name}" for p in patients[:3]] + ["Cancel"]
    )


def process_search_disambiguation(
    message: str,
    memory: Dict[str, Any],
    db: Session,
    user_id: str
) -> ChatResponse:
    """Process patient selection when multiple patients found during search"""
    patients = memory.get('pending_search_patients', [])
    
    selected_patient = None
    
    if message.isdigit():
        idx = int(message) - 1
        if 0 <= idx < len(patients):
            selected_patient = db.query(Patient).filter(Patient.id == patients[idx]['id']).first()
    
    if not selected_patient:
        for p in patients:
            if p['name'].lower() == message.lower():
                selected_patient = db.query(Patient).filter(Patient.id == p['id']).first()
                break
    
    if not selected_patient and message.isdigit():
        for p in patients:
            if p.get('age') == int(message):
                selected_patient = db.query(Patient).filter(Patient.id == p['id']).first()
                break
    
    if not selected_patient and message.isdigit() and len(message) == 10:
        for p in patients:
            if p.get('mobile') == message:
                selected_patient = db.query(Patient).filter(Patient.id == p['id']).first()
                break
    
    if not selected_patient:
        if message.lower() in ['cancel', 'stop', 'nevermind']:
            reset_memory(user_id)
            return ChatResponse(
                response="✅ Search cancelled. How can I help you?",
                suggestions=["Add patient", "View patients", "Search again"]
            )
        
        return ChatResponse(
            response=f"❌ Could not identify patient. Please specify by number (1-{len(patients)}), name, age, or mobile number.",
            suggestions=[p['name'] for p in patients[:3]] + ["Cancel"]
        )
    
    reset_memory(user_id)
    
    return ChatResponse(
        response=f"🔍 Found patient:\n{format_patient_display(selected_patient)}",
        suggestions=["View patients", "Add prescription", "Update patient", "Delete patient", "Search again"]
    )


def handle_statistics(
    db: Session,
    memory: Dict[str, Any] = None,
    user_id: str = None
) -> ChatResponse:
    """Handle statistics with interruption support"""
    
    if memory and user_id:
        interruption = detect_interruption("statistics", memory.get('mode'))
        if interruption['action'] == 'cancel':
            reset_memory(user_id)
            return ChatResponse(response=interruption['message'], suggestions=["Add patient", "View patients"])
    
    patient_count = db.query(Patient).filter(Patient.is_deleted == False).count()
    prescription_count = db.query(Prescription).filter(Prescription.is_deleted == False).count()
    
    male_count = db.query(Patient).filter(Patient.is_deleted == False, Patient.gender == 'Male').count()
    female_count = db.query(Patient).filter(Patient.is_deleted == False, Patient.gender == 'Female').count()
    
    recent_patients = db.query(Patient).filter(Patient.is_deleted == False).order_by(Patient.created_at.desc()).limit(5).all()
    recent_list = "\n".join([f"  • {p.first_name} {p.last_name} (Age: {p.age})" for p in recent_patients]) if recent_patients else "  • None"
    
    return ChatResponse(
        response=f"📊 **STATISTICS**\n\n"
                f"👥 **Patients:** {patient_count}\n"
                f"   ├─ Male: {male_count}\n"
                f"   └─ Female: {female_count}\n\n"
                f"💊 **Prescriptions:** {prescription_count}\n\n"
                f"🆕 **Recent Patients:**\n{recent_list}\n",
        suggestions=["View patients", "View prescriptions", "Add patient", "Add prescription"]
    )