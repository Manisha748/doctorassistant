"""
Dynamic update handler with LLM-powered decision making and interruption support
"""

import re
from sqlalchemy.orm import Session
from typing import Dict, Any, Tuple

from app.models.patient import Patient
from app.models.prescription import Prescription
from app.schemas.chat_schema import ChatResponse
from app.utils.extraction_helper import (
    extract_dob_from_text, calculate_age, get_field_suggestions,
    find_patient_by_name, find_patients_by_name_partial,
    format_patient_list_for_selection
)
from app.core.memory_manager import update_memory, reset_memory
from app.core.intent_resolver import detect_interruption


def extract_update_prescription_from_text(message: str) -> Dict[str, Any]:
    """Extract prescription update details using pattern matching (fallback when LLM fails)"""
    message_lower = message.lower()
    result = {
        'patient_name': None,
        'drug_name': None,
        'update_field': None,
        'new_value': None
    }
    
    # Pattern 1: "update [Patient Name]'s prescription [field] to [value]"
    pattern1 = re.search(r'update\s+([A-Za-z]+(?:\s+[A-Za-z]+)?)\'s\s+prescription\s+(\w+)\s+to\s+(.+)', message, re.IGNORECASE)
    if pattern1:
        result['patient_name'] = pattern1.group(1).strip()
        result['update_field'] = pattern1.group(2).strip()
        result['new_value'] = pattern1.group(3).strip()
        return result
    
    # Pattern 2: "update prescription for [Patient Name] [field] to [value]"
    pattern2 = re.search(r'update\s+prescription\s+for\s+([A-Za-z]+(?:\s+[A-Za-z]+)?)\s+(\w+)\s+to\s+(.+)', message, re.IGNORECASE)
    if pattern2:
        result['patient_name'] = pattern2.group(1).strip()
        result['update_field'] = pattern2.group(2).strip()
        result['new_value'] = pattern2.group(3).strip()
        return result
    
    # Pattern 3: "update [Patient Name] prescription [field] to [value]"
    pattern3 = re.search(r'update\s+([A-Za-z]+(?:\s+[A-Za-z]+)?)\s+prescription\s+(\w+)\s+to\s+(.+)', message, re.IGNORECASE)
    if pattern3:
        result['patient_name'] = pattern3.group(1).strip()
        result['update_field'] = pattern3.group(2).strip()
        result['new_value'] = pattern3.group(3).strip()
        return result
    
    return result

def process_patient_selection_for_prescription_update(
    message: str,
    memory: Dict[str, Any],
    db: Session,
    user_id: str
) -> Tuple[ChatResponse, bool]:
    """Process patient selection when multiple patients found for prescription update"""
    patients = memory.get('pending_patients', [])
    drug_name = memory.get('pending_drug_name')
    update_field = memory.get('pending_update_field')
    update_value = memory.get('pending_update_value')
    
    selected_patient = None
    
    # Try to match by number (1, 2, 3)
    if message.isdigit():
        idx = int(message) - 1
        if 0 <= idx < len(patients):
            selected_patient = db.query(Patient).filter(Patient.id == patients[idx]['id']).first()
    
    # Try to match by name
    if not selected_patient:
        for p in patients:
            if p['name'].lower() == message.lower():
                selected_patient = db.query(Patient).filter(Patient.id == p['id']).first()
                break
    
    if not selected_patient:
        # Show options again
        patient_list = "\n".join([f"{i+1}. {p['name']}" for i, p in enumerate(patients)])
        return ChatResponse(
            response=f"❌ Could not identify patient.\n\nPlease select by number (1-{len(patients)}) or full name:\n\n{patient_list}",
            suggestions=[str(i+1) for i in range(min(3, len(patients)))] + [p['name'] for p in patients[:2]]
        ), True
    
    # Clear the pending action
    update_memory(user_id, {'pending_action': None, 'pending_patients': None})
    
    # Now get the prescriptions for this patient
    prescriptions = db.query(Prescription).filter(
        Prescription.patient_id == selected_patient.id,
        Prescription.is_deleted == False
    ).all()
    
    if not prescriptions:
        return ChatResponse(
            response=f"No prescriptions found for {selected_patient.first_name} {selected_patient.last_name}.",
            suggestions=["Add prescription", "Cancel"]
        ), True
    
    # If we have the update field and value, apply directly to the first prescription
    if update_field and update_value is not None:
        field_mapping = {
            'dosage': 'dosage', 'dose': 'dosage',
            'duration': 'duration', 'days': 'duration',
            'method': 'method', 'route': 'method',
            'quantity': 'quantity', 'qty': 'quantity'
        }
        mapped_field = field_mapping.get(update_field.lower(), update_field.lower())
        
        if mapped_field in ['dosage', 'duration', 'method', 'quantity']:
            # Apply to the first prescription
            return execute_prescription_update(prescriptions[0], mapped_field, update_value, db, user_id), True
    
    # If single prescription, ask what to update
    if len(prescriptions) == 1:
        prescription = prescriptions[0]
        update_memory(user_id, {
            'pending_action': 'ask_update_prescription_field',
            'pending_update_prescription': {'id': str(prescription.id), 'drug_name': prescription.drug_name}
        })
        return ChatResponse(
            response=f"✏️ What would you like to update for {prescription.drug_name}?",
            suggestions=["Dosage", "Duration", "Method", "Quantity", "Cancel"]
        ), True
    
    # Multiple prescriptions - ask which one
    pres_list = [f"{i+1}. {p.drug_name} | Dosage: {p.dosage or 'N/A'} | Duration: {p.duration or 'N/A'}" for i, p in enumerate(prescriptions)]
    update_memory(user_id, {
        'pending_action': 'select_prescription_to_update',
        'pending_prescriptions': [{'id': str(p.id), 'name': p.drug_name} for p in prescriptions],
        'pending_update_field': update_field,
        'pending_update_value': update_value
    })
    return ChatResponse(
        response=f"🔍 Found {len(prescriptions)} prescriptions for {selected_patient.first_name} {selected_patient.last_name}:\n\n" + "\n".join(pres_list) + "\n\nWhich prescription would you like to update?",
        suggestions=[p.drug_name for p in prescriptions[:3]]
    ), True

def process_prescription_selection_for_update(
    message: str,
    memory: Dict[str, Any],
    db: Session,
    user_id: str
) -> Tuple[ChatResponse, bool]:
    """Process prescription selection when multiple prescriptions found"""
    prescriptions = memory.get('pending_prescriptions', [])
    update_field = memory.get('pending_update_field')
    update_value = memory.get('pending_update_value')
    
    selected_prescription = None
    
    # Try to match by number
    if message.isdigit():
        idx = int(message) - 1
        if 0 <= idx < len(prescriptions):
            selected_prescription = db.query(Prescription).filter(Prescription.id == prescriptions[idx]['id']).first()
    
    # Try to match by name
    if not selected_prescription:
        for p in prescriptions:
            if p['name'].lower() == message.lower():
                selected_prescription = db.query(Prescription).filter(Prescription.id == p['id']).first()
                break
    
    if not selected_prescription:
        pres_list = "\n".join([f"{i+1}. {p['name']}" for i, p in enumerate(prescriptions)])
        return ChatResponse(
            response=f"❌ Could not identify prescription.\n\nPlease select by number (1-{len(prescriptions)}) or name:\n\n{pres_list}",
            suggestions=[str(i+1) for i in range(min(3, len(prescriptions)))]
        ), True
    
    reset_memory(user_id)
    
    if update_field and update_value is not None:
        field_mapping = {
            'dosage': 'dosage', 'dose': 'dosage',
            'duration': 'duration', 'days': 'duration',
            'method': 'method', 'route': 'method',
            'quantity': 'quantity', 'qty': 'quantity'
        }
        mapped_field = field_mapping.get(update_field.lower(), update_field.lower())
        
        if mapped_field in ['dosage', 'duration', 'method', 'quantity']:
            return execute_prescription_update(selected_prescription, mapped_field, update_value, db, user_id), True
    
    # Ask what to update
    update_memory(user_id, {
        'pending_action': 'ask_update_prescription_field',
        'pending_update_prescription': {'id': str(selected_prescription.id), 'drug_name': selected_prescription.drug_name}
    })
    return ChatResponse(
        response=f"✏️ What would you like to update for {selected_prescription.drug_name}?",
        suggestions=["Dosage", "Duration", "Method", "Quantity", "Cancel"]
    ), True

def handle_update_patient_dynamic(
    message: str,
    db: Session,
    memory: Dict[str, Any],
    user_id: str
) -> Tuple[ChatResponse, bool]:
    """
    Dynamically handle patient update using LLM - AGE UPDATES BLOCKED
    """
    interruption = detect_interruption(message, memory.get('mode'))
    
    if interruption['action'] == 'cancel':
        reset_memory(user_id)
        return ChatResponse(response=interruption['message'], suggestions=["Add patient", "View patients", "Add prescription"]), True
    
    elif interruption['action'] == 'pause':
        update_memory(user_id, {'paused': True, 'saved_mode': memory.get('mode'), 'saved_state': memory})
        return ChatResponse(response=interruption['message'], suggestions=["Resume", "Cancel"]), True
    
    elif interruption['action'] == 'resume':
        update_memory(user_id, {'paused': False})
        saved_state = memory.get('saved_state', {})
        if saved_state.get('pending_action'):
            for key, value in saved_state.items():
                if key != 'paused':
                    update_memory(user_id, {key: value})
            return ChatResponse(response=interruption['message'] + " What would you like to update?", suggestions=["First name", "Last name", "DOB", "Mobile"]), True
        return None, False
    
    elif interruption['action'] == 'back':
        reset_memory(user_id)
        return ChatResponse(response=interruption['message'], suggestions=["Add patient", "View patients", "Add prescription"]), True
    
    if memory.get('pending_action') == 'disambiguate_update_patient':
        return process_patient_disambiguation(message, memory, db, user_id)
    
    if memory.get('pending_action') == 'ask_update_field':
        return process_patient_field_selection(message, memory, db, user_id)
    
    from app.core.intent_resolver import resolve_intent
    intent_result = resolve_intent(message, memory)
    
    patient_name = intent_result.get('patient_name') or intent_result.get('patient_first_name')
    update_field = intent_result.get('update_field')
    new_value = intent_result.get('new_value')
    
    # FIX: Try to extract patient name from message directly if not found
    if not patient_name and ('update' in message.lower()):
        # Pattern: "update Dikshitha Patel mobile to 9876543333"
        direct_match = re.search(r'update\s+([A-Za-z]+\s+[A-Za-z]+)\s+(\w+)\s+to\s+(.+)', message, re.IGNORECASE)
        if direct_match:
            patient_name = direct_match.group(1).strip()
            update_field = direct_match.group(2).strip()
            new_value = direct_match.group(3).strip()
            print(f"✅ Direct extraction - Patient: {patient_name}, Field: {update_field}, Value: {new_value}")
        else:
            # Try single name pattern
            single_match = re.search(r'update\s+([A-Za-z]+)\s+(\w+)\s+to\s+(.+)', message, re.IGNORECASE)
            if single_match:
                patient_name = single_match.group(1).strip()
                update_field = single_match.group(2).strip()
                new_value = single_match.group(3).strip()
                print(f"✅ Direct extraction (single name) - Patient: {patient_name}, Field: {update_field}, Value: {new_value}")
    
    if update_field == 'age':
        return ChatResponse(
            response="❌ Age cannot be updated directly. Please update Date of Birth (DOB) instead. Age will be auto-calculated.",
            suggestions=["Update dob", "Cancel"]
        ), True
    
    if not patient_name:
        if update_field:
            return ChatResponse(
                response=f"Which patient would you like to update the {update_field} for?",
                suggestions=["View patients", "Cancel"]
            ), True
        return ChatResponse(response="Which patient would you like to update?", suggestions=["View patients", "Cancel"]), True
    
    # Better patient lookup
    patients = find_patients_by_name_partial(db, patient_name)
    
    if len(patients) > 1:
        update_memory(user_id, {
            'pending_action': 'disambiguate_update_patient',
            'pending_update_patients': [{'id': str(p.id), 'name': f"{p.first_name} {p.last_name}", 'age': p.age, 'mobile': p.mobile_number} for p in patients],
            'pending_update_field': update_field,
            'pending_update_value': new_value
        })
        return ChatResponse(
            response=f"🔍 Found {len(patients)} patients matching '{patient_name}':\n\n{format_patient_list_for_selection(patients)}\n\nWhich patient would you like to update?",
            suggestions=[f"{p.first_name} {p.last_name}" for p in patients[:3]]
        ), True
    
    patient = patients[0] if patients else None
    
    if not patient:
        return ChatResponse(response=f"❌ Couldn't find patient '{patient_name}'.", suggestions=["View patients", "Search", "Add patient"]), True
    
    if update_field and new_value is not None:
        return execute_patient_update(patient, update_field, new_value, db, user_id), True
    
    update_memory(user_id, {
        'pending_action': 'ask_update_field',
        'pending_update_patient': {'id': str(patient.id), 'name': f"{patient.first_name} {patient.last_name}"}
    })
    
    suggestions = ["First name", "Last name", "DOB", "Gender", "Mobile", "Address", "Emergency contact", "Cancel"]
    
    return ChatResponse(
        response=f"✏️ What would you like to update for {patient.first_name} {patient.last_name}?",
        suggestions=suggestions
    ), True


def process_patient_disambiguation(
    message: str,
    memory: Dict[str, Any],
    db: Session,
    user_id: str
) -> Tuple[ChatResponse, bool]:
    """Process patient selection when multiple patients found"""
    patients = memory.get('pending_update_patients', [])
    update_field = memory.get('pending_update_field')
    update_value = memory.get('pending_update_value')
    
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
    
    if not selected_patient:
        for p in patients:
            if p.get('mobile') == message:
                selected_patient = db.query(Patient).filter(Patient.id == p['id']).first()
                break
    
    if not selected_patient:
        return ChatResponse(
            response=f"❌ Could not identify patient. Please specify by number (1-{len(patients)}), name, age, or mobile number.",
            suggestions=[p['name'] for p in patients[:3]]
        ), True
    
    reset_memory(user_id)
    
    if update_field and update_value is not None:
        return execute_patient_update(selected_patient, update_field, update_value, db, user_id), True
    
    update_memory(user_id, {
        'pending_action': 'ask_update_field',
        'pending_update_patient': {'id': str(selected_patient.id), 'name': f"{selected_patient.first_name} {selected_patient.last_name}"}
    })
    
    return ChatResponse(
        response=f"✏️ What would you like to update for {selected_patient.first_name} {selected_patient.last_name}?",
        suggestions=["First name", "Last name", "DOB", "Gender", "Mobile", "Address", "Emergency contact", "Cancel"]
    ), True


def process_patient_field_selection(
    message: str,
    memory: Dict[str, Any],
    db: Session,
    user_id: str
) -> Tuple[ChatResponse, bool]:
    """Process which field the user wants to update"""
    patient_info = memory.get('pending_update_patient', {})
    patient = db.query(Patient).filter(Patient.id == patient_info.get('id')).first()
    
    if not patient:
        reset_memory(user_id)
        return ChatResponse(response="❌ Patient not found. Please try again.", suggestions=["View patients"]), True
    
    field_mapping = {
        'first name': 'first_name', 'first': 'first_name', 'name first': 'first_name',
        'last name': 'last_name', 'last': 'last_name', 'surname': 'last_name',
        'dob': 'dob', 'date of birth': 'dob', 'birthday': 'dob', 'birth': 'dob',
        'gender': 'gender', 'sex': 'gender',
        'mobile': 'mobile', 'phone': 'mobile', 'cell': 'mobile',
        'address': 'address', 'location': 'address',
        'emergency': 'emergency_contact', 'emergency contact': 'emergency_contact'
    }
    
    message_lower = message.lower().strip()
    field = None
    
    for key, mapped_field in field_mapping.items():
        if key in message_lower:
            field = mapped_field
            break
    
    if not field:
        return ChatResponse(
            response="❌ I couldn't understand which field to update. Please specify one of: first name, last name, DOB, gender, mobile, address, or emergency contact.",
            suggestions=["First name", "Last name", "DOB", "Gender", "Mobile", "Address", "Emergency contact", "Cancel"]
        ), True
    
    if field == 'age':
        return ChatResponse(
            response="❌ Age cannot be updated directly. Please update Date of Birth (DOB) instead.",
            suggestions=["Update dob", "Cancel"]
        ), True
    
    update_memory(user_id, {
        'pending_action': 'ask_update_value',
        'pending_update_patient': patient_info,
        'pending_update_field': field
    })
    
    examples = {
        'first_name': "e.g., John",
        'last_name': "e.g., Smith",
        'dob': "e.g., 15 May 1990",
        'gender': "e.g., Male/Female/Other",
        'mobile': "10 digits e.g., 9876543210",
        'address': "e.g., 123 Main St",
        'emergency_contact': "10 digits e.g., 9988776655"
    }
    
    return ChatResponse(
        response=f"✏️ What is the new {field.replace('_', ' ')}? {examples.get(field, '')}",
        suggestions=["Cancel"]
    ), True

def execute_patient_update(patient: Patient, field: str, value, db: Session, user_id: str) -> ChatResponse:
    """Execute the actual patient update - FULLY DYNAMIC"""
    
    # Dynamic field mapping for common aliases
    alias_mapping = {
        'mobile': 'mobile_number',
        'phone': 'mobile_number',
        'cell': 'mobile_number',
        'emergency': 'emergency_contact',
        'emergency_contact': 'emergency_contact',
        'first': 'first_name',
        'firstname': 'first_name',
        'last': 'last_name',
        'lastname': 'last_name',
        'surname': 'last_name',
        'dob': 'dob',
        'birthdate': 'dob',
        'birthday': 'dob',
        'dateofbirth': 'dob',
        'gender': 'gender',
        'sex': 'gender',
        'address': 'address',
        'location': 'address'
    }
    
    # Get the actual model field name
    actual_field = alias_mapping.get(field.lower(), field.lower())
    
    # Check if the field exists in the Patient model
    if not hasattr(patient, actual_field):
        available_fields = ['first_name', 'last_name', 'dob', 'mobile_number', 'gender', 'address', 'emergency_contact']
        return ChatResponse(
            response=f"❌ Cannot update '{field}'. Available fields: {', '.join(available_fields)}",
            suggestions=["Update dob", "Update mobile", "Update gender", "Update address", "Cancel"]
        )
    
    # Prevent direct age update
    if actual_field == 'age':
        return ChatResponse(
            response="❌ Age is auto-calculated from DOB. Please update Date of Birth instead.",
            suggestions=["Update dob", "Cancel"]
        )
    
    # Get original value
    original_value = getattr(patient, actual_field, None)
    value_str = str(value)
    
    # Special handling for different field types
    if actual_field == 'dob':
        dob = extract_dob_from_text(value_str)
        if dob:
            patient.dob = dob
            patient.age = calculate_age(dob)
            db.commit()
            return ChatResponse(
                response=f"✅ Updated {patient.first_name} {patient.last_name}'s DOB from {original_value} to {value_str} (Age: {patient.age})",
                suggestions=["Update another field", "Update another patient", "No thanks", "View patients"]
            )
        else:
            return ChatResponse(
                response="❌ Invalid date format. Use: 15 May 1990 or 15/05/1990",
                suggestions=["15 May 1990", "15/05/1990", "Cancel"]
            )
    
    elif actual_field == 'mobile_number':
        import re
        if re.match(r'^\d{10}$', value_str):
            setattr(patient, actual_field, value_str)
            db.commit()
            return ChatResponse(
                response=f"✅ Updated {patient.first_name} {patient.last_name}'s mobile from {original_value} to {value_str}",
                suggestions=["Update another field", "Update another patient", "No thanks", "View patients"]
            )
        else:
            return ChatResponse(response="❌ Mobile number must be 10 digits.", suggestions=["9876543210", "Cancel"])
    
    elif actual_field == 'emergency_contact':
        import re
        if re.match(r'^\d{10}$', value_str):
            setattr(patient, actual_field, value_str)
            db.commit()
            return ChatResponse(
                response=f"✅ Updated {patient.first_name} {patient.last_name}'s emergency contact from {original_value} to {value_str}",
                suggestions=["Update another field", "Update another patient", "No thanks", "View patients"]
            )
        else:
            return ChatResponse(response="❌ Emergency contact must be 10 digits.", suggestions=["9988776655", "Cancel"])
    
    elif actual_field in ['gender', 'first_name', 'last_name', 'address']:
        # Dynamic update for string fields
        if value_str:
            if actual_field == 'gender':
                if value_str.lower() not in ['male', 'female', 'other']:
                    return ChatResponse(response="❌ Gender must be Male, Female, or Other", suggestions=["Male", "Female", "Other", "Cancel"])
                value_str = value_str.capitalize()
            elif actual_field in ['first_name', 'last_name']:
                value_str = value_str.capitalize()
            elif actual_field == 'address':
                value_str = value_str.strip().title()
            
            setattr(patient, actual_field, value_str)
            db.commit()
            return ChatResponse(
                response=f"✅ Updated {patient.first_name} {patient.last_name}'s {actual_field.replace('_', ' ')} from {original_value} to {value_str}",
                suggestions=["Update another field", "Update another patient", "No thanks", "View patients"]
            )
        else:
            return ChatResponse(response=f"❌ {actual_field.replace('_', ' ')} cannot be empty.", suggestions=["Cancel"])
    
    else:
        # Generic update for any other valid field
        try:
            setattr(patient, actual_field, value_str)
            db.commit()
            return ChatResponse(
                response=f"✅ Updated {patient.first_name} {patient.last_name}'s {actual_field.replace('_', ' ')} from {original_value} to {value_str}",
                suggestions=["Update another field", "Update another patient", "No thanks", "View patients"]
            )
        except Exception as e:
            return ChatResponse(
                response=f"❌ Could not update {field}: {str(e)}",
                suggestions=["Cancel"]
            )

def handle_update_prescription_dynamic(
    message: str,
    db: Session,
    memory: Dict[str, Any],
    user_id: str
) -> Tuple[ChatResponse, bool]:
    """
    Dynamically handle prescription update using LLM - FIXED with pattern matching fallback
    """
    interruption = detect_interruption(message, memory.get('mode'))
    
    if interruption['action'] == 'cancel':
        reset_memory(user_id)
        return ChatResponse(response=interruption['message'], suggestions=["Add patient", "View patients", "Add prescription"]), True
    
    elif interruption['action'] == 'pause':
        update_memory(user_id, {'paused': True, 'saved_mode': memory.get('mode'), 'saved_state': memory})
        return ChatResponse(response=interruption['message'], suggestions=["Resume", "Cancel"]), True
    
    elif interruption['action'] == 'resume':
        update_memory(user_id, {'paused': False})
        saved_state = memory.get('saved_state', {})
        if saved_state.get('pending_action'):
            for key, value in saved_state.items():
                if key != 'paused':
                    update_memory(user_id, {key: value})
            return ChatResponse(response=interruption['message'] + " What would you like to update?", suggestions=["Dosage", "Duration", "Method", "Quantity"]), True
        return None, False
    
    elif interruption['action'] == 'back':
        reset_memory(user_id)
        return ChatResponse(response=interruption['message'], suggestions=["Add patient", "View patients", "Add prescription"]), True
    
    # Handle patient selection for prescription update
    if memory.get('pending_action') == 'select_patient_for_prescription_update':
        return process_patient_selection_for_prescription_update(message, memory, db, user_id)
    
    # Handle prescription selection for update
    if memory.get('pending_action') == 'select_prescription_to_update':
        return process_prescription_selection_for_update(message, memory, db, user_id)
    
    from app.core.intent_resolver import resolve_intent
    intent_result = resolve_intent(message, memory)
    
    patient_name = intent_result.get('patient_name') or intent_result.get('patient_first_name')
    drug_name = intent_result.get('drug_name') or intent_result.get('medicine_name')
    update_field = intent_result.get('update_field')
    new_value = intent_result.get('new_value')

    # DEBUG: Print what we received
    print(f"🔍 UPDATE DEBUG - Raw patient_name: '{patient_name}'")
    print(f"🔍 UPDATE DEBUG - update_field: '{update_field}', new_value: '{new_value}'")
    
    # If LLM failed (empty results), try pattern matching
    if not patient_name and not update_field:
        pattern_result = extract_update_prescription_from_text(message)
        patient_name = pattern_result.get('patient_name') or patient_name
        drug_name = pattern_result.get('drug_name') or drug_name
        update_field = pattern_result.get('update_field') or update_field
        new_value = pattern_result.get('new_value') or new_value
        print(f"Using pattern matching - Patient: {patient_name}, Field: {update_field}, Value: {new_value}")
    
    # Try to extract patient name from message if not found
    if not patient_name:
        # Pattern: "update [Patient Name]'s prescription"
        possessive_match = re.search(r'update\s+([A-Za-z]+(?:\s+[A-Za-z]+)?)\'s\s+prescription', message, re.IGNORECASE)
        if possessive_match:
            patient_name = possessive_match.group(1).strip()
        
        # Pattern: "update prescription for [Patient Name]"
        for_match = re.search(r'update\s+prescription\s+for\s+([A-Za-z]+(?:\s+[A-Za-z]+)?)', message, re.IGNORECASE)
        if for_match and not patient_name:
            patient_name = for_match.group(1).strip()
    
    # Try to extract update field and value from message
    if not update_field or not new_value:
        # Pattern: "dosage to 1000mg"
        field_value_match = re.search(r'(dosage|duration|method|quantity)\s+to\s+(\S+)', message, re.IGNORECASE)
        if field_value_match:
            update_field = field_value_match.group(1)
            new_value = field_value_match.group(2)
            print(f"Extracted field: {update_field}, value: {new_value}")
    
    # If drug_name is 'prescription', ignore it - we don't need drug name to update
    if drug_name and drug_name.lower() == 'prescription':
        drug_name = None
        print("Ignored 'prescription' as drug name")
    
    if not patient_name:
        return ChatResponse(
            response="Which patient's prescription would you like to update?",
            suggestions=["View patients", "View prescriptions", "Cancel"]
        ), True
    
    # Better patient lookup
    patients = []
    if patient_name:
        search_name = patient_name.strip().lower()
        patients = db.query(Patient).filter(
            (Patient.first_name.ilike(f"%{search_name}%")) |
            (Patient.last_name.ilike(f"%{search_name}%")),
            Patient.is_deleted == False
        ).all()
    
    if patients and len(patients) > 1:
        update_memory(user_id, {
            'pending_action': 'select_patient_for_prescription_update',
            'pending_patients': [{'id': str(p.id), 'name': f"{p.first_name} {p.last_name}"} for p in patients],
            'pending_drug_name': drug_name,
            'pending_update_field': update_field,
            'pending_update_value': new_value
        })
        patient_list = "\n".join([f"{i+1}. {p.first_name} {p.last_name}" for i, p in enumerate(patients)])
        return ChatResponse(
            response=f"🔍 Found {len(patients)} patients matching '{patient_name}':\n\n{patient_list}\n\nPlease enter the number (1-{len(patients)}) or full name to select the patient.",
            suggestions=[str(i+1) for i in range(min(3, len(patients)))] + ["Cancel"]
        ), True
    
    patient = patients[0] if patients else None
    
    if not patient:
        return ChatResponse(
            response=f"❌ Could not find patient '{patient_name}'. Please check the name or view patients.\n\nAvailable patients: say 'view patients' to see all.",
            suggestions=["View patients", "Add prescription", "Cancel"]
        ), True
    
    # Get all prescriptions for this patient
    prescriptions = db.query(Prescription).filter(
        Prescription.patient_id == patient.id,
        Prescription.is_deleted == False
    ).all()
    
    if not prescriptions:
        return ChatResponse(
            response=f"No prescriptions found for {patient.first_name} {patient.last_name}.\n\nWould you like to add a prescription?",
            suggestions=["Add prescription", "View patients", "Cancel"]
        ), True
    
    # If we have update field and value, apply directly to the first prescription (since user just wants to update dosage)
    if update_field and new_value is not None:
        field_mapping = {
            'dosage': 'dosage', 'dose': 'dosage',
            'duration': 'duration', 'days': 'duration',
            'method': 'method', 'route': 'method',
            'quantity': 'quantity', 'qty': 'quantity'
        }
        mapped_field = field_mapping.get(update_field.lower(), update_field.lower())
        
        if mapped_field in ['dosage', 'duration', 'method', 'quantity']:
            # Apply to the first prescription (assuming that's the one they want to update)
            return execute_prescription_update(prescriptions[0], mapped_field, new_value, db, user_id), True
    
    # If single prescription, ask what to update
    if len(prescriptions) == 1:
        prescription = prescriptions[0]
        update_memory(user_id, {
            'pending_action': 'ask_update_prescription_field',
            'pending_update_prescription': {'id': str(prescription.id), 'drug_name': prescription.drug_name}
        })
        return ChatResponse(
            response=f"✏️ What would you like to update for {prescription.drug_name}?",
            suggestions=["Dosage", "Duration", "Method", "Quantity", "Cancel"]
        ), True
    
    # Multiple prescriptions - ask which one
    pres_list = [f"{i+1}. {p.drug_name} | Dosage: {p.dosage or 'N/A'} | Duration: {p.duration or 'N/A'}" for i, p in enumerate(prescriptions)]
    update_memory(user_id, {
        'pending_action': 'select_prescription_to_update',
        'pending_prescriptions': [{'id': str(p.id), 'name': p.drug_name} for p in prescriptions],
        'pending_update_field': update_field,
        'pending_update_value': new_value
    })
    return ChatResponse(
        response=f"🔍 Found {len(prescriptions)} prescriptions for {patient.first_name} {patient.last_name}:\n\n" + "\n".join(pres_list) + "\n\nWhich prescription would you like to update?",
        suggestions=[p.drug_name for p in prescriptions[:3]]
    ), True

def execute_prescription_update(prescription: Prescription, field: str, value, db: Session, user_id: str) -> ChatResponse:
    """Execute the actual prescription update"""
    original_value = getattr(prescription, field, None)
    value_str = str(value)
    
    if field == 'dosage':
        prescription.dosage = value_str
    elif field == 'duration':
        prescription.duration = value_str
    elif field == 'method':
        prescription.method = value_str.capitalize()
    elif field == 'quantity':
        prescription.quantity = value_str
    else:
        return ChatResponse(
            response=f"❌ Cannot update '{field}'. Allowed fields: dosage, duration, method, quantity",
            suggestions=["Dosage", "Duration", "Method", "Quantity", "Cancel"]
        )
    
    db.commit()
    reset_memory(user_id)
    
    return ChatResponse(
        response=f"✅ Updated {prescription.drug_name}'s {field} from '{original_value}' to '{value_str}'\n\nWhat else would you like to do?",
        suggestions=["Update another field", "View prescriptions", "Add prescription", "Back to menu"]
    )