"""
LLM-powered intent resolution with interruption support
"""

import json
import requests
import os
import re
from typing import Dict, Any

OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY")

# Synonyms for different actions
ACTION_SYNONYMS = {
    'cancel': ['cancel', 'stop', 'abort', 'nevermind', 'never mind', 'forget it', 'discard', 'quit', 'exit', 'go back'],
    'pause': ['pause', 'hold', 'wait', 'later', 'suspend', 'freeze'],
    'resume': ['resume', 'continue', 'go on', 'proceed', 'restart', 'unpause'],
    'add': ['add', 'create', 'new', 'register', 'insert'],
    'update': ['update', 'modify', 'edit', 'change', 'correct', 'fix', 'alter', 'adjust'],
    'delete': ['delete', 'remove', 'erase', 'destroy', 'discard', 'eliminate', 'clear', 'drop'],
    'view': ['view', 'show', 'display', 'list', 'get', 'see'],
    'search': ['search', 'find', 'lookup', 'locate']
}


def detect_interruption(message: str, current_mode: str = None) -> Dict[str, Any]:
    """
    Detect if user wants to cancel, pause, or resume
    """
    message_lower = message.lower().strip()
    
    for synonym in ACTION_SYNONYMS['cancel']:
        if synonym in message_lower:
            return {'action': 'cancel', 'message': "✅ Operation cancelled. How can I help you?"}
    
    for synonym in ACTION_SYNONYMS['pause']:
        if synonym in message_lower:
            return {'action': 'pause', 'message': "⏸️ Operation paused. Say 'resume' to continue or 'cancel' to stop."}
    
    for synonym in ACTION_SYNONYMS['resume']:
        if synonym in message_lower:
            if current_mode:
                return {'action': 'resume', 'message': f"▶️ Resuming {current_mode}. Let's continue."}
            else:
                return {'action': 'no_interruption', 'message': None}
    
    if message_lower in ['back', 'menu', 'main menu', 'home']:
        return {'action': 'back', 'message': "🏠 Returning to main menu."}
    
    return {'action': 'no_interruption', 'message': None}


def pattern_match_intent(message: str) -> Dict[str, Any]:
    """
    Pattern matching fallback when LLM fails
    """
    message_lower = message.lower().strip()
    
    # Default response
    result = {
        "intent": "unknown",
        "patient_first_name": "",
        "patient_last_name": "",
        "patient_name": "",
        "age": None,
        "dob": None,
        "gender": "",
        "mobile": "",
        "address": "",
        "emergency_contact": "",
        "update_field": "",
        "new_value": None,
        "medicine_name": "",
        "drug_name": "",
        "dosage": "",
        "duration": "",
        "method": "",
        "quantity": "",
        "instructions": "",
        "search_term": "",
        "should_interrupt": False
    }
    
    # ============ DELETE INTENT ============
    for synonym in ACTION_SYNONYMS['delete']:
        if synonym in message_lower:
            # Extract patient name after delete command
            delete_match = re.search(r'(?:delete|remove|erase|destroy|discard|eliminate|clear|drop)\s+(?:patient\s+)?([a-zA-Z]+(?:\s+[a-zA-Z]+)?)', message_lower)
            if delete_match:
                patient_name = delete_match.group(1).strip()
                result["intent"] = "delete_patient"
                result["patient_name"] = patient_name
                result["patient_first_name"] = patient_name.split()[0] if patient_name else ""
                result["patient_last_name"] = patient_name.split()[1] if len(patient_name.split()) > 1 else ""
                return result
            
    # ============ UPDATE INTENT ============
    for synonym in ACTION_SYNONYMS['update']:
        if synonym in message_lower:
            # Pattern: "update Dikshitha Patel mobile to 9876543333"
            # Using message_lower for case-insensitive matching
            update_match = re.search(r'(?:update|modify|edit|change|correct|fix|alter|adjust)\s+([a-z]+(?:\s+[a-z]+)?)\s+(\w+)\s+to\s+(.+)', message_lower)
            if update_match:
                patient_name = update_match.group(1).strip().title()  # Capitalize name properly
                field = update_match.group(2).strip()
                new_value = update_match.group(3).strip()
                
                result["intent"] = "update_patient"
                result["patient_name"] = patient_name
                # Split into first and last name
                name_parts = patient_name.split()
                result["patient_first_name"] = name_parts[0] if name_parts else ""
                result["patient_last_name"] = name_parts[1] if len(name_parts) > 1 else ""
                result["update_field"] = field
                result["new_value"] = new_value
                return result
            
            # Pattern: "update Dikshitha Patel's mobile to 9876543333"
            possessive_match = re.search(r'update\s+([a-z]+(?:\s+[a-z]+)?)\'s\s+(\w+)\s+to\s+(.+)', message_lower)
            if possessive_match:
                patient_name = possessive_match.group(1).strip().title()
                field = possessive_match.group(2).strip()
                new_value = possessive_match.group(3).strip()
                
                result["intent"] = "update_patient"
                result["patient_name"] = patient_name
                name_parts = patient_name.split()
                result["patient_first_name"] = name_parts[0] if name_parts else ""
                result["patient_last_name"] = name_parts[1] if len(name_parts) > 1 else ""
                result["update_field"] = field
                result["new_value"] = new_value
                return result
    
    # ============ SEARCH INTENT ============
    for synonym in ACTION_SYNONYMS['search']:
        if synonym in message_lower:
            search_match = re.search(r'(?:search|find|lookup|locate|get)\s+(?:patient\s+)?([a-zA-Z]+(?:\s+[a-zA-Z]+)?)', message_lower)
            if search_match:
                search_term = search_match.group(1).strip()
                result["intent"] = "search"
                result["search_term"] = search_term
                return result
    
    # ============ VIEW PATIENTS INTENT ============
    if any(phrase in message_lower for phrase in ['show patients', 'view patients', 'my patients', 'list patients', 'all patients']):
        result["intent"] = "view_patients"
        return result
    
    # ============ VIEW PRESCRIPTIONS INTENT ============
    if any(phrase in message_lower for phrase in ['view prescriptions', 'show prescriptions', 'list prescriptions', 'all prescriptions', 'view prescription']):
        # Check if there's a patient name after 'for'
        for_match = re.search(r'(?:for|of)\s+([a-zA-Z]+(?:\s+[a-zA-Z]+)?)', message_lower)
        if for_match:
            result["intent"] = "view_prescriptions"
            result["patient_name"] = for_match.group(1).strip()
        else:
            result["intent"] = "view_prescriptions"
        return result
    
    # ============ STATISTICS INTENT ============
    if 'statistics' in message_lower or 'stats' in message_lower:
        result["intent"] = "statistics"
        return result
    
    # ============ HELP INTENT ============
    if message_lower in ['help', '?', 'what can you do', 'commands']:
        result["intent"] = "help"
        return result
    
    # ============ ADD PATIENT INTENT ============
    if any(phrase in message_lower for phrase in ['add patient', 'create patient', 'new patient']):
        result["intent"] = "add_patient"
        
        # Extract name - pattern: "add patient FirstName LastName"
        name_match = re.search(r'add\s+patient\s+([A-Za-z]+)\s+([A-Za-z]+)', message_lower)
        if name_match:
            result["patient_first_name"] = name_match.group(1).capitalize()
            result["patient_last_name"] = name_match.group(2).capitalize()
        else:
            # Fallback: try to get name after 'patient'
            name_match2 = re.search(r'(?:add|create|new)\s+patient\s+([a-zA-Z]+(?:\s+[a-zA-Z]+)?)', message_lower)
            if name_match2:
                full_name = name_match2.group(1).strip()
                name_parts = full_name.split()
                result["patient_first_name"] = name_parts[0].capitalize()
                if len(name_parts) > 1:
                    result["patient_last_name"] = name_parts[1].capitalize()
        
        # Extract DOB - pattern: "15 June 1995" or "15 june 1995"
        dob_match = re.search(r'(\d{1,2})\s+(january|february|march|april|may|june|july|august|september|october|november|december|jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)\s+(\d{4})', message_lower, re.IGNORECASE)
        if dob_match:
            day = dob_match.group(1)
            month = dob_match.group(2).capitalize()
            year = dob_match.group(3)
            result["dob"] = f"{day} {month} {year}"
            print(f"✅ Extracted DOB: {result['dob']}")
        
        # Alternative DOB format: "15/06/1995"
        if not result["dob"]:
            dob_slash_match = re.search(r'(\d{1,2})/(\d{1,2})/(\d{4})', message)
            if dob_slash_match:
                day, month, year = dob_slash_match.group(1), dob_slash_match.group(2), dob_slash_match.group(3)
                result["dob"] = f"{day}/{month}/{year}"
                print(f"✅ Extracted DOB: {result['dob']}")
        
        # Extract age (only if DOB not found)
        if not result["dob"]:
            age_match = re.search(r'age\s+(\d+)', message_lower)
            if age_match:
                result["age"] = int(age_match.group(1))
        
        # Extract gender
        if 'female' in message_lower or 'woman' in message_lower:
            result["gender"] = 'Female'
        elif 'male' in message_lower or 'man' in message_lower:
            result["gender"] = 'Male'
        elif 'other' in message_lower:
            result["gender"] = 'Other'
        
        # Extract mobile (10 digits) - look for "mobile" keyword
        mobile_match = re.search(r'mobile\s+(\d{10})', message_lower)
        if mobile_match:
            result["mobile"] = mobile_match.group(1)
            print(f"✅ Extracted Mobile: {result['mobile']}")
        else:
            # Try to find any 10-digit number not preceded by "emergency"
            phone_match = re.search(r'(?<!emergency\s)(?<!\d)(\d{10})(?!\d)', message_lower)
            if phone_match:
                potential_mobile = phone_match.group(1)
                # Check if it's not the emergency contact
                emergency_match = re.search(r'emergency\s+(\d{10})', message_lower)
                if not emergency_match or emergency_match.group(1) != potential_mobile:
                    result["mobile"] = potential_mobile
                    print(f"✅ Extracted Mobile: {result['mobile']}")
        
        # Extract address (after "address" keyword)
        address_match = re.search(r'address\s+([A-Za-z0-9\s,]+?)(?:$|\s+emergency|\s+mobile)', message, re.IGNORECASE)
        if address_match:
            result["address"] = address_match.group(1).strip().title()
            print(f"✅ Extracted Address: {result['address']}")
        
        # Extract emergency contact
        emergency_match = re.search(r'emergency\s+(\d{10})', message_lower)
        if emergency_match:
            result["emergency_contact"] = emergency_match.group(1)
            print(f"✅ Extracted Emergency: {result['emergency_contact']}")
        
        return result
    
    # ============ ADD PRESCRIPTION INTENT ============
    if any(phrase in message_lower for phrase in ['add prescription', 'prescribe', 'give medicine']):
        result["intent"] = "add_prescription"
        
        # Extract patient name (after 'for')
        for_match = re.search(r'(?:for|to)\s+([a-zA-Z]+(?:\s+[a-zA-Z]+)?)', message_lower)
        if for_match:
            result["patient_name"] = for_match.group(1).strip()
        
        # Extract drug name - FIXED: better pattern for drug name
        # Pattern: "drug name Amoxicillin" or "drug_name Amoxicillin" or "medicine Amoxicillin"
        drug_match = re.search(r'(?:drug name|drug_name|medicine|drug)\s+([A-Za-z]+)', message_lower, re.IGNORECASE)
        if drug_match:
            result["drug_name"] = drug_match.group(1).capitalize()
            print(f"✅ Extracted Drug Name: {result['drug_name']}")
        else:
            # Try to find capitalized word after 'prescription for'
            drug_match2 = re.search(r'prescription\s+for\s+[a-zA-Z\s]+,\s*([A-Za-z]+)', message)
            if drug_match2:
                result["drug_name"] = drug_match2.group(1).capitalize()
                print(f"✅ Extracted Drug Name: {result['drug_name']}")
        
        # Extract dosage
        dosage_match = re.search(r'dosage\s+(\d+(?:mg|ml|g))', message_lower)
        if dosage_match:
            result["dosage"] = dosage_match.group(1)
            print(f"✅ Extracted Dosage: {result['dosage']}")
        
        # Extract duration
        duration_match = re.search(r'duration\s+(\d+\s*(?:days?|weeks?))', message_lower)
        if duration_match:
            result["duration"] = duration_match.group(1)
            print(f"✅ Extracted Duration: {result['duration']}")
        
        # Extract method
        if 'oral' in message_lower:
            result["method"] = 'Oral'
        elif 'topical' in message_lower:
            result["method"] = 'Topical'
        elif 'iv' in message_lower:
            result["method"] = 'IV'
        
        # Extract quantity
        quantity_match = re.search(r'quantity\s+(\d+\s*(?:tablets?|capsules?))', message_lower)
        if quantity_match:
            result["quantity"] = quantity_match.group(1)
            print(f"✅ Extracted Quantity: {result['quantity']}")
        
        return result
    
    # ============ GREETING ============
    if message_lower in ['hi', 'hello', 'hey', 'good morning', 'good evening']:
        result["intent"] = "greeting"
        return result
    
    # ============ THANKS ============
    if any(word in message_lower for word in ['thanks', 'thank you', 'thx']):
        result["intent"] = "thanks"
        return result
    
    # ============ GOODBYE ============
    if any(word in message_lower for word in ['bye', 'goodbye', 'see you', 'exit']):
        result["intent"] = "goodbye"
        return result
    
    return result


def resolve_intent(message: str, context: Dict[str, Any]) -> Dict[str, Any]:
    """
    Use LLM to determine intent and extract entities dynamically
    """
    message_lower = message.lower().strip()
    
    # First try pattern matching for common commands (fast path)
    pattern_result = pattern_match_intent(message)
    if pattern_result["intent"] != "unknown":
        print(f"Pattern matching intent: {pattern_result['intent']}")
        return pattern_result
    
    if not OPENROUTER_API_KEY:
        from app.utils.llm_helper import pattern_matching_extraction
        return pattern_matching_extraction(message)
    
    current_mode = context.get('mode', '')
    
    system_prompt = f"""
You are a medical assistant. Analyze the user message and extract ALL relevant information.

CRITICAL RULES:
1. Date of Birth (dob) is MANDATORY for patients - ALWAYS extract if present
2. Extract ALL fields from ANY format
3. For prescriptions, use 'drug_name' (NOT 'medicine_name')
4. Age should NOT be extracted - only DOB

Date formats to recognize:
- "8 may 1994" -> dob: "8 may 1994"
- "8 May 1994" -> dob: "8 May 1994"
- "08/05/1994" -> dob: "08/05/1994"
- "1994-05-08" -> dob: "1994-05-08"
- "08-05-1994" -> dob: "08-05-1994"

Current mode: {current_mode}

Extract these fields:
- intent: add_patient, update_patient, add_prescription, update_prescription, delete_patient, view_patients, search_patient, statistics, help
- patient_first_name: First name
- patient_last_name: Last name
- patient_name: Full name (for prescriptions)
- dob: Date of birth (ANY format - just extract as is)
- gender: Male/Female/Other
- mobile: 10-digit number
- address: Location/address
- emergency_contact: 10-digit number after "emergency"
- drug_name: Name of the drug/medicine (use 'drug_name' field)
- medicine_name: Also extract as fallback (will map to drug_name)
- dosage: Dosage amount (e.g., 500mg, 10ml)
- duration: Duration (e.g., 7 days, 2 weeks)
- method: Administration method (Oral, Topical, IV, etc.)
- quantity: Quantity (e.g., 30 tablets, 1 bottle)
- instructions: Special instructions
- update_field: Field being updated
- new_value: New value for update
- search_term: Term to search for

Return ONLY valid JSON.

Example - Add patient:
"add patient Jenny Derick, 8 may 1994, female, 9876543288, New Zealand, emergency 9876543281"
Output: {{
    "intent": "add_patient",
    "patient_first_name": "Jenny",
    "patient_last_name": "Derick",
    "dob": "8 may 1994",
    "gender": "Female",
    "mobile": "9876543288",
    "address": "New Zealand",
    "emergency_contact": "9876543281"
}}

Example - Add prescription:
"add prescription for Jenny Derick, drug_name Amoxicillin, dosage 500mg, duration 7 days, method Oral, quantity 30 tablets"
Output: {{
    "intent": "add_prescription",
    "patient_name": "Jenny Derick",
    "drug_name": "Amoxicillin",
    "dosage": "500mg",
    "duration": "7 days",
    "method": "Oral",
    "quantity": "30 tablets"
}}

Example - Delete patient:
"delete Test User"
Output: {{
    "intent": "delete_patient",
    "patient_name": "Test User"
}}

Example - Update patient:
"update Jenny Derick mobile to 9876543299"
Output: {{
    "intent": "update_patient",
    "patient_name": "Jenny Derick",
    "update_field": "mobile",
    "new_value": "9876543299"
}}

Example - Search:
"find Jenny"
Output: {{
    "intent": "search",
    "search_term": "Jenny"
}}

Now extract from: "{message}"
"""

    try:
        response = requests.post(
            "https://openrouter.ai/api/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {OPENROUTER_API_KEY}",
                "Content-Type": "application/json"
            },
            json={
                "model": "openai/gpt-3.5-turbo",
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": message}
                ],
                "temperature": 0.1,
                "max_tokens": 500
            },
            timeout=10
        )
        
        if response.status_code == 200:
            result_text = response.json()['choices'][0]['message']['content']
            if '```json' in result_text:
                result_text = result_text.split('```json')[1].split('```')[0]
            elif '```' in result_text:
                result_text = result_text.split('```')[1].split('```')[0]
            
            result = json.loads(result_text)
            
            defaults = {
                "intent": "unknown",
                "patient_first_name": "",
                "patient_last_name": "",
                "patient_name": "",
                "age": None,
                "dob": None,
                "gender": "",
                "mobile": "",
                "address": "",
                "emergency_contact": "",
                "update_field": "",
                "new_value": None,
                "medicine_name": "",
                "drug_name": "",
                "dosage": "",
                "duration": "",
                "method": "",
                "quantity": "",
                "instructions": "",
                "search_term": "",
                "should_interrupt": False
            }
            for key, value in defaults.items():
                if key not in result:
                    result[key] = value
            
            if not result.get('drug_name') and result.get('medicine_name'):
                if result['medicine_name'].lower() not in ['prescription', 'medicine', 'drug']:
                    result['drug_name'] = result['medicine_name']
            
            return result
            
    except Exception as e:
        print(f"Intent resolution error: {e}")
    
    # Fallback to pattern matching
    return pattern_match_intent(message)