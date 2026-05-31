"""
Helper functions for chat - Extracted from chat_routes.py
Contains all helper functions and dynamic extraction logic
"""

import re
from datetime import datetime, date
from typing import Optional, List, Dict, Any
from sqlalchemy.orm import Session
from sqlalchemy import text

from app.models.patient import Patient
from app.models.prescription import Prescription


# ============ CONSTANTS ============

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


# ============ CORE HELPER FUNCTIONS ============

def calculate_age(born) -> Optional[int]:
    """
    Calculate age from date of birth
    Accepts: date object, string in various formats
    """
    from datetime import date
    
    today = date.today()
    born_date = None
    
    # If already a date object
    if isinstance(born, date):
        born_date = born
    
    # If string
    elif isinstance(born, str):
        # Try to convert string to date
        born_date = extract_dob_from_text(born)
    
    # If None or invalid
    if not born_date:
        return None
    
    # Calculate age
    try:
        age = today.year - born_date.year - ((today.month, today.day) < (born_date.month, born_date.day))
        return age
    except:
        return None


def capitalize_name(name: str) -> str:
    """Capitalize name properly"""
    if not name:
        return ""
    return " ".join([part.capitalize() for part in name.strip().split()])


def extract_dob_from_text(text: str) -> Optional[date]:
    """Extract date of birth from text - returns date object"""
    if not text:
        return None
    
    text = str(text).strip()
    months_map = {
        'jan':1,'january':1,'feb':2,'february':2,'mar':3,'march':3,'apr':4,'april':4,
        'may':5,'jun':6,'june':6,'jul':7,'july':7,'aug':8,'august':8,'sep':9,'september':9,
        'oct':10,'october':10,'nov':11,'november':11,'dec':12,'december':12
    }
    
    # Pattern 1: 15 May 1990 or 8 may 1994
    dob_match = re.search(r'(\d{1,2})(?:st|nd|rd|th)?\s+(january|february|march|april|may|june|july|august|september|october|november|december|jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)\s+(\d{4})', text, re.IGNORECASE)
    if dob_match:
        day, month_str, year = int(dob_match.group(1)), dob_match.group(2).lower(), int(dob_match.group(3))
        month = months_map.get(month_str, 1)
        try:
            return date(year, month, day)
        except ValueError:
            pass
    
    # Pattern 2: 08/05/1994 or 15/05/1990
    dob_slash_match = re.search(r'(\d{1,2})[/-](\d{1,2})[/-](\d{4})', text)
    if dob_slash_match:
        day, month, year = int(dob_slash_match.group(1)), int(dob_slash_match.group(2)), int(dob_slash_match.group(3))
        if 1 <= month <= 12 and 1 <= day <= 31:
            try:
                return date(year, month, day)
            except ValueError:
                pass
    
    # Pattern 3: 1994-05-08 (ISO format)
    iso_match = re.search(r'(\d{4})-(\d{1,2})-(\d{1,2})', text)
    if iso_match:
        year, month, day = int(iso_match.group(1)), int(iso_match.group(2)), int(iso_match.group(3))
        try:
            return date(year, month, day)
        except ValueError:
            pass
    
    return None


def get_field_suggestions(field_name: str) -> List[str]:
    """Get suggestions for a field"""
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


# ============ FORMATTING FUNCTIONS ============

def format_patient_display(p: Patient) -> str:
    """Format patient for display"""
    emergency = f" | Emergency: {p.emergency_contact}" if p.emergency_contact else ""
    return f"• {p.first_name} {p.last_name} | Age: {p.age or '?'} | Gender: {p.gender or '?'} | Mobile: {p.mobile_number or 'N/A'}{emergency}"


def format_patient_list_for_selection(patients: List[Patient]) -> str:
    """Format patient list for user selection"""
    lines = []
    for i, p in enumerate(patients, 1):
        lines.append(f"{i}. {p.first_name} {p.last_name} | Age: {p.age or '?'} | Mobile: {p.mobile_number or 'N/A'}")
    return "\n".join(lines)


def format_prescription_display(p) -> str:
    """Format prescription for display"""
    return f"• {p.drug_name} | Dosage: {p.dosage or 'N/A'} | Duration: {p.duration or 'N/A'} | Method: {p.method or 'N/A'}"


# ============ DATABASE HELPER FUNCTIONS (FIXED - Using Raw SQL) ============

def find_patient_by_name(db: Session, first_name: str, last_name: str = "") -> Optional[Patient]:
    """Find patient by name using raw SQL (bypass ORM issues)"""
    search_first = f"%{first_name.strip().lower()}%"
    
    if last_name:
        search_last = f"%{last_name.strip().lower()}%"
        result = db.execute(
            text("""
                SELECT id, first_name, last_name, age, mobile_number, gender, address, emergency_contact, dob, is_deleted
                FROM patients 
                WHERE LOWER(first_name) LIKE :first 
                AND LOWER(last_name) LIKE :last
                AND is_deleted = false
                LIMIT 1
            """),
            {"first": search_first, "last": search_last}
        )
    else:
        result = db.execute(
            text("""
                SELECT id, first_name, last_name, age, mobile_number, gender, address, emergency_contact, dob, is_deleted
                FROM patients 
                WHERE (LOWER(first_name) LIKE :search OR LOWER(last_name) LIKE :search)
                AND is_deleted = false
                LIMIT 1
            """),
            {"search": search_first}
        )
    
    row = result.fetchone()
    if row:
        patient = Patient()
        patient.id = row[0]
        patient.first_name = row[1]
        patient.last_name = row[2]
        patient.age = row[3]
        patient.mobile_number = row[4]
        patient.gender = row[5]
        patient.address = row[6]
        patient.emergency_contact = row[7]
        patient.dob = row[8]
        patient.is_deleted = row[9]
        return patient
    
    return None

def find_patients_by_name_partial(db: Session, name: str) -> List[Patient]:
    """Find all patients matching a name using raw SQL (bypass ORM issues)"""
    if not name:
        return []
    
    name = name.strip().lower()
    name_parts = name.split()
    
    # If multiple words (first and last name), try exact match on both fields first
    if len(name_parts) >= 2:
        first_name = name_parts[0]
        last_name = " ".join(name_parts[1:])
        
        result = db.execute(
            text("""
                SELECT id, first_name, last_name, age, mobile_number, gender, address, emergency_contact, dob, is_deleted
                FROM patients 
                WHERE LOWER(first_name) = :first 
                AND LOWER(last_name) = :last
                AND is_deleted = false
            """),
            {"first": first_name, "last": last_name}
        )
        
        row = result.fetchone()
        if row:
            patient = Patient()
            patient.id = row[0]
            patient.first_name = row[1]
            patient.last_name = row[2]
            patient.age = row[3]
            patient.mobile_number = row[4]
            patient.gender = row[5]
            patient.address = row[6]
            patient.emergency_contact = row[7]
            patient.dob = row[8]
            patient.is_deleted = row[9]
            return [patient]
    
    # Fallback to partial search (original behavior)
    search_pattern = f"%{name}%"
    result = db.execute(
        text("""
            SELECT id, first_name, last_name, age, mobile_number, gender, address, emergency_contact, dob, is_deleted
            FROM patients 
            WHERE (LOWER(first_name) LIKE :search OR LOWER(last_name) LIKE :search)
            AND is_deleted = false
        """),
        {"search": search_pattern}
    )
    
    patients = []
    for row in result.fetchall():
        patient = Patient()
        patient.id = row[0]
        patient.first_name = row[1]
        patient.last_name = row[2]
        patient.age = row[3]
        patient.mobile_number = row[4]
        patient.gender = row[5]
        patient.address = row[6]
        patient.emergency_contact = row[7]
        patient.dob = row[8]
        patient.is_deleted = row[9]
        patients.append(patient)
    
    return patients

def delete_patient_and_prescriptions(db: Session, patient: Patient) -> None:
    """Soft delete patient and their prescriptions using raw SQL"""
    now = datetime.utcnow()
    
    # Soft delete prescriptions
    db.execute(
        text("UPDATE prescriptions SET is_deleted = true, deleted_at = :now WHERE patient_id = :patient_id"),
        {"now": now, "patient_id": patient.id}
    )
    
    # Soft delete patient
    db.execute(
        text("UPDATE patients SET is_deleted = true, deleted_at = :now WHERE id = :patient_id"),
        {"now": now, "patient_id": patient.id}
    )
    
    db.commit()


# ============ DYNAMIC EXTRACTION FUNCTIONS ============

def extract_patient_details_from_text(message: str) -> Dict[str, Any]:
    """Extract patient details from natural language - DYNAMIC EXTRACTION"""
    message_lower = message.lower()
    details = {}
    
    # Extract name (first and last together)
    name_match = re.search(r'(?:name|called|patient)\s+(?:is\s+)?([A-Za-z]+)\s+([A-Za-z]+)', message, re.IGNORECASE)
    if name_match:
        details['first_name'] = name_match.group(1).capitalize()
        details['last_name'] = name_match.group(2).capitalize()
    
    # Extract single name (if only one name provided)
    single_name_match = re.search(r'add patient\s+([A-Za-z]+)$', message_lower)
    if single_name_match and 'first_name' not in details:
        details['first_name'] = single_name_match.group(1).capitalize()
    
    # Extract "name is X" pattern
    name_is_match = re.search(r'name is\s+([A-Za-z]+)(?:\s+([A-Za-z]+))?', message_lower)
    if name_is_match and 'first_name' not in details:
        details['first_name'] = name_is_match.group(1).capitalize()
        if name_is_match.group(2):
            details['last_name'] = name_is_match.group(2).capitalize()
    
    # Extract age
    age_match = re.search(r'age\s+(\d+)', message_lower)
    if age_match:
        details['age'] = int(age_match.group(1))
    
    # Extract DOB - returns date object
    dob_match = re.search(r'(\d{1,2})[-/](\d{1,2})[-/](\d{4})', message)
    if dob_match:
        day, month, year = int(dob_match.group(1)), int(dob_match.group(2)), int(dob_match.group(3))
        try:
            details['dob'] = date(year, month, day)
            if 'age' not in details:
                details['age'] = calculate_age(details['dob'])
        except:
            pass
    
    # Extract DOB from text format
    dob_text_match = re.search(r'(\d{1,2})\s+(january|february|march|april|may|june|july|august|september|october|november|december|jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)\s+(\d{4})', message, re.IGNORECASE)
    if dob_text_match:
        day = int(dob_text_match.group(1))
        month_str = dob_text_match.group(2).lower()
        year = int(dob_text_match.group(3))
        months_map = {'jan':1,'january':1,'feb':2,'february':2,'mar':3,'march':3,'apr':4,'april':4,'may':5,'jun':6,'june':6,'jul':7,'july':7,'aug':8,'august':8,'sep':9,'september':9,'oct':10,'october':10,'nov':11,'november':11,'dec':12,'december':12}
        try:
            details['dob'] = date(year, months_map.get(month_str, 1), day)
            if 'age' not in details:
                details['age'] = calculate_age(details['dob'])
        except:
            pass
    
    # Extract gender
    if 'male' in message_lower:
        details['gender'] = 'Male'
    elif 'female' in message_lower:
        details['gender'] = 'Female'
    elif 'other' in message_lower:
        details['gender'] = 'Other'
    
    # Extract mobile
    mobile_match = re.search(r'mobile\s+(\d{10})', message_lower)
    if mobile_match:
        details['mobile'] = mobile_match.group(1)
    
    # Extract phone as mobile
    phone_match = re.search(r'phone\s+(\d{10})', message_lower)
    if phone_match:
        details['mobile'] = phone_match.group(1)
    
    # Extract address
    address_match = re.search(r'address\s+(?:is\s+)?([A-Za-z0-9\s,]+?)(?:$|\.| and| with)', message, re.IGNORECASE)
    if address_match:
        details['address'] = address_match.group(1).strip().title()
    
    # Extract emergency contact
    emergency_match = re.search(r'emergency\s+(\d{10})', message_lower)
    if emergency_match:
        details['emergency_contact'] = emergency_match.group(1)
    
    return details


def extract_prescription_details_from_text(message: str) -> Dict[str, Any]:
    """Extract prescription details from natural language"""
    message_lower = message.lower()
    details = {}
    
    # Extract patient name
    patient_match = re.search(r'(?:for|of)\s+([A-Za-z]+(?:\s+[A-Za-z]+)?)', message, re.IGNORECASE)
    if patient_match:
        details['patient_name'] = patient_match.group(1).strip()
    
    # Extract medicine name
    medicine_match = re.search(r'(?:prescribe|give|add)\s+([A-Za-z]+)', message_lower)
    if medicine_match:
        details['medicine_name'] = medicine_match.group(1).capitalize()
    
    # Extract dosage
    dosage_match = re.search(r'(\d+(?:\.\d+)?)\s*(mg|ml|g|mcg)', message_lower)
    if dosage_match:
        details['dosage'] = dosage_match.group(1) + dosage_match.group(2)
    
    # Extract duration
    duration_match = re.search(r'(\d+)\s*(days?|weeks?|months?)', message_lower)
    if duration_match:
        details['duration'] = duration_match.group(0)
    
    # Extract quantity
    quantity_match = re.search(r'(\d+)\s*(tablets?|capsules?|pills?)', message_lower)
    if quantity_match:
        details['quantity'] = quantity_match.group(1)
    
    # Extract method
    if 'oral' in message_lower or 'orally' in message_lower:
        details['method'] = 'Oral'
    elif 'topical' in message_lower:
        details['method'] = 'Topical'
    elif 'intravenous' in message_lower or 'iv' in message_lower:
        details['method'] = 'Intravenous'
    
    # Extract unit
    if 'tablet' in message_lower:
        details['unit'] = 'Tablet'
    elif 'capsule' in message_lower:
        details['unit'] = 'Capsule'
    elif 'ml' in message_lower:
        details['unit'] = 'ml'
    elif 'mg' in message_lower:
        details['unit'] = 'mg'
    
    return details


def extract_update_intent(message: str) -> Dict[str, Any]:
    """Extract what the user wants to update"""
    message_lower = message.lower()
    
    # Check for field + value pattern
    field_value_match = re.match(r'(age|gender|mobile|address|dob|dosage|duration|method|quantity|unit)\s+(.+)', message_lower)
    if field_value_match:
        return {
            'field': field_value_match.group(1),
            'value': field_value_match.group(2).strip(),
            'has_value': True
        }
    
    # Check for "update X to Y" pattern
    update_to_match = re.search(r'update\s+(\w+)\s+to\s+(.+)', message_lower)
    if update_to_match:
        return {
            'field': update_to_match.group(1),
            'value': update_to_match.group(2).strip(),
            'has_value': True
        }
    
    # Check for just field name
    if message_lower in ['age', 'gender', 'mobile', 'address', 'dob', 'dosage', 'duration', 'method', 'quantity', 'unit']:
        return {
            'field': message_lower,
            'value': None,
            'has_value': False
        }
    
    return {}


def is_reset_command(message: str) -> bool:
    """Check if user wants to reset/clear everything"""
    reset_phrases = [
        'clear all', 'remove all data', 'start again', 'reset all', 
        'clear everything', 'start fresh', 'delete all', 'reset everything',
        'clear data', 'remove everything'
    ]
    return any(phrase in message.lower() for phrase in reset_phrases)


def get_empty_memory():
    """Return empty memory structure"""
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