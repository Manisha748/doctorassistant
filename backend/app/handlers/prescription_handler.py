"""
Prescription CRUD operations handler with interruption support
"""

from uuid import uuid4
from sqlalchemy.orm import Session
from typing import Dict, Any, Tuple
from datetime import datetime

from app.models.prescription import Prescription
from app.models.patient import Patient
from app.schemas.chat_schema import ChatResponse
from app.core.memory_manager import update_memory, reset_memory
from app.core.intent_resolver import detect_interruption

# Prescription fields - EXACT field names that payload expects
PRESCRIPTION_FIELDS = [
    {'field': 'patient_name', 'question': "Which patient is this prescription for?"},
    {'field': 'drug_name', 'question': "What is the drug name?"},
    {'field': 'dosage', 'question': "What is the dosage? (e.g., 500mg)"},
    {'field': 'duration', 'question': "For how many days?"},
    {'field': 'method', 'question': "Administration method? (Oral/Topical/IV)"},
    {'field': 'quantity', 'question': "What quantity? (e.g., 30 tablets)"}
]


def handle_add_prescription(
    message: str,
    memory: Dict[str, Any],
    db: Session,
    current_user,
    user_id: str
) -> Tuple[ChatResponse, bool]:
    """
    Handle add prescription with interruption support
    """
    # Check for interruption first
    interruption = detect_interruption(message, memory.get('mode'))
    
    if interruption['action'] == 'cancel':
        reset_memory(user_id)
        return ChatResponse(response=interruption['message'], suggestions=["Add patient", "View patients", "Add prescription"]), True
    
    elif interruption['action'] == 'pause':
        update_memory(user_id, {'paused': True, 'saved_mode': memory.get('mode')})
        return ChatResponse(response=interruption['message'], suggestions=["Resume", "Cancel"]), True
    
    elif interruption['action'] == 'resume':
        update_memory(user_id, {'paused': False})
        saved_collected = memory.get('collected_data', {})
        for field in PRESCRIPTION_FIELDS:
            if field['field'] not in saved_collected:
                return ChatResponse(response=f"▶️ {field['question']}", suggestions=["Cancel"]), True
        return None, False
    
    elif interruption['action'] == 'back':
        reset_memory(user_id)
        return ChatResponse(response=interruption['message'], suggestions=["Add patient", "View patients", "Add prescription"]), True
    
    # If already in adding mode, let step-by-step handle it
    if memory.get('mode') == 'adding_prescription' and not memory.get('paused'):
        return None, False
    
    from app.core.intent_resolver import resolve_intent
    extracted = resolve_intent(message, memory)
    
    collected = memory.get('collected_data', {})
    
    # Extract fields using EXACT names
    if extracted.get('patient_name'):
        collected['patient_name'] = extracted['patient_name']
    
    # Map to EXACT field name 'drug_name'
    if extracted.get('drug_name'):
        collected['drug_name'] = extracted['drug_name']
    elif extracted.get('medicine_name'):
        if extracted['medicine_name'].lower() not in ['prescription', 'medicine']:
            collected['drug_name'] = extracted['medicine_name']
    
    if extracted.get('dosage'):
        collected['dosage'] = extracted['dosage']
    
    if extracted.get('duration'):
        collected['duration'] = extracted['duration']
    
    if extracted.get('method'):
        collected['method'] = extracted['method']
    
    if extracted.get('quantity'):
        collected['quantity'] = extracted['quantity']
    
    # Required fields (no instructions)
    required_fields = ['patient_name', 'drug_name', 'dosage', 'duration', 'method', 'quantity']
    missing_fields = [f for f in required_fields if f not in collected]
    
    print(f"Prescription Extracted: {extracted}")
    print(f"Prescription Collected: {collected}")
    print(f"Prescription Missing: {missing_fields}")
    
    # Case 1: All fields provided - create directly
    if not missing_fields:
        return create_prescription_from_collected(collected, db, current_user, user_id)
    
    # Case 2: Some fields provided - start step-by-step
    elif collected:
        update_memory(user_id, {
            'mode': 'adding_prescription',
            'current_step': 0,
            'collected_data': collected
        })
        for i, field_info in enumerate(PRESCRIPTION_FIELDS):
            if field_info['field'] not in collected:
                return ChatResponse(response=field_info['question'], suggestions=["Cancel"]), True
    
    # Case 3: No fields - start fresh
    else:
        update_memory(user_id, {
            'mode': 'adding_prescription',
            'current_step': 0,
            'collected_data': {}
        })
        return ChatResponse(response=PRESCRIPTION_FIELDS[0]['question'], suggestions=["Cancel"]), True
    
    return None, False


def process_prescription_field_step(
    message: str,
    memory: Dict[str, Any],
    db: Session,
    current_user,
    user_id: str
) -> Tuple[ChatResponse, bool]:
    """
    Process prescription field during step-by-step addition
    """
    # Check for interruption
    interruption = detect_interruption(message, memory.get('mode'))
    if interruption['action'] in ['cancel', 'pause', 'resume', 'back']:
        return handle_add_prescription(message, memory, db, current_user, user_id)
    
    step = memory.get('current_step', 0)
    collected = memory.get('collected_data', {})
    
    print(f"=== process_prescription_field_step ===")
    print(f"Step before skip: {step}")
    print(f"Collected data: {collected}")
    
    # Skip fields that are already collected
    while step < len(PRESCRIPTION_FIELDS):
        field_name = PRESCRIPTION_FIELDS[step]['field']
        if field_name in collected and collected[field_name]:
            print(f"  → Skipping {field_name} (already has value: {collected[field_name]})")
            step += 1
        else:
            break
    
    print(f"Step after skip: {step}")
    
    if step != memory.get('current_step', 0):
        update_memory(user_id, {'current_step': step})
        memory['current_step'] = step
    
    if step >= len(PRESCRIPTION_FIELDS):
        return create_prescription_from_collected(collected, db, current_user, user_id)
    
    field = PRESCRIPTION_FIELDS[step]
    value = message.strip()
    
    print(f"Processing field: {field['field']}, value: {value}")
    
    # Process each field
    if field['field'] == 'patient_name':
        if not value:
            return ChatResponse(response="Patient name cannot be empty.", suggestions=["Jenny Derick"]), True
        collected['patient_name'] = value
        
    elif field['field'] == 'drug_name':
        if not value or value.lower() in ['prescription', 'medicine', 'drug']:
            return ChatResponse(response="Please provide a valid drug name.", suggestions=["Amoxicillin", "Paracetamol"]), True
        collected['drug_name'] = value
        
    elif field['field'] == 'dosage':
        if not value:
            return ChatResponse(response="Dosage cannot be empty.", suggestions=["500mg", "10ml"]), True
        collected['dosage'] = value
        
    elif field['field'] == 'duration':
        if not value:
            return ChatResponse(response="Duration cannot be empty.", suggestions=["7 days", "2 weeks"]), True
        collected['duration'] = value
        
    elif field['field'] == 'method':
        if not value:
            return ChatResponse(response="Administration method cannot be empty.", suggestions=["Oral", "Topical", "IV"]), True
        collected['method'] = value.capitalize()
        
    elif field['field'] == 'quantity':
        if not value:
            return ChatResponse(response="Quantity cannot be empty.", suggestions=["30 tablets", "1 bottle"]), True
        collected['quantity'] = value
    
    # Move to next step and skip already collected
    next_step = step + 1
    while next_step < len(PRESCRIPTION_FIELDS):
        next_field_name = PRESCRIPTION_FIELDS[next_step]['field']
        if next_field_name in collected and collected[next_field_name]:
            print(f"  → Skipping {next_field_name} (already has value: {collected[next_field_name]})")
            next_step += 1
        else:
            break
    
    print(f"Moving to next_step: {next_step}")
    
    update_memory(user_id, {
        'collected_data': collected,
        'current_step': next_step
    })
    
    if next_step >= len(PRESCRIPTION_FIELDS):
        return create_prescription_from_collected(collected, db, current_user, user_id)
    
    next_field = PRESCRIPTION_FIELDS[next_step]
    return ChatResponse(response=next_field['question'], suggestions=["Cancel"]), True


def create_prescription_from_collected(
    collected: Dict[str, Any],
    db: Session,
    current_user,
    user_id: str
) -> Tuple[ChatResponse, bool]:
    """
    Create prescription from collected data - NO prescribed_date field
    """
    patient_name = collected.get('patient_name', '')
    name_parts = patient_name.split()
    first_name = name_parts[0] if name_parts else ''
    last_name = ' '.join(name_parts[1:]) if len(name_parts) > 1 else ''
    
    patient = None
    if first_name:
        query = db.query(Patient).filter(Patient.first_name.ilike(f"%{first_name}%"))
        if last_name:
            query = query.filter(Patient.last_name.ilike(f"%{last_name}%"))
        patient = query.first()
    
    if not patient:
        return ChatResponse(
            response=f"❌ Couldn't find patient '{patient_name}'. Please check the name or add patient first.",
            suggestions=["View patients", "Add patient", "Try again"]
        ), True
    
    try:
        # REMOVED: prescribed_date - let the model use default
        new_prescription = Prescription(
            id=uuid4(),
            patient_id=patient.id,
            drug_name=collected.get('drug_name'),
            dosage=collected.get('dosage'),
            duration=collected.get('duration'),
            method=collected.get('method'),
            quantity=collected.get('quantity'),
            prescribed_by=current_user.id
            # created_at and prescribed_date will be set automatically by the model
        )
        
        db.add(new_prescription)
        db.commit()
        
        reset_memory(user_id)
        
        return ChatResponse(
            response=f"✅ Prescription added for {patient.first_name} {patient.last_name}!\n"
                    f"💊 Drug: {collected['drug_name']}\n"
                    f"💊 Dosage: {collected['dosage']}\n"
                    f"📅 Duration: {collected['duration']}\n"
                    f"💉 Method: {collected['method']}\n"
                    f"🔢 Quantity: {collected['quantity']}",
            suggestions=["Add another prescription", "View prescriptions", "Back to menu"]
        ), True
        
    except Exception as e:
        db.rollback()
        return ChatResponse(
            response=f"❌ Error adding prescription: {str(e)}",
            suggestions=["Try again"]
        ), True