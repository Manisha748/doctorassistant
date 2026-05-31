"""
Patient CRUD operations handler with interruption support
"""

from uuid import uuid4
from sqlalchemy.orm import Session
from typing import Dict, Any, Tuple
from datetime import date, datetime

from app.models.patient import Patient
from app.schemas.chat_schema import ChatResponse
from app.utils.extraction_helper import (
    capitalize_name, calculate_age, extract_dob_from_text,
    PATIENT_FIELDS
)
from app.core.memory_manager import update_memory, reset_memory
from app.core.intent_resolver import detect_interruption


def handle_add_patient(
    message: str,
    memory: Dict[str, Any],
    db: Session,
    current_user,
    user_id: str
) -> Tuple[ChatResponse, bool]:
    """
    Handle add patient - DOB is mandatory, age calculated automatically
    With interruption support
    """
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
        for field in PATIENT_FIELDS:
            if field['field'] not in saved_collected:
                return ChatResponse(response=f"▶️ {field['question']}", suggestions=["Cancel"]), True
        return None, False
    
    elif interruption['action'] == 'back':
        reset_memory(user_id)
        return ChatResponse(response=interruption['message'], suggestions=["Add patient", "View patients", "Add prescription"]), True
    
    if memory.get('mode') == 'adding_patient' and not memory.get('paused'):
        return None, False
    
    from app.core.intent_resolver import resolve_intent
    extracted = resolve_intent(message, memory)
    
    collected = memory.get('collected_data', {})
    
    if extracted.get('patient_first_name'):
        collected['first_name'] = capitalize_name(extracted['patient_first_name'])
    if extracted.get('patient_last_name'):
        collected['last_name'] = capitalize_name(extracted['patient_last_name'])
    
    if extracted.get('dob'):
        collected['dob'] = extracted['dob']
        collected['age'] = calculate_age(extracted['dob'])
    
    if extracted.get('gender'):
        collected['gender'] = extracted['gender'].capitalize()
    
    # Mobile validation
    if extracted.get('mobile'):
        import re
        if re.match(r'^\d{10}$', extracted['mobile']):
            collected['mobile'] = extracted['mobile']
        else:
            print(f"  → Invalid mobile number: {extracted['mobile']} - skipping")
    
    if extracted.get('address'):
        collected['address'] = extracted['address']
    
    if extracted.get('emergency_contact'):
        import re
        if re.match(r'^\d{10}$', extracted['emergency_contact']):
            collected['emergency_contact'] = extracted['emergency_contact']
    
    required_fields = ['first_name', 'last_name', 'dob', 'gender', 'mobile', 'address', 'emergency_contact']
    missing_fields = [f for f in required_fields if f not in collected]
    
    print(f"Patient Extracted: {extracted}")
    print(f"Patient Collected: {collected}")
    print(f"Patient Missing: {missing_fields}")
    
    if not missing_fields and collected.get('first_name') and collected.get('dob'):
        try:
            new_patient = Patient(
                id=uuid4(),
                first_name=collected.get('first_name'),
                last_name=collected.get('last_name', ''),
                dob=collected.get('dob'),
                age=collected.get('age'),
                gender=collected.get('gender'),
                mobile_number=collected.get('mobile'),
                address=collected.get('address'),
                emergency_contact=collected.get('emergency_contact'),
                created_by=current_user.id
            )
            db.add(new_patient)
            db.commit()
            reset_memory(user_id)
            return ChatResponse(
                response=f"✅ Patient {collected['first_name']} {collected.get('last_name', '')} added successfully! (DOB: {collected['dob']}, Age: {collected['age']} years)",
                suggestions=["Add another patient", "View patients", "Add prescription"]
            ), True
        except Exception as e:
            return ChatResponse(response=f"❌ Error: {str(e)}", suggestions=["Try again"]), True
    
    elif collected:
        update_memory(user_id, {
            'mode': 'adding_patient',
            'current_step': 0,
            'collected_data': collected
        })
        for i, field in enumerate(PATIENT_FIELDS):
            if field['field'] not in collected:
                return ChatResponse(response=PATIENT_FIELDS[i]['question'], suggestions=["Cancel"]), True
    
    else:
        update_memory(user_id, {
            'mode': 'adding_patient',
            'current_step': 0,
            'collected_data': {}
        })
        return ChatResponse(response=PATIENT_FIELDS[0]['question'], suggestions=["Cancel"]), True
    
    return None, False


def process_patient_field_step(
    message: str,
    memory: Dict[str, Any],
    db: Session,
    current_user,
    user_id: str
) -> Tuple[ChatResponse, bool]:
    """
    Process patient field during step-by-step addition
    """
    interruption = detect_interruption(message, memory.get('mode'))
    if interruption['action'] in ['cancel', 'pause', 'resume', 'back']:
        return handle_add_patient(message, memory, db, current_user, user_id)
    
    step = memory.get('current_step', 0)
    collected = memory.get('collected_data', {})
    
    print(f"=== process_patient_field_step ===")
    print(f"Step before skip: {step}")
    print(f"Collected data: {collected}")
    
    while step < len(PATIENT_FIELDS):
        field_name = PATIENT_FIELDS[step]['field']
        if field_name in collected and collected[field_name]:
            print(f"  → Skipping {field_name} (already has value: {collected[field_name]})")
            step += 1
        else:
            break
    
    print(f"Step after skip: {step}")
    
    if step != memory.get('current_step', 0):
        update_memory(user_id, {'current_step': step})
        memory['current_step'] = step
    
    if step >= len(PATIENT_FIELDS):
        print("All fields collected! Creating patient...")
        try:
            if collected.get('dob') and not collected.get('age'):
                collected['age'] = calculate_age(collected['dob'])
            
            new_patient = Patient(
                id=uuid4(),
                first_name=collected.get('first_name'),
                last_name=collected.get('last_name'),
                dob=collected.get('dob'),
                age=collected.get('age'),
                gender=collected.get('gender'),
                mobile_number=collected.get('mobile'),
                address=collected.get('address'),
                emergency_contact=collected.get('emergency_contact'),
                created_by=current_user.id
            )
            db.add(new_patient)
            db.commit()
            reset_memory(user_id)
            return ChatResponse(
                response=f"✅ Patient {collected['first_name']} {collected['last_name']} added successfully! (DOB: {collected['dob']}, Age: {collected['age']} years)",
                suggestions=["Add another patient", "View patients", "Add prescription"]
            ), True
        except Exception as e:
            return ChatResponse(response=f"❌ Error: {str(e)}", suggestions=["Try again"]), True
    
    field = PATIENT_FIELDS[step]
    value = message.strip()
    
    print(f"Processing field: {field['field']}, value: {value}")
    
    if field['field'] == 'first_name':
        if not value:
            return ChatResponse(response="First name cannot be empty.", suggestions=["John", "Jane"]), True
        collected['first_name'] = capitalize_name(value)
        
    elif field['field'] == 'last_name':
        if not value:
            return ChatResponse(response="Last name cannot be empty.", suggestions=["Smith", "Doe"]), True
        collected['last_name'] = capitalize_name(value)
        
    elif field['field'] == 'dob':
        dob = extract_dob_from_text(value)
        if not dob:
            return ChatResponse(response="Invalid date format. Please use: 15 May 1990 or 1994-05-08", suggestions=["15 May 1990", "1994-05-08"]), True
        collected['dob'] = dob
        collected['age'] = calculate_age(dob)
        print(f"  → Calculated age: {collected['age']} from DOB: {dob}")
        
    elif field['field'] == 'gender':
        if value.lower() not in ['male', 'female', 'other']:
            return ChatResponse(response="Gender must be Male, Female, or Other", suggestions=["Male", "Female", "Other"]), True
        collected['gender'] = value.capitalize()
        
    elif field['field'] == 'mobile':
        import re
        if not re.match(r'^\d{10}$', value):
            return ChatResponse(
                response="❌ Mobile number must be exactly 10 digits. Please enter a valid 10-digit mobile number.",
                suggestions=["9876543210", "9988776655", "Cancel"]
            ), True
        collected['mobile'] = value
        
    elif field['field'] == 'address':
        if not value:
            return ChatResponse(response="Address cannot be empty.", suggestions=["123 Main St"]), True
        collected['address'] = value
        
    elif field['field'] == 'emergency_contact':
        import re
        if not re.match(r'^\d{10}$', value):
            return ChatResponse(response="Emergency contact must be 10 digits.", suggestions=["9988776655"]), True
        collected['emergency_contact'] = value
    
    next_step = step + 1
    while next_step < len(PATIENT_FIELDS):
        next_field_name = PATIENT_FIELDS[next_step]['field']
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
    
    if next_step >= len(PATIENT_FIELDS):
        print("All fields collected after processing! Creating patient...")
        try:
            new_patient = Patient(
                id=uuid4(),
                first_name=collected.get('first_name'),
                last_name=collected.get('last_name'),
                dob=collected.get('dob'),
                age=collected.get('age'),
                gender=collected.get('gender'),
                mobile_number=collected.get('mobile'),
                address=collected.get('address'),
                emergency_contact=collected.get('emergency_contact'),
                created_by=current_user.id
            )
            db.add(new_patient)
            db.commit()
            reset_memory(user_id)
            return ChatResponse(
                response=f"✅ Patient {collected['first_name']} {collected['last_name']} added successfully! (DOB: {collected['dob']}, Age: {collected['age']} years)",
                suggestions=["Add another patient", "View patients", "Add prescription"]
            ), True
        except Exception as e:
            return ChatResponse(response=f"❌ Error: {str(e)}", suggestions=["Try again"]), True
    
    next_field = PATIENT_FIELDS[next_step]
    return ChatResponse(response=next_field['question'], suggestions=["Cancel"]), True


def handle_delete_patient(
    patient_name: str,
    db: Session,
    user_id: str,
    memory: Dict[str, Any]
) -> ChatResponse:
    """Handle delete patient with disambiguation and confirmation"""
    from app.utils.extraction_helper import find_patients_by_name_partial
    
    # Check if we're in the middle of delete confirmation
    if memory.get('pending_action') == 'confirm_delete_patient':
        return process_delete_confirmation(patient_name, memory, db, user_id)
    
    # Check for single patient confirmation
    if memory.get('pending_action') == 'confirm_delete_single':
        return process_single_delete_confirmation(patient_name, memory, db, user_id)
    
    # Clean the patient name
    patient_name = patient_name.strip()
    
    # Check if user wants to cancel
    if patient_name.lower() in ['cancel', 'stop', 'nevermind', 'no', 'abort']:
        reset_memory(user_id)
        return ChatResponse(
            response="✅ Delete cancelled. How can I help you?",
            suggestions=["View patients", "Add patient", "Add prescription"]
        )
    print(f"🔍 Searching for patient with name: '{patient_name}'")
    # Try to find patients
    patients = find_patients_by_name_partial(db, patient_name)
    print(f"🔍 Found {len(patients)} patient(s)")
    for p in patients:
        print(f"   - {p.first_name} {p.last_name}")
    # Try to find patients
    
    # If no patients found, try splitting multi-word names
    if not patients and ' ' in patient_name:
        parts = patient_name.split()
        for part in parts:
            patients = find_patients_by_name_partial(db, part)
            if patients:
                break
    
    if not patients:
        return ChatResponse(
            response=f"❌ Couldn't find any patient matching '{patient_name}'. Try 'view patients' to see all patients.",
            suggestions=["View patients", "Search", "Add patient", "Cancel"]
        )
    
    if len(patients) == 1:
        patient = patients[0]
        # Store for confirmation
        update_memory(user_id, {
            'pending_action': 'confirm_delete_single',
            'pending_patient': {
                'id': str(patient.id), 
                'name': f"{patient.first_name} {patient.last_name}",
                'dob': str(patient.dob) if patient.dob else 'Unknown',
                'age': patient.age
            }
        })
        return ChatResponse(
            response=f"⚠️ Are you sure you want to delete {patient.first_name} {patient.last_name}?\n"
                    f"   DOB: {patient.dob}, Age: {patient.age}\n\n"
                    f"This will also delete all their prescriptions.\n\n"
                    f"Type 'yes' to confirm or 'no' to cancel.",
            suggestions=["yes", "no", "Cancel"]
        )
    else:
        # Multiple patients found
        patients_data = []
        for p in patients:
            patients_data.append({
                'id': str(p.id), 
                'name': f"{p.first_name} {p.last_name}", 
                'age': p.age, 
                'mobile': p.mobile_number,
                'dob': str(p.dob) if p.dob else None
            })
        
        update_memory(user_id, {
            'pending_action': 'confirm_delete_patient',
            'pending_delete_patients': patients_data
        })
        
        patient_list = []
        for i, p in enumerate(patients, 1):
            age_dob = f"DOB: {p.dob}" if p.dob else f"Age: {p.age}" if p.age else "DOB: Unknown"
            patient_list.append(f"{i}. {p.first_name} {p.last_name} | {age_dob} | Mobile: {p.mobile_number}")
        
        return ChatResponse(
            response=f"🔍 Found {len(patients)} patients matching '{patient_name}':\n\n" + "\n".join(patient_list) + 
                    f"\n\nPlease specify which one to delete by number (1-{len(patients)}), name, age, or mobile.\n\nType 'cancel' to abort.",
            suggestions=[str(i) for i in range(1, min(4, len(patients))+1)] + ["Cancel"]
        )


def process_single_delete_confirmation(
    message: str,
    memory: Dict[str, Any],
    db: Session,
    user_id: str
) -> ChatResponse:
    """Process single patient delete confirmation"""
    from app.utils.extraction_helper import delete_patient_and_prescriptions
    
    # Check for confirmation
    if message.lower() in ['yes', 'y', 'confirm', 'delete', 'ok', 'okay', 'sure', 'go ahead']:
        patient_info = memory.get('pending_patient', {})
        patient = db.query(Patient).filter(Patient.id == patient_info.get('id')).first()
        
        if patient:
            patient_name = f"{patient.first_name} {patient.last_name}"
            delete_patient_and_prescriptions(db, patient)
            reset_memory(user_id)
            return ChatResponse(
                response=f"🗑️ Deleted {patient_name} (DOB: {patient.dob}, Age: {patient.age}) and their prescriptions.",
                suggestions=["View patients", "Add patient", "Add prescription"]
            )
        else:
            reset_memory(user_id)
            return ChatResponse(
                response="❌ Patient not found. Nothing was deleted.",
                suggestions=["View patients", "Add patient"]
            )
    
    # Check for cancellation
    elif message.lower() in ['no', 'n', 'cancel', 'stop', 'nevermind', 'abort']:
        reset_memory(user_id)
        return ChatResponse(
            response="✅ Delete cancelled. How can I help you?",
            suggestions=["View patients", "Add patient", "Add prescription"]
        )
    
    else:
        # Invalid response
        return ChatResponse(
            response="❌ Please type 'yes' to confirm deletion or 'no' to cancel.",
            suggestions=["yes", "no", "Cancel"]
        )


def process_delete_confirmation(
    message: str,
    memory: Dict[str, Any],
    db: Session,
    user_id: str
) -> ChatResponse:
    """Process delete confirmation after disambiguation"""
    from app.utils.extraction_helper import delete_patient_and_prescriptions
    
    patients = memory.get('pending_delete_patients', [])
    
    # Check if user wants to cancel
    if message.lower() in ['cancel', 'stop', 'nevermind', 'no', 'abort']:
        reset_memory(user_id)
        return ChatResponse(
            response="✅ Delete cancelled. How can I help you?",
            suggestions=["View patients", "Add patient", "Add prescription"]
        )
    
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
    
    # Try to match by age
    if not selected_patient and message.isdigit():
        for p in patients:
            if p.get('age') == int(message):
                selected_patient = db.query(Patient).filter(Patient.id == p['id']).first()
                break
    
    # Try to match by mobile
    if not selected_patient and message.isdigit() and len(message) == 10:
        for p in patients:
            if p.get('mobile') == message:
                selected_patient = db.query(Patient).filter(Patient.id == p['id']).first()
                break
    
    if not selected_patient:
        options = []
        for i, p in enumerate(patients, 1):
            age_dob = f"DOB: {p.get('dob', '?')}" if p.get('dob') else f"Age: {p.get('age', '?')}"
            options.append(f"{i}. {p['name']} | {age_dob} | Mobile: {p.get('mobile', 'N/A')}")
        
        return ChatResponse(
            response=f"❌ Could not identify patient.\n\nAvailable options:\n" + "\n".join(options) + 
                    f"\n\nPlease specify by number (1-{len(patients)}), name, age, or mobile.\nType 'cancel' to abort.",
            suggestions=[str(i) for i in range(1, min(4, len(patients))+1)] + ["Cancel"]
        )
    
    # Store for confirmation
    update_memory(user_id, {
        'pending_action': 'confirm_delete_single',
        'pending_patient': {
            'id': str(selected_patient.id), 
            'name': f"{selected_patient.first_name} {selected_patient.last_name}",
            'dob': str(selected_patient.dob) if selected_patient.dob else 'Unknown',
            'age': selected_patient.age
        }
    })
    
    return ChatResponse(
        response=f"⚠️ Are you sure you want to delete {selected_patient.first_name} {selected_patient.last_name}?\n"
                f"   DOB: {selected_patient.dob}, Age: {selected_patient.age}\n\n"
                f"This will also delete all their prescriptions.\n\n"
                f"Type 'yes' to confirm or 'no' to cancel.",
        suggestions=["yes", "no", "Cancel"]
    )