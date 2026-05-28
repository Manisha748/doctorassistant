from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from typing import Optional, List, Tuple, Union
from sqlalchemy.orm import Session
from sqlalchemy import func
from uuid import uuid4
from datetime import datetime, date
import re
import random

from app.api.dependencies import get_current_user, get_db
from app.models.user import User
from app.models.patient import Patient
from app.models.prescription import Prescription
from app.utils.gemini_helper import extract_intent_and_entities, get_llm_status

router = APIRouter()

class ChatRequest(BaseModel):
    message: str

class ChatResponse(BaseModel):
    response: str
    suggestions: Optional[List[str]] = None

# ============ HELPER FUNCTIONS ============

def calculate_age(born: date) -> int:
    today = date.today()
    return today.year - born.year - ((today.month, today.day) < (born.month, born.day))

def capitalize_name(name: str) -> str:
    if not name:
        return ""
    return " ".join([part.capitalize() for part in name.strip().split()])

def extract_dob_from_text(text: str) -> Optional[date]:
    months_map = {'jan':1,'january':1,'feb':2,'february':2,'mar':3,'march':3,'apr':4,'april':4,'may':5,'jun':6,'june':6,'jul':7,'july':7,'aug':8,'august':8,'sep':9,'september':9,'oct':10,'october':10,'nov':11,'november':11,'dec':12,'december':12}
    
    dob_match = re.search(r'(\d{1,2})(?:st|nd|rd|th)?\s+(january|february|march|april|may|june|july|august|september|october|november|december|jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)\s+(\d{4})', text, re.IGNORECASE)
    if dob_match:
        day, month_str, year = int(dob_match.group(1)), dob_match.group(2).lower(), int(dob_match.group(3))
        try:
            return datetime(year, months_map.get(month_str, 1), day).date()
        except:
            pass
    
    dob_slash_match = re.search(r'(\d{1,2})[/-](\d{1,2})[/-](\d{4})', text)
    if dob_slash_match:
        day, month, year = int(dob_slash_match.group(1)), int(dob_slash_match.group(2)), int(dob_slash_match.group(3))
        if 1 <= month <= 12 and 1 <= day <= 31:
            try:
                return datetime(year, month, day).date()
            except:
                pass
    return None

def find_patient_by_name(db: Session, first_name: str, last_name: str = "") -> Optional[Patient]:
    if last_name:
        return db.query(Patient).filter(Patient.first_name.ilike(first_name), Patient.last_name.ilike(last_name), Patient.is_deleted == False).first()
    return db.query(Patient).filter((Patient.first_name.ilike(f"%{first_name}%")) | (Patient.last_name.ilike(f"%{first_name}%")), Patient.is_deleted == False).first()

def find_patients_by_name_partial(db: Session, name: str) -> List[Patient]:
    return db.query(Patient).filter(
        (Patient.first_name.ilike(f"%{name}%")) | 
        (Patient.last_name.ilike(f"%{name}%")),
        Patient.is_deleted == False
    ).all()

def format_patient_display(p: Patient) -> str:
    emergency = f" | Emergency: {p.emergency_contact}" if p.emergency_contact else ""
    return f"• {p.first_name} {p.last_name} | Age: {p.age or '?'} | Gender: {p.gender or '?'} | Mobile: {p.mobile_number or 'N/A'}{emergency}"

def format_patient_list_for_selection(patients: List[Patient]) -> str:
    lines = []
    for i, p in enumerate(patients, 1):
        lines.append(f"{i}. {p.first_name} {p.last_name} | Age: {p.age or '?'} | Mobile: {p.mobile_number or 'N/A'}")
    return "\n".join(lines)

def format_prescription_display(p) -> str:
    return f"• {p.drug_name} | Dosage: {p.dosage or 'N/A'} | Duration: {p.duration or 'N/A'} | Method: {p.method or 'N/A'}"

def delete_patient_and_prescriptions(db: Session, patient: Patient) -> None:
    db.query(Prescription).filter(Prescription.patient_id == patient.id).update({Prescription.is_deleted: True, Prescription.deleted_at: datetime.utcnow()})
    patient.is_deleted = True
    patient.deleted_at = datetime.utcnow()
    db.commit()

def get_field_suggestions(field_name: str) -> List[str]:
    suggestions_map = {
        'first_name': ["John", "Jane"],
        'last_name': ["Smith", "Doe"],
        'gender': ["Male", "Female", "Other"],
        'dob': ["15 May 1990", "15/05/1990"],
        'mobile': ["9876543210"],
        'emergency_contact': ["9988776655"],
        'address': ["123 Main Street"],
        'method': ["Oral", "Topical", "Intravenous"],
        'unit': ["Tablet", "Capsule", "ml", "mg"],
        'dosage': ["500mg", "10ml"],
        'duration': ["5 days", "7 days"]
    }
    return suggestions_map.get(field_name, ["Enter value"])

def get_empty_memory():
    return {
        'mode': None, 'current_step': 0, 'collected_data': {},
        'pending_action': None, 'update_field': None, 'pending_update_patient': None,
        'pending_update_prescription': None, 'update_prescription_field': None,
        'pending_search_term': None, 'pending_search_patients': None,
        'pending_delete_patients': None, 'pending_patients': None,
        'pending_medicine_name': None, 'pending_dosage': None,
        'pending_duration': None, 'pending_method': None,
        'selected_patient_id': None, 'pending_interrupt_restore': False,
        'interrupted_mode': None, 'interrupted_step': None,
        'interrupted_data': None, 'interrupted_pending_action': None,
        'interrupted_pending_data': None, 'interrupted_update_prescription': None,
        'interrupted_update_prescription_field': None,
        'interrupted_update_patient': None, 'interrupted_update_field': None
    }

def reset_user_memory(user_id):
    conversation_memory[user_id] = get_empty_memory()

def handle_pause_during_addition(message_lower, memory, step, addition_type, db, current_user):
    if any(p in message_lower for p in ['show patients', 'view patients', 'my patients', 'list patients']):
        patients = db.query(Patient).filter(Patient.is_deleted == False).limit(20).all()
        if patients:
            patient_list = "\n".join([format_patient_display(p) for p in patients])
            response = f"📋 Your patients ({len(patients)}):\n{patient_list}"
        else:
            response = "📋 No patients yet. Say 'Add patient' to add one!"
        response += f"\n\n⏸️ {addition_type} addition paused at step {step + 1}/7. Say 'continue' to resume or 'cancel' to abandon."
        return ChatResponse(response=response, suggestions=["Continue", "Cancel", "View patients"])
    
    if any(p in message_lower for p in ['all prescriptions', 'list prescriptions', 'show prescriptions']):
        prescriptions = db.query(Prescription).filter(Prescription.is_deleted == False).all()
        if prescriptions:
            pres_list = []
            for p in prescriptions:
                patient = db.query(Patient).filter(Patient.id == p.patient_id).first()
                patient_name = f"{patient.first_name} {patient.last_name}" if patient else "Unknown"
                pres_list.append(f"• {patient_name}: {p.drug_name}")
            response = f"📋 All prescriptions:\n" + "\n".join(pres_list)
        else:
            response = "📋 No prescriptions found."
        response += f"\n\n⏸️ {addition_type} addition paused at step {step + 1}/7. Say 'continue' to resume or 'cancel' to abandon."
        return ChatResponse(response=response, suggestions=["Continue", "Cancel", "Add prescription"])
    
    if "statistics" in message_lower:
        patient_count = db.query(Patient).filter(Patient.is_deleted == False).count()
        prescription_count = db.query(Prescription).filter(Prescription.is_deleted == False).count()
        response = f"📊 You have {patient_count} patients and {prescription_count} prescriptions."
        response += f"\n\n⏸️ {addition_type} addition paused at step {step + 1}/7. Say 'continue' to resume or 'cancel' to abandon."
        return ChatResponse(response=response, suggestions=["Continue", "Cancel", "Statistics"])
    
    if "help" in message_lower:
        response = f"""🤖 **Doctor AI Assistant - Help**

**{addition_type} addition in progress!** You are on step {step + 1}/7.

**Commands during addition:**
• "continue" - Resume adding {addition_type.lower()}
• "cancel" - Cancel {addition_type.lower()} addition
• "show my patients" - View patients (pauses addition)
• "statistics" - View stats (pauses addition)

**To add a patient later:** "Add patient"
**To add a prescription:** "Add prescription"
**To view prescriptions:** "Show all prescriptions"
"""
        response += f"\n\n⏸️ {addition_type} addition paused at step {step + 1}/7. Say 'continue' to resume or 'cancel' to abandon."
        return ChatResponse(response=response, suggestions=["Continue", "Cancel", "Show patients"])
    
    return None

def process_patient_field(field, value, collected_data):
    if field['field'] == 'first_name':
        if value:
            collected_data['first_name'] = capitalize_name(value)
            return True, None
        return False, "First name cannot be empty."
    elif field['field'] == 'last_name':
        if value:
            collected_data['last_name'] = capitalize_name(value)
            return True, None
        return False, "Last name cannot be empty."
    elif field['field'] == 'dob':
        dob = extract_dob_from_text(value)
        if dob:
            collected_data['dob'] = dob
            collected_data['age'] = calculate_age(dob)
            return True, None
        return False, "Invalid date format. Use: 15 May 1990"
    elif field['field'] == 'gender':
        if value.lower() in ['male', 'female', 'other']:
            collected_data['gender'] = value.capitalize()
            return True, None
        return False, "Gender must be Male, Female, or Other"
    elif field['field'] == 'mobile':
        if re.match(r'^\d{10}$', value):
            collected_data['mobile'] = value
            return True, None
        return False, "Mobile number must be 10 digits."
    elif field['field'] == 'address':
        if value:
            collected_data['address'] = value
            return True, None
        return False, "Address cannot be empty."
    elif field['field'] == 'emergency_contact':
        if re.match(r'^\d{10}$', value):
            collected_data['emergency_contact'] = value
            return True, None
        return False, "Emergency contact must be 10 digits."
    return True, None

def process_prescription_field(field, value, collected_data):
    if field['field'] == 'patient_name':
        if value:
            collected_data['patient_name'] = capitalize_name(value)
            return True, None
        return False, "Patient name cannot be empty."
    elif field['field'] == 'drug_name':
        if value:
            collected_data['drug_name'] = capitalize_name(value)
            return True, None
        return False, "Drug name cannot be empty."
    elif field['field'] == 'dosage':
        if value:
            collected_data['dosage'] = value.lower()
            return True, None
        return False, "Dosage cannot be empty."
    elif field['field'] == 'duration':
        if value:
            collected_data['duration'] = value.lower()
            return True, None
        return False, "Duration cannot be empty."
    elif field['field'] == 'method':
        if value.lower() in ['oral', 'topical', 'intravenous']:
            collected_data['method'] = value.capitalize()
            return True, None
        return False, "Method must be Oral, Topical, or Intravenous"
    elif field['field'] == 'quantity':
        if value.isdigit():
            collected_data['quantity'] = value
            return True, None
        return False, "Quantity must be a number"
    elif field['field'] == 'unit':
        if value.lower() in ['tablet', 'capsule', 'ml', 'mg']:
            collected_data['unit'] = value.capitalize()
            return True, None
        return False, "Unit must be Tablet, Capsule, ml, or mg"
    return True, None

conversation_memory = {}

PATIENT_FIELDS = [
    {'field': 'first_name', 'question': "What is the patient's first name?"},
    {'field': 'last_name', 'question': "What is the patient's last name?"},
    {'field': 'dob', 'question': "What is the patient's date of birth? (e.g., 15 May 1990)"},
    {'field': 'gender', 'question': "What is the patient's gender? (Male/Female/Other)"},
    {'field': 'mobile', 'question': "What is the patient's 10-digit mobile number?"},
    {'field': 'address', 'question': "What is the patient's address?"},
    {'field': 'emergency_contact', 'question': "What is the emergency contact number? (10 digits)"}
]

PRESCRIPTION_FIELDS = [
    {'field': 'patient_name', 'question': "Which patient needs this prescription?"},
    {'field': 'drug_name', 'question': "What is the drug name?"},
    {'field': 'dosage', 'question': "What is the dosage? (e.g., 500mg)"},
    {'field': 'duration', 'question': "What is the duration? (e.g., 5 days)"},
    {'field': 'method', 'question': "What is the method? (Oral/Topical/Intravenous)"},
    {'field': 'quantity', 'question': "What is the quantity?"},
    {'field': 'unit', 'question': "What is the unit? (Tablet/Capsule/ml/mg)"}
]

# ============ MAIN CHAT FUNCTION ============

@router.post("/")
def chat(request: ChatRequest, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    message = request.message
    user_id = str(current_user.id)
    message_lower = message.lower()
    
    if user_id not in conversation_memory:
        conversation_memory[user_id] = get_empty_memory()
    
    memory = conversation_memory[user_id]

    # ============ CRITICAL: Handle pending prescription update FIRST ============
    if memory.get('pending_action') == 'ask_update_prescription_field':
        presc_id = memory.get('pending_update_prescription', {}).get('id')
        if presc_id:
            prescription = db.query(Prescription).filter(Prescription.id == presc_id).first()
            if prescription:
                user_input = message_lower.strip()
                
                if user_input in ['done', 'exit', 'finish', 'stop']:
                    memory['pending_action'] = None
                    memory['pending_update_prescription'] = None
                    memory['update_prescription_field'] = None
                    response = f"✅ Finished updating {prescription.drug_name}. Prescription update complete."
                    return ChatResponse(response=response, suggestions=["View patients", "Add prescription", "Statistics"])
                
                combined_match = re.search(r'(dosage|duration|method|quantity|unit)\s+(.+)', user_input)
                if combined_match:
                    field = combined_match.group(1)
                    new_value = combined_match.group(2).strip()
                    
                    if field == 'dosage':
                        prescription.dosage = new_value
                    elif field == 'duration':
                        prescription.duration = new_value
                    elif field == 'method':
                        if new_value.lower() in ['oral', 'topical', 'intravenous']:
                            prescription.method = new_value.capitalize()
                    elif field == 'quantity':
                        if new_value.isdigit():
                            prescription.quantity = new_value
                    elif field == 'unit':
                        prescription.unit = new_value.capitalize()
                    
                    db.commit()
                    memory['pending_action'] = None
                    memory['pending_update_prescription'] = None
                    response = f"✅ Updated {prescription.drug_name}'s {field} to {new_value}"
                    return ChatResponse(response=response, suggestions=["Update another", "View prescriptions", "Done"])
                
                if user_input.isdigit() or re.match(r'^\d+(?:\.\d+)?$', user_input):
                    prescription.dosage = user_input
                    db.commit()
                    memory['pending_action'] = None
                    memory['pending_update_prescription'] = None
                    response = f"✅ Updated dosage to {user_input} for {prescription.drug_name}"
                    return ChatResponse(response=response, suggestions=["Update another", "View prescriptions", "Done"])
                
                if user_input in ['dosage', 'duration', 'method', 'quantity', 'unit']:
                    memory['update_prescription_field'] = user_input
                    memory['pending_action'] = 'ask_update_prescription_value'
                    return ChatResponse(
                        response=f"What is the new {user_input} for {prescription.drug_name}?",
                        suggestions=get_field_suggestions(user_input)
                    )
                
                return ChatResponse(
                    response="Please specify: dosage, duration, method, quantity, or unit",
                    suggestions=["Dosage", "Duration", "Method", "Quantity", "Unit"]
                )

    # ============ ACTIVE PATIENT ADDITION ============
    if memory.get('mode') == 'adding_patient':
        step = memory.get('current_step', 0)
        
        if "cancel" in message_lower:
            reset_user_memory(user_id)
            return ChatResponse(response="❌ Patient addition cancelled.", suggestions=["Add patient", "View patients", "Help"])
        
        if "continue" in message_lower:
            if step < len(PATIENT_FIELDS):
                next_field = PATIENT_FIELDS[step]
                return ChatResponse(response=next_field['question'], suggestions=get_field_suggestions(next_field['field']))
        
        pause_response = handle_pause_during_addition(message_lower, memory, step, "Patient", db, current_user)
        if pause_response:
            return pause_response
        
        if step < len(PATIENT_FIELDS):
            field = PATIENT_FIELDS[step]
            value = message.strip()
            
            success, error_msg = process_patient_field(field, value, memory['collected_data'])
            
            if not success:
                return ChatResponse(response=error_msg, suggestions=get_field_suggestions(field['field']))
            
            memory['current_step'] = step + 1
            
            if field['field'] == 'last_name':
                if memory['current_step'] >= len(PATIENT_FIELDS):
                    data = memory['collected_data']
                    try:
                        new_patient = Patient(
                            id=uuid4(),
                            first_name=data.get('first_name'),
                            last_name=data.get('last_name'),
                            age=data.get('age'),
                            dob=data.get('dob'),
                            gender=data.get('gender'),
                            mobile_number=data.get('mobile'),
                            address=data.get('address'),
                            emergency_contact=data.get('emergency_contact'),
                            created_by=current_user.id
                        )
                        db.add(new_patient)
                        db.commit()
                        response = f"✅ Patient {data['first_name']} {data['last_name']} added successfully!"
                        reset_user_memory(user_id)
                        return ChatResponse(response=response, suggestions=["Add another patient", "View patients", "Add prescription"])
                    except Exception as e:
                        return ChatResponse(response=f"❌ Error: {str(e)}", suggestions=["Try again"])
                else:
                    next_field = PATIENT_FIELDS[memory['current_step']]
                    return ChatResponse(response=next_field['question'], suggestions=get_field_suggestions(next_field['field']))
            
            if memory['current_step'] >= len(PATIENT_FIELDS):
                try:
                    data = memory['collected_data']
                    new_patient = Patient(
                        id=uuid4(),
                        first_name=data.get('first_name'),
                        last_name=data.get('last_name'),
                        age=data.get('age'),
                        dob=data.get('dob'),
                        gender=data.get('gender'),
                        mobile_number=data.get('mobile'),
                        address=data.get('address'),
                        emergency_contact=data.get('emergency_contact'),
                        created_by=current_user.id
                    )
                    db.add(new_patient)
                    db.commit()
                    response = f"✅ Patient {data['first_name']} {data['last_name']} added successfully!"
                    reset_user_memory(user_id)
                    return ChatResponse(response=response, suggestions=["Add another patient", "View patients", "Add prescription"])
                except Exception as e:
                    return ChatResponse(response=f"❌ Error: {str(e)}", suggestions=["Try again"])
            
            next_field = PATIENT_FIELDS[memory['current_step']]
            return ChatResponse(response=next_field['question'], suggestions=get_field_suggestions(next_field['field']))
        
    # ============ ACTIVE PRESCRIPTION ADDITION ============
    if memory.get('mode') == 'adding_prescription':
        step = memory.get('current_step', 0)
        
        if "cancel" in message_lower:
            reset_user_memory(user_id)
            return ChatResponse(response="❌ Prescription addition cancelled.", suggestions=["Add prescription", "View patients", "Help"])
        
        if "continue" in message_lower:
            if step < len(PRESCRIPTION_FIELDS):
                next_field = PRESCRIPTION_FIELDS[step]
                return ChatResponse(response=next_field['question'], suggestions=get_field_suggestions(next_field['field']))
        
        pause_response = handle_pause_during_addition(message_lower, memory, step, "Prescription", db, current_user)
        if pause_response:
            return pause_response
        
        if step < len(PRESCRIPTION_FIELDS):
            field = PRESCRIPTION_FIELDS[step]
            value = message.strip()
            
            success, error_msg = process_prescription_field(field, value, memory['collected_data'])
            if not success:
                return ChatResponse(response=error_msg, suggestions=get_field_suggestions(field['field']))
            
            memory['current_step'] = step + 1
            
            if memory['current_step'] >= len(PRESCRIPTION_FIELDS):
                try:
                    data = memory['collected_data']
                    patient = None
                    if data.get('patient_id'):
                        patient = db.query(Patient).filter(Patient.id == data.get('patient_id')).first()
                    if not patient:
                        patient = find_patient_by_name(db, data.get('patient_name'))
                    if not patient:
                        return ChatResponse(response=f"❌ Could not find patient '{data.get('patient_name')}'", suggestions=["View patients", "Add patient"])
                    
                    new_prescription = Prescription(
                        id=uuid4(),
                        patient_id=patient.id,
                        prescribed_by=current_user.id,
                        drug_name=data.get('drug_name'),
                        dosage=data.get('dosage'),
                        duration=data.get('duration'),
                        method=data.get('method', 'Oral'),
                        quantity=data.get('quantity'),
                        unit=data.get('unit'),
                        notes=f"Prescribed by Dr. {current_user.first_name}"
                    )
                    db.add(new_prescription)
                    db.commit()
                    response = f"✅ Prescription added for {patient.first_name} {patient.last_name}!"
                    reset_user_memory(user_id)
                    return ChatResponse(response=response, suggestions=["Add another prescription", "View prescriptions", "View patients"])
                except Exception as e:
                    return ChatResponse(response=f"❌ Error: {str(e)}", suggestions=["Try again"])
            
            next_field = PRESCRIPTION_FIELDS[memory['current_step']]
            return ChatResponse(response=next_field['question'], suggestions=get_field_suggestions(next_field['field']))
    
    # Save state for universal commands
    was_adding_patient = memory.get('mode') == 'adding_patient'
    was_adding_prescription = memory.get('mode') == 'adding_prescription'
    saved_mode = memory.get('mode')
    saved_step = memory.get('current_step')
    saved_data = memory.get('collected_data', {}).copy() if memory.get('collected_data') else {}
    
    if was_adding_patient or was_adding_prescription:
        memory['mode'] = None
    
    # ============ SKIP INTENT DETECTION DURING ACTIVE FLOWS ============
    is_in_active_flow = False
    
    if memory.get('mode') in ['adding_patient', 'adding_prescription']:
        is_in_active_flow = True
    
    active_flows = ['ask_update_prescription_field', 'ask_update_prescription_value', 
                    'ask_update_field', 'ask_update_value', 'select_prescription_to_update',
                    'confirm_delete_patient', 'disambiguate_search']
    
    if memory.get('pending_action') in active_flows:
        is_in_active_flow = True
    
    if is_in_active_flow:
        temp_intent_result = extract_intent_and_entities(message)
        temp_intent = temp_intent_result.get("intent", "unknown")
        
        # FIX: Added more interrupting intents
        interrupting_intents = ['search', 'view_patients', 'view_prescriptions', 
                               'statistics', 'delete_patient', 'update_patient', 
                               'update_prescription', 'help', 'greeting', 'small_talk',
                               'add_prescription', 'add_patient']
        
        if temp_intent in interrupting_intents:
            memory['interrupted_mode'] = memory.get('mode')
            memory['interrupted_step'] = memory.get('current_step')
            memory['interrupted_data'] = memory.get('collected_data', {}).copy()
            memory['interrupted_pending_action'] = memory.get('pending_action')
            memory['interrupted_pending_data'] = memory.get('pending_patients', []) if memory.get('pending_patients') else None
            memory['interrupted_update_prescription'] = memory.get('pending_update_prescription')
            memory['interrupted_update_prescription_field'] = memory.get('update_prescription_field')
            # FIX: Save update patient state
            memory['interrupted_update_patient'] = memory.get('pending_update_patient')
            memory['interrupted_update_field'] = memory.get('update_field')
            
            memory['mode'] = None
            memory['current_step'] = 0
            memory['collected_data'] = {}
            memory['pending_action'] = None
            memory['pending_interrupt_restore'] = True
            
            intent = temp_intent
            patient_name = temp_intent_result.get("patient_first_name", "")
            patient_last = temp_intent_result.get("patient_last_name", "")
            update_field = temp_intent_result.get("update_field", "")
            new_value = temp_intent_result.get("new_value")
            medicine_name = temp_intent_result.get("medicine_name", "")
            search_term = temp_intent_result.get("search_term", "")
            
            is_in_active_flow = False
        else:
            intent = "continue_flow"
            patient_name = ""
            patient_last = ""
            update_field = ""
            new_value = None
            medicine_name = ""
            search_term = ""
    else:
        intent_result = extract_intent_and_entities(message)
        intent = intent_result.get("intent", "unknown")
        patient_name = intent_result.get("patient_first_name", "")
        patient_last = intent_result.get("patient_last_name", "")
        update_field = intent_result.get("update_field", "")
        new_value = intent_result.get("new_value")
        medicine_name = intent_result.get("medicine_name", "")
        search_term = intent_result.get("search_term", "")
    
    def add_pause_resume(response, suggestions):
        if was_adding_patient or was_adding_prescription:
            memory['mode'] = saved_mode
            memory['current_step'] = saved_step
            memory['collected_data'] = saved_data
            response += "\n\n⏸️ Addition paused. Say 'continue' to resume, or 'cancel' to abandon."
            suggestions = ["Continue", "Cancel"] + suggestions
        return ChatResponse(response=response, suggestions=suggestions)
    
    # ============ UNIVERSAL COMMANDS ============
    
    if intent == "greeting":
        return add_pause_resume(random.choice(["Hello! 👋 How can I help?", "Hi there! Ready to help with your patients."]), ["Add patient", "Show patients"])
    
    if intent == "thanks":
        return add_pause_resume(random.choice(["You're welcome! 😊", "My pleasure!", "Happy to help!"]), ["Add patient", "Show patients"])
    
    if intent == "goodbye":
        return add_pause_resume(random.choice(["Goodbye! 👋", "See you later!", "Take care!"]), ["Add patient", "Show patients"])
    
    if intent == "small_talk":
        return add_pause_resume("I'm your medical assistant! I can help you manage patients, add prescriptions, and more. What would you like to do?", ["Add patient", "Show patients", "Help"])
    
    if intent == "help":
        help_text = """🤖 **Doctor AI Assistant - Help**

**Patients:** 
• "Add a patient named Rithanya Sri" - Add new patient
• "Show my patients" - View all patients  
• "Update John age to 35" - Update age directly
• "Update patient named John" - Then choose what to update
• "Delete patient named John" - Delete a patient
• "Find patient named Shree" - Search for a patient

**Prescriptions:**
• "Add a prescription for John" - Add prescription
• "Give paracetamol to John" - Add prescription with medicine
• "Show medicines for John" - View prescriptions
• "view prescription" - View all prescriptions

**Other:** "Statistics", "Help"

During addition, say "continue" to resume or "cancel" to abandon."""
        return add_pause_resume(help_text, ["Add patient", "Show patients", "Statistics"])
    
    if intent == "statistics":
        patient_count = db.query(Patient).filter(Patient.is_deleted == False).count()
        prescription_count = db.query(Prescription).filter(Prescription.is_deleted == False).count()
        return add_pause_resume(f"📊 You have {patient_count} patients and {prescription_count} prescriptions.", ["View patients", "Add patient"])
    
    if intent == "view_patients":
        patients = db.query(Patient).filter(Patient.is_deleted == False).limit(20).all()
        if patients:
            patient_list = "\n".join([format_patient_display(p) for p in patients])
            response = f"📋 Your patients ({len(patients)}):\n{patient_list}"
        else:
            response = "📋 No patients yet. Say 'Add patient' to add one!"

        if memory.get('pending_interrupt_restore') or memory.get('interrupted_update_prescription') or memory.get('interrupted_update_patient'):
            response += "\n\n⏸️ You had an interrupted update. Say 'continue' to resume."
            suggestions = ["Continue", "Cancel", "Add patient", "Add prescription", "Statistics"]
            
        if memory.get('interrupted_update_prescription'):
            response += f"\n\n⏸️ You were updating a prescription. Say 'continue' to resume."
            suggestions = ["Continue", "Cancel", "Add patient", "Add prescription", "Statistics"]
            memory['pending_update_prescription'] = memory.get('interrupted_update_prescription')
            memory['pending_action'] = 'ask_update_prescription_field'
            memory['interrupted_update_prescription'] = None
            memory['pending_interrupt_restore'] = False
            return ChatResponse(response=response, suggestions=suggestions)
        
        return add_pause_resume(response, ["Add patient", "Add prescription", "Statistics"])
          
    # ============ SEARCH WITH DISAMBIGUATION ============
    
    if intent == "search" and search_term:
        patients = find_patients_by_name_partial(db, search_term)
        if patients:
            if len(patients) == 1:
                patient = patients[0]
                response = f"🔍 Found patient:\n{format_patient_display(patient)}"
                return add_pause_resume(response, ["View patients", "Add prescription"])
            else:
                memory['pending_action'] = 'disambiguate_search'
                memory['pending_search_term'] = search_term
                memory['pending_search_patients'] = [{'id': str(p.id), 'name': f"{p.first_name} {p.last_name}", 'age': p.age, 'mobile': p.mobile_number} for p in patients]
                response = f"🔍 Found {len(patients)} patients matching '{search_term}':\n\n{format_patient_list_for_selection(patients)}\n\nPlease provide more details (age, mobile, or select by number) to identify the correct patient."
                suggestions = [f"{p.first_name} {p.last_name}" for p in patients[:3]]
                return ChatResponse(response=response, suggestions=suggestions)
        else:
            response = f"🔍 No patients found matching '{search_term}'."
            return add_pause_resume(response, ["Search again", "View patients"])
    
    # ============ DELETE PATIENT WITH DISAMBIGUATION ============
    
    if intent == "delete_patient" and patient_name:
        patients = find_patients_by_name_partial(db, patient_name)
        
        if not patients:
            response = f"❌ Couldn't find any patient matching '{patient_name}'."
            return add_pause_resume(response, ["View patients", "Search"])
        
        if len(patients) == 1:
            patient = patients[0]
            delete_patient_and_prescriptions(db, patient)
            response = f"🗑️ Deleted {patient.first_name} {patient.last_name} and their prescriptions."
            if was_adding_patient or was_adding_prescription:
                reset_user_memory(user_id)
            return ChatResponse(response=response, suggestions=["View patients", "Add patient"])
        else:
            memory['pending_action'] = 'confirm_delete_patient'
            memory['pending_delete_patients'] = [{'id': str(p.id), 'name': f"{p.first_name} {p.last_name}", 'age': p.age, 'mobile': p.mobile_number} for p in patients]
            response = f"🔍 Found {len(patients)} patients matching '{patient_name}':\n\n{format_patient_list_for_selection(patients)}\n\nPlease specify which one to delete (by number, age, or mobile number)."
            suggestions = [f"{p.first_name} {p.last_name}" for p in patients[:3]]
            return ChatResponse(response=response, suggestions=suggestions)
    
    # ============ VIEW PRESCRIPTIONS ============
    
    if intent == "view_prescriptions":
        if patient_name:
            patient = find_patient_by_name(db, patient_name)
            if patient:
                prescriptions = db.query(Prescription).filter(
                    Prescription.patient_id == patient.id,
                    Prescription.is_deleted == False
                ).all()
                if prescriptions:
                    pres_list = []
                    for p in prescriptions:
                        dosage = p.dosage if p.dosage else "Not specified"
                        duration = p.duration if p.duration else "Not specified"
                        method = p.method if p.method else "Not specified"
                        quantity = p.quantity if p.quantity else "Not specified"
                        unit = p.unit if p.unit else ""
                        pres_list.append(f"• {p.drug_name} | Dosage: {dosage} | Duration: {duration} | Method: {method} | Quantity: {quantity} {unit}")
                    response = f"📋 {patient.first_name} {patient.last_name}'s prescriptions ({len(prescriptions)}):\n" + "\n".join(pres_list)
                    suggestions = ["Add prescription", "Update prescription"]
                else:
                    response = f"📋 No prescriptions for {patient.first_name} {patient.last_name}."
                    suggestions = ["Add prescription", "View patients"]
            else:
                response = f"❌ Couldn't find patient '{patient_name}'."
                suggestions = ["View patients", "Search patients"]
        else:
            prescriptions = db.query(Prescription).filter(Prescription.is_deleted == False).all()
            if prescriptions:
                pres_list = []
                for p in prescriptions:
                    patient = db.query(Patient).filter(Patient.id == p.patient_id).first()
                    patient_name_display = f"{patient.first_name} {patient.last_name}" if patient else "Unknown"
                    dosage = p.dosage if p.dosage else "Not specified"
                    duration = p.duration if p.duration else "Not specified"
                    pres_list.append(f"• {patient_name_display}: {p.drug_name} | Dosage: {dosage} | Duration: {duration}")
                response = f"📋 All prescriptions ({len(prescriptions)}):\n" + "\n".join(pres_list)
                suggestions = ["Add prescription", "View patients"]
            else:
                response = "📋 No prescriptions found. Say 'Add prescription' to add one."
                suggestions = ["Add prescription", "View patients"]
        
        if was_adding_patient or was_adding_prescription:
            reset_user_memory(user_id)
        
        return ChatResponse(response=response, suggestions=suggestions)
    
    # ============ UPDATE PATIENT ============
    
    if intent == "update_patient" and patient_name and update_field and new_value is not None:
        patient = find_patient_by_name(db, patient_name)
        if patient:
            if update_field == 'age':
                patient.age = int(new_value)
            elif update_field == 'mobile':
                patient.mobile_number = str(new_value)
            elif update_field == 'gender':
                patient.gender = str(new_value).capitalize()
            elif update_field == 'address':
                patient.address = str(new_value)
            elif update_field == 'dob':
                dob = extract_dob_from_text(str(new_value))
                if dob:
                    patient.dob = dob
                    patient.age = calculate_age(dob)
            db.commit()
            response = f"✅ Updated {patient.first_name} {patient.last_name}'s {update_field} to {new_value}"
        else:
            response = f"❌ Couldn't find patient '{patient_name}'."
        return add_pause_resume(response, ["View patients", "Update another"])
    
    if intent == "update_patient_ask" and patient_name:
        patients = find_patients_by_name_partial(db, patient_name)
        if len(patients) > 1:
            memory['pending_action'] = 'disambiguate_update_patient'
            memory['pending_update_patients'] = [{'id': str(p.id), 'name': f"{p.first_name} {p.last_name}"} for p in patients]
            response = f"🔍 Found {len(patients)} patients matching '{patient_name}':\n\n{format_patient_list_for_selection(patients)}\n\nWhich patient would you like to update?"
            suggestions = [p['name'] for p in memory['pending_update_patients'][:3]]
            return ChatResponse(response=response, suggestions=suggestions)
        
        patient = patients[0] if patients else None
        if patient:
            memory['pending_update_patient'] = {'id': str(patient.id), 'name': f"{patient.first_name} {patient.last_name}"}
            memory['pending_action'] = 'ask_update_field'
            response = f"What would you like to update for {patient.first_name} {patient.last_name}?\n\n• Age\n• Gender\n• Mobile\n• Address\n• DOB"
            suggestions = ["Age", "Gender", "Mobile", "Address", "DOB"]
            return ChatResponse(response=response, suggestions=suggestions)
        else:
            response = f"❌ Couldn't find patient '{patient_name}'."
            return add_pause_resume(response, ["View patients", "Search"])
    
    # ============ HANDLE UPDATE PATIENT FIELD RESPONSE ============
    if memory.get('pending_action') == 'ask_update_field':
        user_input = message_lower.strip()
        patient_info = memory.get('pending_update_patient', {})
        patient_id = patient_info.get('id')
        
        if patient_id:
            patient = db.query(Patient).filter(Patient.id == patient_id).first()
            if patient:
                # FIX: Handle single word field names FIRST
                if user_input in ['age', 'gender', 'mobile', 'address', 'dob']:
                    memory['update_field'] = user_input
                    memory['pending_action'] = 'ask_update_value'
                    return ChatResponse(response=f"What is the new {user_input} for {patient.first_name} {patient.last_name}?", suggestions=get_field_suggestions(user_input))
                
                combined_match = re.match(r'(age|gender|mobile|address|dob)\s+(.+)', user_input)
                
                if combined_match:
                    field = combined_match.group(1)
                    new_value = combined_match.group(2).strip()
                    
                    if field == 'age':
                        try:
                            patient.age = int(new_value)
                            db.commit()
                            response = f"✅ Updated {patient.first_name} {patient.last_name}'s age to {new_value}"
                            memory['pending_action'] = None
                            memory['pending_update_patient'] = None
                            return add_pause_resume(response, ["View patients", "Update another"])
                        except:
                            return ChatResponse(response="Please provide a valid number for age.", suggestions=["25", "30", "40"])
                    elif field == 'gender':
                        if new_value.lower() in ['male', 'female', 'other']:
                            patient.gender = new_value.capitalize()
                            db.commit()
                            response = f"✅ Updated {patient.first_name} {patient.last_name}'s gender to {new_value}"
                            memory['pending_action'] = None
                            memory['pending_update_patient'] = None
                            return add_pause_resume(response, ["View patients", "Update another"])
                        else:
                            return ChatResponse(response="Gender must be Male, Female, or Other", suggestions=["Male", "Female", "Other"])
                    elif field == 'mobile':
                        if re.match(r'^\d{10}$', new_value):
                            patient.mobile_number = new_value
                            db.commit()
                            response = f"✅ Updated {patient.first_name} {patient.last_name}'s mobile to {new_value}"
                            memory['pending_action'] = None
                            memory['pending_update_patient'] = None
                            return add_pause_resume(response, ["View patients", "Update another"])
                        else:
                            return ChatResponse(response="Mobile number must be 10 digits.", suggestions=["9876543210"])
                    elif field == 'address':
                        if new_value:
                            patient.address = new_value
                            db.commit()
                            response = f"✅ Updated {patient.first_name} {patient.last_name}'s address to {new_value}"
                            memory['pending_action'] = None
                            memory['pending_update_patient'] = None
                            return add_pause_resume(response, ["View patients", "Update another"])
                        else:
                            return ChatResponse(response="Address cannot be empty.", suggestions=["123 Main St"])
                    elif field == 'dob':
                        dob = extract_dob_from_text(new_value)
                        if dob:
                            patient.dob = dob
                            patient.age = calculate_age(dob)
                            db.commit()
                            response = f"✅ Updated {patient.first_name} {patient.last_name}'s date of birth"
                            memory['pending_action'] = None
                            memory['pending_update_patient'] = None
                            return add_pause_resume(response, ["View patients", "Update another"])
                        else:
                            return ChatResponse(response="Invalid date format. Use: 15 May 1990", suggestions=["15 May 1990"])
                
                else:
                    response = f"Please specify what to update for {patient.first_name} {patient.last_name}:\n\n• Age\n• Gender\n• Mobile\n• Address\n• DOB\n\nYou can say 'age 30' or just 'age' then provide the value."
                    suggestions = ["age 30", "gender Male", "mobile 9876543210", "address kerala"]
                    return ChatResponse(response=response, suggestions=suggestions)
        
        memory['pending_action'] = None
        memory['pending_update_patient'] = None

    # ============ HANDLE UPDATE PATIENT VALUE ============
    if memory.get('pending_action') == 'ask_update_value':
        user_input = message.strip()
        field = memory.get('update_field', '')
        patient_info = memory.get('pending_update_patient', {})
        patient_id = patient_info.get('id')
        
        if patient_id and field:
            patient = db.query(Patient).filter(Patient.id == patient_id).first()
            if patient:
                if field == 'age':
                    try:
                        patient.age = int(user_input)
                        db.commit()
                        response = f"✅ Updated {patient.first_name} {patient.last_name}'s age to {user_input}"
                        memory['pending_action'] = None
                        memory['pending_update_patient'] = None
                        memory['update_field'] = None
                        return add_pause_resume(response, ["View patients", "Update another"])
                    except:
                        return ChatResponse(response="Please provide a valid number for age.", suggestions=["25", "30", "40"])
                elif field == 'gender':
                    if user_input.lower() in ['male', 'female', 'other']:
                        patient.gender = user_input.capitalize()
                        db.commit()
                        response = f"✅ Updated {patient.first_name} {patient.last_name}'s gender to {user_input}"
                        memory['pending_action'] = None
                        memory['pending_update_patient'] = None
                        memory['update_field'] = None
                        return add_pause_resume(response, ["View patients", "Update another"])
                    else:
                        return ChatResponse(response="Gender must be Male, Female, or Other", suggestions=["Male", "Female", "Other"])
                elif field == 'mobile':
                    if re.match(r'^\d{10}$', user_input):
                        patient.mobile_number = user_input
                        db.commit()
                        response = f"✅ Updated {patient.first_name} {patient.last_name}'s mobile to {user_input}"
                        memory['pending_action'] = None
                        memory['pending_update_patient'] = None
                        memory['update_field'] = None
                        return add_pause_resume(response, ["View patients", "Update another"])
                    else:
                        return ChatResponse(response="Mobile number must be 10 digits.", suggestions=["9876543210"])
                elif field == 'address':
                    if user_input:
                        patient.address = user_input
                        db.commit()
                        response = f"✅ Updated {patient.first_name} {patient.last_name}'s address to {user_input}"
                        memory['pending_action'] = None
                        memory['pending_update_patient'] = None
                        memory['update_field'] = None
                        return add_pause_resume(response, ["View patients", "Update another"])
                    else:
                        return ChatResponse(response="Address cannot be empty.", suggestions=["123 Main St"])
                elif field == 'dob':
                    dob = extract_dob_from_text(user_input)
                    if dob:
                        patient.dob = dob
                        patient.age = calculate_age(dob)
                        db.commit()
                        response = f"✅ Updated {patient.first_name} {patient.last_name}'s date of birth"
                        memory['pending_action'] = None
                        memory['pending_update_patient'] = None
                        memory['update_field'] = None
                        return add_pause_resume(response, ["View patients", "Update another"])
                    else:
                        return ChatResponse(response="Invalid date format. Use: 15 May 1990", suggestions=["15 May 1990"])
        
        memory['pending_action'] = None
        memory['pending_update_patient'] = None
        memory['update_field'] = None
    
    # ============ DISAMBIGUATE UPDATE PATIENT ============
    if memory.get('pending_action') == 'disambiguate_update_patient':
        user_input = message_lower.strip()
        pending_patients = memory.get('pending_update_patients', [])
        
        selected_patient = None
        if user_input.isdigit() and 1 <= int(user_input) <= len(pending_patients):
            idx = int(user_input) - 1
            patient_id = pending_patients[idx]['id']
            selected_patient = db.query(Patient).filter(Patient.id == patient_id).first()
        else:
            for p_data in pending_patients:
                if user_input.lower() in p_data['name'].lower():
                    selected_patient = db.query(Patient).filter(Patient.id == p_data['id']).first()
                    break
        
        if selected_patient:
            memory['pending_update_patient'] = {'id': str(selected_patient.id), 'name': f"{selected_patient.first_name} {selected_patient.last_name}"}
            memory['pending_action'] = 'ask_update_field'
            memory['pending_update_patients'] = None
            response = f"What would you like to update for {selected_patient.first_name} {selected_patient.last_name}?\n\n• Age\n• Gender\n• Mobile\n• Address\n• DOB"
            suggestions = ["Age", "Gender", "Mobile", "Address", "DOB"]
            return ChatResponse(response=response, suggestions=suggestions)
        else:
            response = "Please select a valid patient by number or name."
            return ChatResponse(response=response, suggestions=[p['name'] for p in pending_patients[:3]])
        
    # ============ UPDATE PRESCRIPTION ============
    if intent == "update_prescription":
        patient = None
        if patient_name:
            patients = find_patients_by_name_partial(db, patient_name)
            if len(patients) > 1:
                memory['pending_action'] = 'disambiguate_prescription_update'
                memory['pending_patients'] = [{'id': str(p.id), 'name': f"{p.first_name} {p.last_name}"} for p in patients]
                response = f"🔍 Found {len(patients)} patients matching '{patient_name}':\n\n{format_patient_list_for_selection(patients)}\n\nWhich patient's prescription would you like to update?"
                suggestions = [p['name'] for p in memory['pending_patients'][:3]]
                return ChatResponse(response=response, suggestions=suggestions)
            patient = patients[0] if patients else None
        
        if not patient and medicine_name:
            prescription = db.query(Prescription).filter(
                Prescription.drug_name.ilike(f"%{medicine_name}%"),
                Prescription.is_deleted == False
            ).first()
            if prescription:
                patient = db.query(Patient).filter(Patient.id == prescription.patient_id).first()
        
        if patient:
            prescriptions = db.query(Prescription).filter(
                Prescription.patient_id == patient.id,
                Prescription.is_deleted == False
            ).all()
            
            if len(prescriptions) == 1:
                prescription = prescriptions[0]
                memory['pending_update_prescription'] = {
                    'id': str(prescription.id),
                    'drug_name': prescription.drug_name
                }
                memory['pending_action'] = 'ask_update_prescription_field'
                response = f"What would you like to update for {prescription.drug_name}?\n\n• Dosage\n• Duration\n• Method\n• Quantity\n• Unit"
                suggestions = ["Dosage", "Duration", "Method", "Quantity", "Unit"]
                return ChatResponse(response=response, suggestions=suggestions)
            elif len(prescriptions) > 1:
                pres_list = []
                for i, p in enumerate(prescriptions, 1):
                    pres_list.append(f"{i}. {p.drug_name} | Dosage: {p.dosage or 'N/A'} | Duration: {p.duration or 'N/A'}")
                
                memory['pending_action'] = 'select_prescription_to_update'
                memory['pending_prescriptions'] = [{'id': str(p.id), 'name': p.drug_name} for p in prescriptions]
                response = f"Found {len(prescriptions)} prescriptions for {patient.first_name} {patient.last_name}:\n\n" + "\n".join(pres_list) + "\n\nWhich one would you like to update? (Say the number or drug name)"
                suggestions = [p.drug_name for p in prescriptions[:3]]
                return ChatResponse(response=response, suggestions=suggestions)
            else:
                response = f"No prescriptions found for {patient.first_name} {patient.last_name}."
        else:
            response = f"❌ Could not find patient '{patient_name or medicine_name}'."
        
        return add_pause_resume(response, ["View prescriptions", "Add prescription"])
    
    # ============ DISAMBIGUATE PRESCRIPTION UPDATE ============
    
    if memory.get('pending_action') == 'disambiguate_prescription_update':
        user_input = message_lower.strip()
        pending_patients = memory.get('pending_patients', [])

        print(f"DEBUG: user_input='{user_input}'")
        print(f"DEBUG: pending_patients={[p['name'] for p in pending_patients]}")
        
        selected_patient = None
        if user_input.isdigit() and 1 <= int(user_input) <= len(pending_patients):
            idx = int(user_input) - 1
            patient_id = pending_patients[idx]['id']
            selected_patient = db.query(Patient).filter(Patient.id == patient_id).first()
        else:
            for p_data in pending_patients:
                #if user_input.lower() in p_data['name'].lower():
                #if user_input.lower() in p_data['name'].lower() or p_data['name'].lower() in user_input.lower():
                #if user_input == p_data['name'].lower():
                if user_input.replace(' ', '') == p_data['name'].lower().replace(' ', ''):
                    selected_patient = db.query(Patient).filter(Patient.id == p_data['id']).first()
                    break
                if not selected_patient:
                    if user_input.lower() in p_data['name'].lower() or p_data['name'].lower() in user_input.lower():
                        selected_patient = db.query(Patient).filter(Patient.id == p_data['id']).first()
                        break
                    #selected_patient = db.query(Patient).filter(Patient.id == p_data['id']).first()
                    #break
        
        if selected_patient:
            memory['pending_patients'] = None
            memory['pending_action'] = None
            # Now get prescriptions for this patient
            prescriptions = db.query(Prescription).filter(
                Prescription.patient_id == selected_patient.id,
                Prescription.is_deleted == False
            ).all()
            
            if len(prescriptions) == 1:
                prescription = prescriptions[0]
                memory['pending_update_prescription'] = {
                    'id': str(prescription.id),
                    'drug_name': prescription.drug_name
                }
                memory['pending_action'] = 'ask_update_prescription_field'
                response = f"What would you like to update for {prescription.drug_name}?\n\n• Dosage\n• Duration\n• Method\n• Quantity\n• Unit"
                suggestions = ["Dosage", "Duration", "Method", "Quantity", "Unit"]
                return ChatResponse(response=response, suggestions=suggestions)
            else:
                pres_list = []
                for i, p in enumerate(prescriptions, 1):
                    pres_list.append(f"{i}. {p.drug_name} | Dosage: {p.dosage or 'N/A'} | Duration: {p.duration or 'N/A'}")
                
                memory['pending_action'] = 'select_prescription_to_update'
                memory['pending_prescriptions'] = [{'id': str(p.id), 'name': p.drug_name} for p in prescriptions]
                response = f"Found {len(prescriptions)} prescriptions for {selected_patient.first_name} {selected_patient.last_name}:\n\n" + "\n".join(pres_list) + "\n\nWhich one would you like to update?"
                suggestions = [p.drug_name for p in prescriptions[:3]]
                return ChatResponse(response=response, suggestions=suggestions)
        else:
            response = "Please select a valid patient by number or name."
            return ChatResponse(response=response, suggestions=[p['name'] for p in pending_patients[:3]])
    
    # ============ ADD PRESCRIPTION FOR SELECTED PATIENT ============
    if intent == "add_prescription" and memory.get('selected_patient_id'):
        patient_id = memory.get('selected_patient_id')
        patient = db.query(Patient).filter(Patient.id == patient_id).first()
        if patient:
            memory.update({
                'mode': 'adding_prescription',
                'current_step': 1,
                'collected_data': {
                    'patient_name': f"{patient.first_name} {patient.last_name}", 
                    'patient_id': str(patient.id)
                }
            })
            memory['selected_patient_id'] = None
            if medicine_name:
                memory['collected_data']['drug_name'] = capitalize_name(medicine_name)
                memory['current_step'] = 2
                response = PRESCRIPTION_FIELDS[2]['question']
            else:
                response = PRESCRIPTION_FIELDS[1]['question']
            return ChatResponse(response=response, suggestions=["Cancel"])
        
    # ============ ADD PRESCRIPTION FLOW ============
    
    if intent == "add_prescription":
        if was_adding_patient or was_adding_prescription:
            memory['mode'] = None
        
        memory.update({'mode': 'adding_prescription', 'current_step': 0, 'collected_data': {}})
        
        if patient_name:
            memory['collected_data']['patient_name'] = capitalize_name(patient_name)
            memory['current_step'] = 1
            patient = find_patient_by_name(db, patient_name)
            if patient:
                memory['collected_data']['patient_id'] = str(patient.id)
        
        if medicine_name:
            memory['collected_data']['drug_name'] = capitalize_name(medicine_name)
            if memory['current_step'] <= 1:
                memory['current_step'] = 2
        
        dosage_match = re.search(r'(\d+(?:\.\d+)?)\s*(mg|ml|g|mcg|tablet|capsule)s?', message_lower)
        if dosage_match and memory['current_step'] <= 2:
            dosage_value = dosage_match.group(1) + dosage_match.group(2)
            memory['collected_data']['dosage'] = dosage_value
            if memory['current_step'] <= 2:
                memory['current_step'] = 3
        
        duration_match = re.search(r'(\d+)\s*(days?|weeks?|months?)', message_lower)
        if duration_match and memory['current_step'] <= 3:
            memory['collected_data']['duration'] = duration_match.group(0)
            if memory['current_step'] <= 3:
                memory['current_step'] = 4
        
        method_keywords = ['oral', 'topical', 'intravenous', 'iv', 'intramuscular', 'im']
        for method in method_keywords:
            if method in message_lower and memory['current_step'] <= 4:
                method_val = 'Intravenous' if method in ['iv', 'intravenous'] else ('Intramuscular' if method in ['im', 'intramuscular'] else method.capitalize())
                memory['collected_data']['method'] = method_val
                if memory['current_step'] <= 4:
                    memory['current_step'] = 5
                break
        
        if patient_name and memory['current_step'] >= 1:
            patients = find_patients_by_name_partial(db, patient_name)
            if len(patients) > 1:
                patient_list = []
                for i, p in enumerate(patients, 1):
                    patient_list.append(f"{i}. {p.first_name} {p.last_name} | Age: {p.age or '?'} | Mobile: {p.mobile_number or 'N/A'}")
                
                memory['pending_action'] = 'select_patient_for_prescription'
                memory['pending_patients'] = [{'id': str(p.id), 'name': f"{p.first_name} {p.last_name}"} for p in patients]
                memory['pending_medicine_name'] = medicine_name
                memory['pending_dosage'] = memory['collected_data'].get('dosage')
                memory['pending_duration'] = memory['collected_data'].get('duration')
                memory['pending_method'] = memory['collected_data'].get('method')
                memory['mode'] = None
                response = f"🔍 Found {len(patients)} patients matching '{patient_name}':\n\n" + "\n".join(patient_list) + "\n\nPlease specify which patient (by number or full name)."
                suggestions = [f"{p.first_name} {p.last_name}" for p in patients[:3]]
                return ChatResponse(response=response, suggestions=suggestions)
        
        if memory['current_step'] < len(PRESCRIPTION_FIELDS):
            next_field = PRESCRIPTION_FIELDS[memory['current_step']]
            response = next_field['question']
            
            captured = []
            if memory['collected_data'].get('patient_name'):
                captured.append(f"patient: {memory['collected_data']['patient_name']}")
            if memory['collected_data'].get('drug_name'):
                captured.append(f"medicine: {memory['collected_data']['drug_name']}")
            if memory['collected_data'].get('dosage'):
                captured.append(f"dosage: {memory['collected_data']['dosage']}")
            if memory['collected_data'].get('duration'):
                captured.append(f"duration: {memory['collected_data']['duration']}")
            if memory['collected_data'].get('method'):
                captured.append(f"method: {memory['collected_data']['method']}")
            
            if captured:
                response += f"\n\n✅ Already captured: {', '.join(captured)}"
            
            response += "\n\n(You can say 'cancel' to abort or 'show my patients' to pause)"
            return ChatResponse(response=response, suggestions=["Cancel"])
        else:
            try:
                data = memory['collected_data']
                patient = None
                if data.get('patient_id'):
                    patient = db.query(Patient).filter(Patient.id == data.get('patient_id')).first()
                if not patient and data.get('patient_name'):
                    patient = find_patient_by_name(db, data.get('patient_name'))
                
                if not patient:
                    response = f"❌ Could not find patient '{data.get('patient_name')}'. Please add the patient first or provide more details."
                    memory['mode'] = None
                    return ChatResponse(response=response, suggestions=["View patients", "Add patient", "Search"])
                
                new_prescription = Prescription(
                    id=uuid4(),
                    patient_id=patient.id,
                    prescribed_by=current_user.id,
                    drug_name=data.get('drug_name'),
                    dosage=data.get('dosage'),
                    duration=data.get('duration'),
                    method=data.get('method', 'Oral'),
                    quantity=data.get('quantity'),
                    unit=data.get('unit'),
                    notes=f"Prescribed by Dr. {current_user.first_name}"
                )
                db.add(new_prescription)
                db.commit()
                response = f"✅ Prescription added for {patient.first_name} {patient.last_name}!"
                reset_user_memory(user_id)
                return ChatResponse(response=response, suggestions=["Add another prescription", "View prescriptions", "View patients"])
            except Exception as e:
                response = f"❌ Error: {str(e)}"
                memory['mode'] = None
                return ChatResponse(response=response, suggestions=["Try again"])
    
    # ============ ADD PATIENT FLOW ============
    
    if intent == "add_patient":
        if was_adding_patient or was_adding_prescription:
            memory['mode'] = None
        memory.update({'mode': 'adding_patient', 'current_step': 0, 'collected_data': {}})
        response = PATIENT_FIELDS[0]['question']
        return ChatResponse(response=response, suggestions=["Cancel"])
    
    # ============ SELECT PATIENT FOR PRESCRIPTION ============
    if memory.get('pending_action') == 'select_patient_for_prescription':
        pending_patients = memory.get('pending_patients', [])
        user_input = message_lower.strip()
        saved_medicine_name = memory.get('pending_medicine_name', '')
        saved_dosage = memory.get('pending_dosage')
        saved_duration = memory.get('pending_duration')
        saved_method = memory.get('pending_method')
        
        selected_patient = None
        if user_input.isdigit() and 1 <= int(user_input) <= len(pending_patients):
            idx = int(user_input) - 1
            patient_id = pending_patients[idx]['id']
            selected_patient = db.query(Patient).filter(Patient.id == patient_id).first()
        else:
            for p_data in pending_patients:
                if user_input.lower() in p_data['name'].lower():
                    selected_patient = db.query(Patient).filter(Patient.id == p_data['id']).first()
                    break
        
        if selected_patient:
            collected = {
                'patient_name': f"{selected_patient.first_name} {selected_patient.last_name}",
                'patient_id': str(selected_patient.id)
            }
            if saved_medicine_name:
                collected['drug_name'] = capitalize_name(saved_medicine_name)
            if saved_dosage:
                collected['dosage'] = saved_dosage
            if saved_duration:
                collected['duration'] = saved_duration
            if saved_method:
                collected['method'] = saved_method
            
            next_step = 1
            if collected.get('drug_name'):
                next_step = 2
            if collected.get('dosage'):
                next_step = 3
            if collected.get('duration'):
                next_step = 4
            if collected.get('method'):
                next_step = 5
            
            memory.update({
                'mode': 'adding_prescription',
                'current_step': next_step,
                'collected_data': collected
            })
            
            memory['pending_action'] = None
            memory['pending_patients'] = None
            memory['pending_medicine_name'] = None
            memory['pending_dosage'] = None
            memory['pending_duration'] = None
            memory['pending_method'] = None
            
            if next_step >= len(PRESCRIPTION_FIELDS):
                try:
                    data = memory['collected_data']
                    new_prescription = Prescription(
                        id=uuid4(),
                        patient_id=selected_patient.id,
                        prescribed_by=current_user.id,
                        drug_name=data.get('drug_name'),
                        dosage=data.get('dosage'),
                        duration=data.get('duration'),
                        method=data.get('method', 'Oral'),
                        quantity=data.get('quantity'),
                        unit=data.get('unit'),
                        notes=f"Prescribed by Dr. {current_user.first_name}"
                    )
                    db.add(new_prescription)
                    db.commit()
                    response = f"✅ Prescription added for {selected_patient.first_name} {selected_patient.last_name}!"
                    reset_user_memory(user_id)
                    return ChatResponse(response=response, suggestions=["Add another prescription", "View prescriptions", "View patients"])
                except Exception as e:
                    response = f"❌ Error: {str(e)}"
                    memory['mode'] = None
                    return ChatResponse(response=response, suggestions=["Try again"])
            else:
                next_field = PRESCRIPTION_FIELDS[next_step]
                response = next_field['question']
                captured = []
                if memory['collected_data'].get('patient_name'):
                    captured.append(f"patient: {memory['collected_data']['patient_name']}")
                if memory['collected_data'].get('drug_name'):
                    captured.append(f"medicine: {memory['collected_data']['drug_name']}")
                if memory['collected_data'].get('dosage'):
                    captured.append(f"dosage: {memory['collected_data']['dosage']}")
                if memory['collected_data'].get('duration'):
                    captured.append(f"duration: {memory['collected_data']['duration']}")
                if captured:
                    response += f"\n\n✅ Already captured: {', '.join(captured)}"
                return ChatResponse(response=response, suggestions=["Cancel"])
        
        patients = [db.query(Patient).filter(Patient.id == p['id']).first() for p in pending_patients if db.query(Patient).filter(Patient.id == p['id']).first()]
        patient_list = []
        for i, p in enumerate(patients, 1):
            patient_list.append(f"{i}. {p.first_name} {p.last_name} | Age: {p.age or '?'} | Mobile: {p.mobile_number or 'N/A'}")
        response = f"Please specify which patient:\n\n" + "\n".join(patient_list) + "\n\nEnter the number (1,2,3) or full name."
        suggestions = [f"{p.first_name} {p.last_name}" for p in patients[:3]]
        return ChatResponse(response=response, suggestions=suggestions)
    
    # ============ HANDLE PRESCRIPTION UPDATE FOLLOW-UPS ============
    
    if memory.get('pending_action') == 'select_prescription_to_update':
        pending_prescriptions = memory.get('pending_prescriptions', [])
        user_input = message_lower.strip()
        
        if user_input.isdigit() and 1 <= int(user_input) <= len(pending_prescriptions):
            idx = int(user_input) - 1
            pres_id = pending_prescriptions[idx]['id']
            prescription = db.query(Prescription).filter(Prescription.id == pres_id).first()
            if prescription:
                memory['pending_update_prescription'] = {
                    'id': str(prescription.id),
                    'drug_name': prescription.drug_name
                }
                memory['pending_action'] = 'ask_update_prescription_field'
                response = f"What would you like to update for {prescription.drug_name}?\n\n• Dosage\n• Duration\n• Method\n• Quantity\n• Unit"
                suggestions = ["Dosage", "Duration", "Method", "Quantity", "Unit"]
                return ChatResponse(response=response, suggestions=suggestions)
        
        for p_data in pending_prescriptions:
            if user_input.lower() in p_data['name'].lower():
                prescription = db.query(Prescription).filter(Prescription.id == p_data['id']).first()
                if prescription:
                    memory['pending_update_prescription'] = {
                        'id': str(prescription.id),
                        'drug_name': prescription.drug_name
                    }
                    memory['pending_action'] = 'ask_update_prescription_field'
                    response = f"What would you like to update for {prescription.drug_name}?\n\n• Dosage\n• Duration\n• Method\n• Quantity\n• Unit"
                    suggestions = ["Dosage", "Duration", "Method", "Quantity", "Unit"]
                    return ChatResponse(response=response, suggestions=suggestions)
        
        response = "Please specify by number (1,2,3) or drug name."
        suggestions = [p['name'] for p in pending_prescriptions[:3]]
        return ChatResponse(response=response, suggestions=suggestions)
    
    if memory.get('pending_action') == 'ask_update_prescription_value':
        presc_id = memory.get('pending_update_prescription', {}).get('id')
        if presc_id:
            prescription = db.query(Prescription).filter(Prescription.id == presc_id).first()
            if prescription:
                field = memory.get('update_prescription_field', '')
                new_value = message.strip()
                
                if field == 'dosage':
                    prescription.dosage = new_value
                elif field == 'duration':
                    prescription.duration = new_value
                elif field == 'method':
                    if new_value.lower() in ['oral', 'topical', 'intravenous', 'intramuscular', 'subcutaneous']:
                        prescription.method = new_value.capitalize()
                    else:
                        return ChatResponse(
                            response="Method must be Oral, Topical, Intravenous, Intramuscular, or Subcutaneous",
                            suggestions=["Oral", "Topical", "Intravenous"]
                        )
                elif field == 'quantity':
                    if new_value.isdigit():
                        prescription.quantity = new_value
                    else:
                        return ChatResponse(response="Quantity must be a number", suggestions=["10", "20"])
                elif field == 'unit':
                    if new_value.lower() in ['tablet', 'capsule', 'ml', 'mg', 'g', 'injection', 'cream', 'ointment']:
                        prescription.unit = new_value.capitalize()
                    else:
                        return ChatResponse(
                            response="Unit must be Tablet, Capsule, ml, mg, g, Injection, Cream, or Ointment",
                            suggestions=["Tablet", "Capsule", "ml", "mg"]
                        )
                
                db.commit()
                memory['update_prescription_field'] = None
                memory['pending_action'] = 'ask_update_prescription_field'
                response = f"✅ Updated {prescription.drug_name}'s {field} to {new_value}\n\nWhat else would you like to update for {prescription.drug_name}?\n\n• Dosage\n• Duration\n• Method\n• Quantity\n• Unit\n\nOr say 'done' to finish."
                return add_pause_resume(response, ["Dosage", "Duration", "Method", "Quantity", "Unit", "Done"])
        
        memory['pending_action'] = None
    
    # ============ DISAMBIGUATION HANDLERS ============
    
    if memory.get('pending_action') == 'confirm_delete_patient':
        pending_patients = memory.get('pending_delete_patients', [])
        user_input = message_lower.strip()
        
        if user_input.isdigit() and 1 <= int(user_input) <= len(pending_patients):
            idx = int(user_input) - 1
            patient_id = pending_patients[idx]['id']
            patient = db.query(Patient).filter(Patient.id == patient_id).first()
            if patient:
                delete_patient_and_prescriptions(db, patient)
                response = f"🗑️ Deleted {patient.first_name} {patient.last_name} and their prescriptions."
                memory['pending_action'] = None
                memory['pending_delete_patients'] = None
                return ChatResponse(response=response, suggestions=["View patients", "Add patient"])
        
        if user_input.isdigit():
            for p_data in pending_patients:
                if p_data.get('age') == int(user_input):
                    patient = db.query(Patient).filter(Patient.id == p_data['id']).first()
                    if patient:
                        delete_patient_and_prescriptions(db, patient)
                        response = f"🗑️ Deleted {patient.first_name} {patient.last_name} and their prescriptions."
                        memory['pending_action'] = None
                        memory['pending_delete_patients'] = None
                        return ChatResponse(response=response, suggestions=["View patients", "Add patient"])
        
        if re.match(r'^\d{10}$', user_input):
            for p_data in pending_patients:
                if p_data.get('mobile') == user_input:
                    patient = db.query(Patient).filter(Patient.id == p_data['id']).first()
                    if patient:
                        delete_patient_and_prescriptions(db, patient)
                        response = f"🗑️ Deleted {patient.first_name} {patient.last_name} and their prescriptions."
                        memory['pending_action'] = None
                        memory['pending_delete_patients'] = None
                        return ChatResponse(response=response, suggestions=["View patients", "Add patient"])
        
        for p_data in pending_patients:
            if user_input.lower() in p_data['name'].lower():
                patient = db.query(Patient).filter(Patient.id == p_data['id']).first()
                if patient:
                    delete_patient_and_prescriptions(db, patient)
                    response = f"🗑️ Deleted {patient.first_name} {patient.last_name} and their prescriptions."
                    memory['pending_action'] = None
                    memory['pending_delete_patients'] = None
                    return ChatResponse(response=response, suggestions=["View patients", "Add patient"])
        
        patients = [db.query(Patient).filter(Patient.id == p['id']).first() for p in pending_patients if db.query(Patient).filter(Patient.id == p['id']).first()]
        if patients:
            response = f"Could not identify. Please choose from:\n\n{format_patient_list_for_selection(patients)}\n\nSpecify by number (1,2,3), age, or mobile number."
            suggestions = [f"{p.first_name} {p.last_name}" for p in patients[:3]]
            return ChatResponse(response=response, suggestions=suggestions)
        else:
            memory['pending_action'] = None
            response = "No valid patients found. Please try again."
            return ChatResponse(response=response, suggestions=["View patients", "Search"])
    
    if memory.get('pending_action') == 'disambiguate_search':
        pending_patients = memory.get('pending_search_patients', [])
        user_input = message_lower.strip()
        search_term = memory.get('pending_search_term', '')
        
        if user_input.isdigit() and 1 <= int(user_input) <= len(pending_patients):
            idx = int(user_input) - 1
            patient_id = pending_patients[idx]['id']
            patient = db.query(Patient).filter(Patient.id == patient_id).first()
            if patient:
                response = f"🔍 Selected patient:\n{format_patient_display(patient)}"
                memory['pending_action'] = None
                memory['pending_search_patients'] = None
                memory['pending_search_term'] = None
                return ChatResponse(response=response, suggestions=["View patients", "Add prescription", "Update patient"])
        
        if user_input.isdigit():
            for p_data in pending_patients:
                if p_data.get('age') == int(user_input):
                    patient = db.query(Patient).filter(Patient.id == p_data['id']).first()
                    if patient:
                        response = f"🔍 Selected patient:\n{format_patient_display(patient)}"
                        memory['pending_action'] = None
                        memory['pending_search_patients'] = None
                        memory['pending_search_term'] = None
                        return ChatResponse(response=response, suggestions=["View patients", "Add prescription", "Update patient"])
        
        if re.match(r'^\d{10}$', user_input):
            for p_data in pending_patients:
                if p_data.get('mobile') == user_input:
                    patient = db.query(Patient).filter(Patient.id == p_data['id']).first()
                    if patient:
                        response = f"🔍 Selected patient:\n{format_patient_display(patient)}"
                        memory['pending_action'] = None
                        memory['pending_search_patients'] = None
                        memory['pending_search_term'] = None
                        return ChatResponse(response=response, suggestions=["View patients", "Add prescription", "Update patient"])
        
        for p_data in pending_patients:
            if user_input.lower() in p_data['name'].lower():
                patient = db.query(Patient).filter(Patient.id == p_data['id']).first()
                if patient:
                    response = f"🔍 Selected patient:\n{format_patient_display(patient)}"
                    memory['pending_action'] = None
                    memory['pending_search_patients'] = None
                    memory['pending_search_term'] = None
                    return ChatResponse(response=response, suggestions=["View patients", "Add prescription", "Update patient"])
        
        patients = [db.query(Patient).filter(Patient.id == p['id']).first() for p in pending_patients if db.query(Patient).filter(Patient.id == p['id']).first()]
        if patients:
            response = f"Found {len(patients)} patients matching '{search_term}':\n\n{format_patient_list_for_selection(patients)}\n\nPlease specify by number (1,2,3), age, or mobile number."
            suggestions = [f"{p.first_name} {p.last_name}" for p in patients[:3]]
            return ChatResponse(response=response, suggestions=suggestions)
        else:
            memory['pending_action'] = None
            response = "No valid patients found. Please try again."
            return ChatResponse(response=response, suggestions=["View patients", "Search"])
    
    # ============ RESUME UPDATE PRESCRIPTION AFTER INTERRUPT ============
    if memory.get('interrupted_update_prescription') and (any(word in message_lower for word in ['update', 'resume', 'continue'])):
        prescription_id = memory['interrupted_update_prescription'].get('id')
        prescription = db.query(Prescription).filter(Prescription.id == prescription_id).first()
        if prescription:
            memory['pending_update_prescription'] = memory['interrupted_update_prescription']
            memory['pending_action'] = 'ask_update_prescription_field'
            memory['interrupted_update_prescription'] = None
            memory['pending_interrupt_restore'] = False
            response = f"What would you like to update for {prescription.drug_name}?\n\n• Dosage\n• Duration\n• Method\n• Quantity\n• Unit"
            suggestions = ["Dosage", "Duration", "Method", "Quantity", "Unit", "Cancel"]
            return ChatResponse(response=response, suggestions=suggestions)

    # ============ RESUME / CANCEL ============
    
    if "continue" in message_lower:
        # FIX: Restore interrupted update patient state
        if memory.get('interrupted_update_patient'):
            memory['pending_update_patient'] = memory.get('interrupted_update_patient')
            memory['update_field'] = memory.get('interrupted_update_field')
            memory['pending_action'] = memory.get('interrupted_pending_action')
            memory['interrupted_update_patient'] = None
            memory['interrupted_update_field'] = None
            patient_info = memory.get('pending_update_patient', {})
            patient_name = patient_info.get('name', 'the patient')
            if memory.get('pending_action') == 'ask_update_field':
                response = f"What would you like to update for {patient_name}?\n\n• Age\n• Gender\n• Mobile\n• Address\n• DOB"
                suggestions = ["Age", "Gender", "Mobile", "Address", "DOB"]
                return ChatResponse(response=response, suggestions=suggestions)
            elif memory.get('pending_action') == 'ask_update_value':
                field = memory.get('update_field', 'value')
                return ChatResponse(response=f"What is the new {field} for {patient_name}?", suggestions=get_field_suggestions(field))
        
        # Restore interrupted update prescription
        elif memory.get('interrupted_update_prescription'):
            memory['pending_update_prescription'] = memory.get('interrupted_update_prescription')
            memory['pending_action'] = 'ask_update_prescription_field'
            memory['interrupted_update_prescription'] = None
            prescription = memory.get('pending_update_prescription', {})
            drug_name = prescription.get('drug_name', 'prescription')
            response = f"What would you like to update for {drug_name}?\n\n• Dosage\n• Duration\n• Method\n• Quantity\n• Unit"
            suggestions = ["Dosage", "Duration", "Method", "Quantity", "Unit"]
            return ChatResponse(response=response, suggestions=suggestions)
        
        # Restore interrupted addition
        elif memory.get('interrupted_mode') == 'adding_patient':
            memory['mode'] = 'adding_patient'
            memory['current_step'] = memory.get('interrupted_step', 0)
            memory['collected_data'] = memory.get('interrupted_data', {}).copy()
            memory['interrupted_mode'] = None
            if memory['current_step'] < len(PATIENT_FIELDS):
                next_field = PATIENT_FIELDS[memory['current_step']]
                return ChatResponse(response=next_field['question'], suggestions=get_field_suggestions(next_field['field']))
        
        elif memory.get('interrupted_mode') == 'adding_prescription':
            memory['mode'] = 'adding_prescription'
            memory['current_step'] = memory.get('interrupted_step', 0)
            memory['collected_data'] = memory.get('interrupted_data', {}).copy()
            memory['interrupted_mode'] = None
            if memory['current_step'] < len(PRESCRIPTION_FIELDS):
                next_field = PRESCRIPTION_FIELDS[memory['current_step']]
                return ChatResponse(response=next_field['question'], suggestions=get_field_suggestions(next_field['field']))
        
        # Normal continue for active addition
        elif memory.get('mode') == 'adding_patient':
            if memory['current_step'] < len(PATIENT_FIELDS):
                next_field = PATIENT_FIELDS[memory['current_step']]
                return ChatResponse(response=next_field['question'], suggestions=get_field_suggestions(next_field['field']))
        
        elif memory.get('mode') == 'adding_prescription':
            if memory['current_step'] < len(PRESCRIPTION_FIELDS):
                next_field = PRESCRIPTION_FIELDS[memory['current_step']]
                return ChatResponse(response=next_field['question'], suggestions=get_field_suggestions(next_field['field']))
    
    if "cancel" in message_lower and (memory.get('mode') in ['adding_patient', 'adding_prescription'] or memory.get('pending_action')):
        reset_user_memory(user_id)
        return ChatResponse(response="❌ Operation cancelled.", suggestions=["Add patient", "Add prescription", "View patients"])
    
    # ============ RESTORE INTERRUPTED ADDITION ============
    if memory.get('pending_interrupt_restore'):
        memory['mode'] = memory.get('interrupted_mode')
        memory['current_step'] = memory.get('interrupted_step')
        memory['collected_data'] = memory.get('interrupted_data', {}).copy()
        if memory.get('interrupted_pending_action'):
            memory['pending_action'] = memory.get('interrupted_pending_action')
        if memory.get('interrupted_update_prescription'):
            memory['pending_update_prescription'] = memory.get('interrupted_update_prescription')
        if memory.get('interrupted_update_prescription_field'):
            memory['update_prescription_field'] = memory.get('interrupted_update_prescription_field')
        memory['pending_interrupt_restore'] = False
        memory['interrupted_mode'] = None
        memory['interrupted_step'] = None
        memory['interrupted_data'] = None
        memory['interrupted_pending_action'] = None
        memory['interrupted_pending_data'] = None
        memory['interrupted_update_prescription'] = None
        memory['interrupted_update_prescription_field'] = None

    # ============ RESTORE MODE ============
    if was_adding_patient or was_adding_prescription:
        memory['mode'] = saved_mode
        memory['current_step'] = saved_step
        memory['collected_data'] = saved_data

    # ============ DEFAULT ============
    patient_count = db.query(Patient).filter(Patient.is_deleted == False).count()
    llm_status = " (LLM enabled)" if get_llm_status()["llm_available"] else ""
    response = f"I can help with patient management{llm_status}. Try:\n• 'Add a patient named Rithanya Sri'\n• 'Add a prescription for John'\n• 'Show my patients'\n• 'Update patient named John'\n• 'Find patient named Shree'\n• 'Delete patient named John'\n• 'view prescription'\n• 'Help'\n\nYou have {patient_count} patients."
    suggestions = ["Add patient", "Show patients", "Help", "Statistics"]
    return ChatResponse(response=response, suggestions=suggestions)