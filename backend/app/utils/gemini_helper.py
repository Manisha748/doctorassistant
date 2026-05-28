import os
import json
import re
import requests
from dotenv import load_dotenv
from typing import Optional, Dict, Any

load_dotenv()

# ============ LLM Configuration ============
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY")


def extract_intent_and_entities(user_message: str) -> Dict[str, Any]:
    """Extract intent using LLM first, then fallback to pattern matching"""
    
    if OPENROUTER_API_KEY:
        try:
            result = extract_with_llm(user_message)
            if result and result.get("intent") != "unknown":
                print(f"✅ LLM detected intent: {result.get('intent')}")
                return result
        except Exception as e:
            print(f"LLM error: {e}, falling back to pattern matching")
    
    return pattern_matching_extraction(user_message)


def extract_with_llm(user_message: str) -> Optional[Dict[str, Any]]:
    """Use LLM for natural language understanding"""
    
    url = "https://openrouter.ai/api/v1/chat/completions"
    headers = {
        "Authorization": f"Bearer {OPENROUTER_API_KEY}",
        "Content-Type": "application/json"
    }
    
    system_prompt = """You are a medical assistant. Extract intent and entities from user messages.

INTENTS:
- add_patient: User wants to ADD a new patient
- update_patient: User wants to UPDATE an existing patient (age, mobile, gender, address, dob)
- update_patient_ask: User said "update X" but didn't specify what to update
- delete_patient: User wants to DELETE a patient
- view_patients: User wants to SEE all patients
- add_prescription: User wants to ADD medicine to a patient
- update_prescription: User wants to UPDATE an existing PRESCRIPTION (dosage, duration, method, quantity, unit)
- view_prescriptions: User wants to SEE medicines for a patient
- search: User wants to FIND a patient by name
- statistics: User wants COUNT of patients
- greeting: User says hello, hi
- thanks: User says thank you
- goodbye: User says bye
- small_talk: User asks how are you
- help: User needs help

VALID UPDATE FIELDS FOR PATIENT:
- age, mobile, gender, address, dob

VALID UPDATE FIELDS FOR PRESCRIPTION:
- dosage, duration, method, quantity, unit

CRITICAL RULES:
- "update [name] prescription" or "update prescription of [name]" → update_prescription
- "update [name] [field] to [value]" → update_patient (e.g., "update suresh age to 35")
- "update [name] [field] [value]" without "to" → update_patient
- Just "update [name]" without field → update_patient_ask
- "update [medicine] dosage to [value]" → update_prescription

Return ONLY JSON. No other text.

JSON FORMAT:
{
    "intent": "intent_name",
    "patient_first_name": "",
    "patient_last_name": "",
    "update_field": "",
    "new_value": null,
    "medicine_name": "",
    "search_term": ""
}

EXAMPLES:

# UPDATE PATIENT - Combined inputs
"update suresh age to 35" -> {"intent":"update_patient","patient_first_name":"Suresh","update_field":"age","new_value":35}
"update suresh mobile to 9876543210" -> {"intent":"update_patient","patient_first_name":"Suresh","update_field":"mobile","new_value":"9876543210"}
"update suresh gender to male" -> {"intent":"update_patient","patient_first_name":"Suresh","update_field":"gender","new_value":"Male"}
"update suresh address to chennai" -> {"intent":"update_patient","patient_first_name":"Suresh","update_field":"address","new_value":"chennai"}
"update suresh dob to 15 May 1990" -> {"intent":"update_patient","patient_first_name":"Suresh","update_field":"dob","new_value":"15 May 1990"}

# UPDATE PATIENT ASK
"update suresh" -> {"intent":"update_patient_ask","patient_first_name":"Suresh"}
"update patient named suresh" -> {"intent":"update_patient_ask","patient_first_name":"Suresh"}

# UPDATE PRESCRIPTION
"update suresh prescription" -> {"intent":"update_prescription","patient_first_name":"Suresh"}
"update paracetamol dosage to 650mg" -> {"intent":"update_prescription","medicine_name":"paracetamol","update_field":"dosage","new_value":"650mg"}

# ADD PATIENT
"Add a patient named Rithanya Sri" -> {"intent":"add_patient","patient_first_name":"Rithanya","patient_last_name":"Sri"}

# ADD PRESCRIPTION
"Add a prescription for John" -> {"intent":"add_prescription","patient_first_name":"John"}

# VIEW
"Show my patients" -> {"intent":"view_patients"}
"Show medicines for John" -> {"intent":"view_prescriptions","patient_first_name":"John"}
"view prescription" -> {"intent":"view_prescriptions"}

# OTHER
"Statistics" -> {"intent":"statistics"}
"Delete patient named John" -> {"intent":"delete_patient","patient_first_name":"John"}
"Find patient named Shree" -> {"intent":"search","search_term":"Shree"}
"Hello" -> {"intent":"greeting"}"""
   
    payload = {
        "model": "openai/gpt-oss-120b:free",
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_message}
        ],
        "temperature": 0.1,
        "max_tokens": 300
    }
    
    try:
        response = requests.post(url, headers=headers, json=payload, timeout=10)
        
        if response.status_code == 200:
            data = response.json()
            result_text = data['choices'][0]['message']['content'].strip()
            
            if '```json' in result_text:
                result_text = result_text.split('```json')[1].split('```')[0]
            elif '```' in result_text:
                result_text = result_text.split('```')[1].split('```')[0]
            
            json_match = re.search(r'\{.*\}', result_text, re.DOTALL)
            if json_match:
                result_text = json_match.group()
            
            result = json.loads(result_text)
            
            defaults = {
                "intent": "unknown", "patient_first_name": "", "patient_last_name": "",
                "update_field": "", "new_value": None, "medicine_name": "",
                "search_term": ""
            }
            for key, value in defaults.items():
                if key not in result:
                    result[key] = value
            
            return result
        else:
            print(f"LLM API error: {response.status_code}")
            return None
            
    except Exception as e:
        print(f"LLM error: {e}")
        return None


def pattern_matching_extraction(user_message: str) -> Dict[str, Any]:
    """Fallback pattern matching for ALL scenarios"""
    message = user_message.lower().strip()
    
    result = {
        "intent": "unknown",
        "patient_first_name": "",
        "patient_last_name": "",
        "update_field": "",
        "new_value": None,
        "medicine_name": "",
        "search_term": ""
    }
    
    # ============ GREETINGS & BASIC ============
    if any(g in message for g in ['hello', 'hi', 'hey', 'good morning']):
        result["intent"] = "greeting"
        return result
    
    if any(t in message for t in ['thanks', 'thank you']):
        result["intent"] = "thanks"
        return result
    
    if any(g in message for g in ['bye', 'goodbye', 'see you']):
        result["intent"] = "goodbye"
        return result
    
    if any(s in message for s in ['how are you', 'what can you do']):
        result["intent"] = "small_talk"
        return result
    
    if 'help' in message:
        result["intent"] = "help"
        return result
    
    if any(s in message for s in ['statistics', 'stats']):
        result["intent"] = "statistics"
        return result
    
    # ============ VIEW PATIENTS ============
    if any(p in message for p in ['show patients', 'view patients', 'my patients', 'list patients', 'view my patient', 'show my patient', 'view patient', 'list patient']):
        result["intent"] = "view_patients"
        return result
    
    # ============ VIEW PRESCRIPTIONS (FIXED with aliases) ============
    medicines_for = re.search(r'show medicines for\s+([a-z]+)', message)
    if medicines_for:
        result["intent"] = "view_prescriptions"
        result["patient_first_name"] = medicines_for.group(1).capitalize()
        return result
    
    # FIX: Add all aliases for view prescription
    if any(p in message for p in ['view prescription', 'view prescriptions', 'show prescription', 'show prescriptions', 'list prescriptions', 'all prescriptions']):
        result["intent"] = "view_prescriptions"
        # Try to extract patient name if present (e.g., "view prescription for john")
        patient_match = re.search(r'(?:for|of)\s+([a-z]+)', message)
        if patient_match:
            result["patient_first_name"] = patient_match.group(1).capitalize()
        return result
    
    # ============ UPDATE PATIENT - Combined inputs ============
    # Age update
    age_match = re.search(r'update\s+([a-z]+)\s+age\s+(?:to\s+)?(\d+)', message)
    if age_match:
        result["intent"] = "update_patient"
        result["patient_first_name"] = age_match.group(1).capitalize()
        result["update_field"] = "age"
        result["new_value"] = int(age_match.group(2))
        return result
    
    # Mobile update
    mobile_match = re.search(r'update\s+([a-z]+)\s+mobile\s+(?:to\s+)?(\d{10})', message)
    if mobile_match:
        result["intent"] = "update_patient"
        result["patient_first_name"] = mobile_match.group(1).capitalize()
        result["update_field"] = "mobile"
        result["new_value"] = mobile_match.group(2)
        return result
    
    # Gender update
    gender_match = re.search(r'update\s+([a-z]+)\s+gender\s+(?:to\s+)?(male|female|other)', message)
    if gender_match:
        result["intent"] = "update_patient"
        result["patient_first_name"] = gender_match.group(1).capitalize()
        result["update_field"] = "gender"
        result["new_value"] = gender_match.group(2).capitalize()
        return result
    
    # Address update
    address_match = re.search(r'update\s+([a-z]+)\s+address\s+(?:to\s+)?(.+?)(?:$|\.|!|\?)', message)
    if address_match:
        result["intent"] = "update_patient"
        result["patient_first_name"] = address_match.group(1).capitalize()
        result["update_field"] = "address"
        result["new_value"] = address_match.group(2).strip()
        return result
    
    # DOB update
    dob_match = re.search(r'update\s+([a-z]+)\s+dob\s+(?:to\s+)?(.+?)(?:$|\.|!|\?)', message)
    if dob_match:
        result["intent"] = "update_patient"
        result["patient_first_name"] = dob_match.group(1).capitalize()
        result["update_field"] = "dob"
        result["new_value"] = dob_match.group(2).strip()
        return result
    
    # ============ UPDATE PATIENT ASK ============
    update_named = re.search(r'update patient named\s+([a-z]+)', message)
    if update_named:
        result["intent"] = "update_patient_ask"
        result["patient_first_name"] = update_named.group(1).capitalize()
        return result
    
    update_patient = re.search(r'update patient\s+([a-z]+)', message)
    if update_patient:
        result["intent"] = "update_patient_ask"
        result["patient_first_name"] = update_patient.group(1).capitalize()
        return result
    
    just_update = re.search(r'^update\s+([a-z]+)$', message)
    if just_update:
        result["intent"] = "update_patient_ask"
        result["patient_first_name"] = just_update.group(1).capitalize()
        return result
    
    i_want_to_update = re.search(r'(?:i would like to|i want to|i need to)\s+update\s+([a-z]+)', message)
    if i_want_to_update:
        result["intent"] = "update_patient_ask"
        result["patient_first_name"] = i_want_to_update.group(1).capitalize()
        return result
    
    # ============ ADD PATIENT ============
    add_named = re.search(r'add (?:a )?patient named\s+([a-z]+)(?:\s+([a-z]+))?', message)
    if add_named:
        result["intent"] = "add_patient"
        result["patient_first_name"] = add_named.group(1).capitalize()
        if add_named.group(2):
            result["patient_last_name"] = add_named.group(2).capitalize()
        return result
    
    add_patient = re.search(r'add patient\s+(?:named\s+)?([a-z]+)(?:\s+([a-z]+))?', message)
    if add_patient:
        result["intent"] = "add_patient"
        result["patient_first_name"] = add_patient.group(1).capitalize()
        if add_patient.group(2):
            result["patient_last_name"] = add_patient.group(2).capitalize()
        return result
    
    if 'add patient' in message or 'new patient' in message:
        result["intent"] = "add_patient"
        return result
    
    # ============ ADD PRESCRIPTION ============
    add_prescription_named = re.search(r'add (?:a )?prescription for\s+([a-z]+)(?:\s+([a-z]+))?', message)
    if add_prescription_named:
        result["intent"] = "add_prescription"
        result["patient_first_name"] = add_prescription_named.group(1).capitalize()
        if add_prescription_named.group(2):
            result["patient_last_name"] = add_prescription_named.group(2).capitalize()
        return result
    
    give_match = re.search(r'give\s+([a-z]+)\s+to\s+([a-z]+)', message)
    if give_match:
        result["intent"] = "add_prescription"
        result["medicine_name"] = give_match.group(1).capitalize()
        result["patient_first_name"] = give_match.group(2).capitalize()
        return result
    
    if any(p in message for p in ['add prescription', 'prescribe']):
        result["intent"] = "add_prescription"
        return result
    
    # ============ UPDATE PRESCRIPTION ============
    update_prescription_of = re.search(r'update (?:the )?prescription (?:of|for)\s+([a-z]+)', message)
    if update_prescription_of:
        result["intent"] = "update_prescription"
        result["patient_first_name"] = update_prescription_of.group(1).capitalize()
        return result
    
    update_suresh_prescription = re.search(r'update\s+([a-z]+)\'s\s+prescription', message)
    if update_suresh_prescription:
        result["intent"] = "update_prescription"
        result["patient_first_name"] = update_suresh_prescription.group(1).capitalize()
        return result
    
    update_medicine = re.search(r'update\s+([a-z]+)\s+(dosage|duration|method|quantity)\s+(?:to\s+)?(.+?)(?:$|\.|!|\?)', message)
    if update_medicine:
        result["intent"] = "update_prescription"
        result["medicine_name"] = update_medicine.group(1).capitalize()
        result["update_field"] = update_medicine.group(2)
        result["new_value"] = update_medicine.group(3).strip()
        return result
    
    # ============ DELETE PATIENT ============
    delete_named = re.search(r'delete patient named\s+([a-z]+)(?:\s+([a-z]+))?', message)
    if delete_named:
        result["intent"] = "delete_patient"
        result["patient_first_name"] = delete_named.group(1).capitalize()
        if delete_named.group(2):
            result["patient_last_name"] = delete_named.group(2).capitalize()
        return result
    
    delete_patient = re.search(r'delete patient\s+([a-z]+)(?:\s+([a-z]+))?', message)
    if delete_patient:
        result["intent"] = "delete_patient"
        result["patient_first_name"] = delete_patient.group(1).capitalize()
        if delete_patient.group(2):
            result["patient_last_name"] = delete_patient.group(2).capitalize()
        return result
    
    delete_simple = re.search(r'^delete\s+([a-z]+)(?:\s+([a-z]+))?$', message)
    if delete_simple:
        result["intent"] = "delete_patient"
        result["patient_first_name"] = delete_simple.group(1).capitalize()
        if delete_simple.group(2):
            result["patient_last_name"] = delete_simple.group(2).capitalize()
        return result
    
    # ============ SEARCH PATIENT ============
    find_named = re.search(r'find patient named\s+([a-z]+)', message)
    if find_named:
        result["intent"] = "search"
        result["search_term"] = find_named.group(1).capitalize()
        return result
    
    find_patient = re.search(r'find patient\s+([a-z]+)', message)
    if find_patient:
        result["intent"] = "search"
        result["search_term"] = find_patient.group(1).capitalize()
        return result
    
    simple_find = re.search(r'^(?:find|search)\s+([a-z]+)$', message)
    if simple_find:
        result["intent"] = "search"
        result["search_term"] = simple_find.group(1).capitalize()
        return result
    
    return result


def get_llm_status() -> Dict[str, Any]:
    return {
        "llm_available": bool(OPENROUTER_API_KEY),
        "llm_provider": "OpenRouter" if OPENROUTER_API_KEY else "None",
        "fallback_enabled": True
    }