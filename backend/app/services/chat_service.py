"""
Chat Service - Contains all chat logic
"""

import random
import re
from fastapi import Depends
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user, get_db
from app.models.user import User
from app.models.patient import Patient
from app.models.prescription import Prescription
from app.schemas.chat_schema import ChatRequest, ChatResponse

# Core modules
from app.core.memory_manager import get_memory, reset_memory, update_memory
from app.core.intent_resolver import resolve_intent

# Handlers
from app.handlers.patient_handler import (
    handle_add_patient, process_patient_field_step, handle_delete_patient, 
    process_delete_confirmation, process_single_delete_confirmation
)
from app.handlers.prescription_handler import handle_add_prescription, process_prescription_field_step
from app.handlers.update_handler import (
    handle_update_patient_dynamic, handle_update_prescription_dynamic,
    process_patient_selection_for_prescription_update,
    process_prescription_selection_for_update
)
from app.handlers.query_handler import (
    handle_view_patients, handle_view_prescriptions, handle_search_patient, handle_statistics
)

# Helpers
from app.utils.extraction_helper import (
    get_field_suggestions, PATIENT_FIELDS, PRESCRIPTION_FIELDS, is_reset_command
)


class ChatService:
    def __init__(self, db: Session, current_user: User):
        self.db = db
        self.current_user = current_user
    
    def chat(self, request: ChatRequest, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
        """Original chat logic - exactly as it was"""
        message = request.message
        user_id = str(current_user.id)
        message_lower = message.lower()
        
        memory = get_memory(user_id)
        
        # ============ RESET COMMANDS ============
        if is_reset_command(message):
            reset_memory(user_id)
            return ChatResponse(response="🔄 All data cleared. Starting fresh. How can I help you?", 
                               suggestions=["Add patient", "Show patients", "Help"])
        
        # ============ CRITICAL: Handle pending actions FIRST ============
        
        # Handle patient selection for prescription update
        if memory.get('pending_action') == 'select_patient_for_prescription_update':
            response, handled = process_patient_selection_for_prescription_update(message, memory, db, user_id)
            if handled:
                return response
        
        # Handle prescription selection for update
        if memory.get('pending_action') == 'select_prescription_to_update':
            response, handled = process_prescription_selection_for_update(message, memory, db, user_id)
            if handled:
                return response
        
        # Handle pending delete confirmation (multiple patients)
        if memory.get('pending_action') == 'confirm_delete_patient':
            response = process_delete_confirmation(message, memory, db, user_id)
            return response
        
        # Handle pending single delete confirmation
        if memory.get('pending_action') == 'confirm_delete_single':
            response = process_single_delete_confirmation(message, memory, db, user_id)
            return response
        
        # Handle pending prescription update field selection
        if memory.get('pending_action') == 'ask_update_prescription_field':
            from app.handlers.update_handler import execute_prescription_update
            user_input = message_lower.strip()
            if user_input in ['done', 'exit', 'finish', 'stop']:
                reset_memory(user_id)
                return ChatResponse(response="✅ Update complete.", suggestions=["View patients", "Add prescription", "Statistics"])
            
            if user_input in ['dosage', 'duration', 'method', 'quantity']:
                update_memory(user_id, {'update_prescription_field': user_input, 'pending_action': 'ask_update_prescription_value'})
                return ChatResponse(response=f"What is the new {user_input}?", suggestions=get_field_suggestions(user_input))
            
            if re.match(r'(dosage|duration|method|quantity)\s+(.+)', user_input):
                field, value = re.match(r'(dosage|duration|method|quantity)\s+(.+)', user_input).groups()
                presc_id = memory.get('pending_update_prescription', {}).get('id')
                if presc_id:
                    prescription = db.query(Prescription).filter(Prescription.id == presc_id).first()
                    if prescription:
                        return execute_prescription_update(prescription, field, value.strip(), db, user_id)
            
            return ChatResponse(response="Please specify: dosage, duration, method, or quantity", 
                               suggestions=["Dosage", "Duration", "Method", "Quantity"])
        
        # Handle pending prescription update value
        if memory.get('pending_action') == 'ask_update_prescription_value':
            from app.handlers.update_handler import execute_prescription_update
            field = memory.get('update_prescription_field', '')
            new_value = message.strip()
            presc_id = memory.get('pending_update_prescription', {}).get('id')
            if presc_id:
                prescription = db.query(Prescription).filter(Prescription.id == presc_id).first()
                if prescription:
                    return execute_prescription_update(prescription, field, new_value, db, user_id)
        
        # Handle pending update patient field
        if memory.get('pending_action') == 'ask_update_field':
            from app.handlers.update_handler import execute_patient_update
            user_input = message_lower.strip()
            patient_info = memory.get('pending_update_patient', {})
            patient_id = patient_info.get('id')
            
            if patient_id:
                patient = db.query(Patient).filter(Patient.id == patient_id).first()
                if patient:
                    if user_input in ['dob', 'gender', 'mobile', 'address', 'first_name', 'last_name', 'emergency_contact']:
                        update_memory(user_id, {'update_field': user_input, 'pending_action': 'ask_update_value'})
                        return ChatResponse(response=f"What is the new {user_input} for {patient.first_name} {patient.last_name}?", 
                                           suggestions=get_field_suggestions(user_input))
                    
                    combined = re.match(r'(dob|gender|mobile|address|first_name|last_name|emergency_contact)\s+(.+)', user_input)
                    if combined:
                        field, value = combined.groups()
                        return execute_patient_update(patient, field, value.strip(), db, user_id)
            
            memory['pending_action'] = None
            memory['pending_update_patient'] = None
        
        # Handle pending update patient value
        if memory.get('pending_action') == 'ask_update_value':
            from app.handlers.update_handler import execute_patient_update
            field = memory.get('update_field', '')
            new_value = message.strip()
            patient_info = memory.get('pending_update_patient', {})
            patient_id = patient_info.get('id')
            if patient_id:
                patient = db.query(Patient).filter(Patient.id == patient_id).first()
                if patient:
                    return execute_patient_update(patient, field, new_value, db, user_id)
        
        # ============ ACTIVE ADDITION MODES ============
        
        if memory.get('mode') == 'adding_patient':
            step = memory.get('current_step', 0)
            if "cancel" in message_lower:
                reset_memory(user_id)
                return ChatResponse(response="❌ Patient addition cancelled.", suggestions=["Add patient", "View patients", "Help"])
            
            if "continue" in message_lower:
                if step < len(PATIENT_FIELDS):
                    return ChatResponse(response=PATIENT_FIELDS[step]['question'], suggestions=get_field_suggestions(PATIENT_FIELDS[step]['field']))
            
            pause_response = self.handle_pause_during_addition(message_lower, memory, step, "Patient", db, current_user)
            if pause_response:
                return pause_response
            
            response, handled = process_patient_field_step(message, memory, db, current_user, user_id)
            if handled:
                return response
        
        if memory.get('mode') == 'adding_prescription':
            step = memory.get('current_step', 0)
            if "cancel" in message_lower:
                reset_memory(user_id)
                return ChatResponse(response="❌ Prescription addition cancelled.", suggestions=["Add prescription", "View patients", "Help"])
            
            if "continue" in message_lower:
                if step < len(PRESCRIPTION_FIELDS):
                    return ChatResponse(response=PRESCRIPTION_FIELDS[step]['question'], suggestions=get_field_suggestions(PRESCRIPTION_FIELDS[step]['field']))
            
            pause_response = self.handle_pause_during_addition(message_lower, memory, step, "Prescription", db, current_user)
            if pause_response:
                return pause_response
            
            response, handled = process_prescription_field_step(message, memory, db, current_user, user_id)
            if handled:
                return response
        
        # ============ SAVE STATE FOR INTERRUPTION ============
        was_adding = memory.get('mode') in ['adding_patient', 'adding_prescription']
        saved_mode = memory.get('mode')
        saved_step = memory.get('current_step')
        saved_data = memory.get('collected_data', {}).copy()
        
        if was_adding:
            memory['mode'] = None
        
        # ============ INTENT RESOLUTION ============
        intent_result = resolve_intent(message, memory)
        intent = intent_result.get("intent", "unknown")
        patient_name = intent_result.get("patient_first_name") or intent_result.get("patient_name", "")
        patient_last = intent_result.get("patient_last_name", "")
        update_field = intent_result.get("update_field", "")
        new_value = intent_result.get("new_value")
        medicine_name = intent_result.get("medicine_name", "")
        search_term = intent_result.get("search_term", "")
        
        # Helper for pause/resume
        def add_pause_resume(response, suggestions):
            if was_adding:
                memory['mode'] = saved_mode
                memory['current_step'] = saved_step
                memory['collected_data'] = saved_data
                response += "\n\n⏸️ Addition paused. Say 'continue' to resume, or 'cancel' to abandon."
                suggestions = ["Continue", "Cancel"] + suggestions
            return ChatResponse(response=response, suggestions=suggestions)
        
        # ============ HANDLE INTENTS ============
        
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
            return handle_statistics(db)
        
        if intent == "view_patients":
            patient_to_view = patient_name or search_term
            if patient_to_view:
                return handle_search_patient(patient_to_view, db, memory, user_id)
            
            response = handle_view_patients(db)
            if was_adding:
                response.response += "\n\n⏸️ Addition paused. Say 'continue' to resume, or 'cancel' to abandon."
                response.suggestions = ["Continue", "Cancel"] + (response.suggestions or [])
            return response
        
        if intent == "view_prescriptions":
            generic_commands = [
                'view prescriptions', 'show prescriptions', 'view prescription',
                'list prescriptions', 'all prescriptions', 'prescriptions list',
                'show all prescriptions', 'list all prescriptions'
            ]
            
            if message_lower.strip() in generic_commands:
                print(f"📋 Showing all prescriptions (generic command)")
                return handle_view_prescriptions(db, None)
            
            patient_for_view = None
            
            if intent_result.get('patient_name'):
                patient_for_view = intent_result['patient_name']
            elif intent_result.get('patient_first_name'):
                patient_for_view = intent_result['patient_first_name']
            elif intent_result.get('search_term'):
                patient_for_view = intent_result['search_term']
            
            if not patient_for_view:
                for_match = re.search(r'(?:for|of)\s+([A-Za-z]+(?:\s+[A-Za-z]+)?)', message, re.IGNORECASE)
                if for_match:
                    patient_for_view = for_match.group(1).strip()
                
                name_match = re.search(r'^([A-Za-z]+(?:\s+[A-Za-z]+)?)\s+(?:prescriptions?|medicines?)', message, re.IGNORECASE)
                if name_match and not patient_for_view:
                    patient_for_view = name_match.group(1).strip()
            
            print(f"🔍 View prescriptions - Extracted patient: '{patient_for_view}' from message: '{message}'")
            
            if patient_for_view:
                return handle_view_prescriptions(db, patient_for_view)
            else:
                return handle_view_prescriptions(db, None)
        
        if intent == "search" and search_term:
            return handle_search_patient(search_term, db, memory, user_id)
        
        if intent == "delete_patient" and patient_name:
            response = handle_delete_patient(patient_name, db, user_id, memory)
            return response
        
        if intent == "add_patient":
            response, handled = handle_add_patient(message, memory, db, current_user, user_id)
            if handled:
                return response
            if memory.get('mode') == 'adding_patient':
                step = memory.get('current_step', 0)
                if step < len(PATIENT_FIELDS):
                    return ChatResponse(response=PATIENT_FIELDS[step]['question'], suggestions=["Cancel"])
        
        if intent == "add_prescription":
            response, handled = handle_add_prescription(message, memory, db, current_user, user_id)
            if handled:
                return response
            if memory.get('mode') == 'adding_prescription':
                step = memory.get('current_step', 0)
                if step < len(PRESCRIPTION_FIELDS):
                    return ChatResponse(response=PRESCRIPTION_FIELDS[step]['question'], suggestions=["Cancel"])
        
        if intent == "update_patient":
            response, handled = handle_update_patient_dynamic(message, db, memory, user_id)
            if handled:
                return response
            if memory.get('pending_action') == 'ask_update_field':
                patient_info = memory.get('pending_update_patient', {})
                patient_name_display = patient_info.get('name', 'the patient')
                return ChatResponse(response=f"What would you like to update for {patient_name_display}?\n\n• DOB\n• Gender\n• Mobile\n• Address", suggestions=["DOB", "Gender", "Mobile", "Address"])
            if memory.get('pending_action') == 'ask_update_value':
                field = memory.get('update_field', 'value')
                return ChatResponse(response=f"What is the new {field}?", suggestions=[])
        
        if intent == "update_prescription":
            response, handled = handle_update_prescription_dynamic(message, db, memory, user_id)
            if handled:
                return response
            if memory.get('pending_action') == 'ask_update_prescription_field':
                prescription = memory.get('pending_update_prescription', {})
                drug_name = prescription.get('drug_name', 'medication')
                return ChatResponse(response=f"What would you like to update for {drug_name}?\n\n• Dosage\n• Duration\n• Method\n• Quantity", suggestions=["Dosage", "Duration", "Method", "Quantity"])
            if memory.get('pending_action') == 'ask_update_prescription_value':
                field = memory.get('update_prescription_field', 'value')
                return ChatResponse(response=f"What is the new {field}?", suggestions=[])
        
        if "continue" in message_lower:
            if memory.get('mode') == 'adding_patient':
                if memory.get('current_step', 0) < len(PATIENT_FIELDS):
                    return ChatResponse(response=PATIENT_FIELDS[memory['current_step']]['question'], 
                                       suggestions=get_field_suggestions(PATIENT_FIELDS[memory['current_step']]['field']))
            elif memory.get('mode') == 'adding_prescription':
                if memory.get('current_step', 0) < len(PRESCRIPTION_FIELDS):
                    return ChatResponse(response=PRESCRIPTION_FIELDS[memory['current_step']]['question'],
                                       suggestions=get_field_suggestions(PRESCRIPTION_FIELDS[memory['current_step']]['field']))
        
        if "cancel" in message_lower and memory.get('mode') in ['adding_patient', 'adding_prescription']:
            reset_memory(user_id)
            return ChatResponse(response="❌ Operation cancelled.", suggestions=["Add patient", "Add prescription", "View patients"])
        
        # ============ RESTORE INTERRUPTED ADDITION ============
        if was_adding:
            memory['mode'] = saved_mode
            memory['current_step'] = saved_step
            memory['collected_data'] = saved_data
        
        # ============ DEFAULT ============
        patient_count = db.query(Patient).filter(Patient.is_deleted == False).count()
        from app.utils.llm_helper import get_llm_status
        llm_status = " (LLM enabled)" if get_llm_status()["llm_available"] else ""
        return ChatResponse(
            response=f"I can help with patient management{llm_status}. Try:\n• 'Add a patient named Rithanya Sri'\n• 'Add a prescription for John'\n• 'Show my patients'\n• 'Update patient named John'\n• 'Find patient named Shree'\n• 'Delete patient named John'\n• 'view prescription'\n• 'Help'\n\nYou have {patient_count} patients.",
            suggestions=["Add patient", "Show patients", "Help", "Statistics"]
        )
    
    def handle_pause_during_addition(self, message_lower, memory, step, addition_type, db, current_user):
        """Handle pause commands during addition"""
        if any(p in message_lower for p in ['show patients', 'view patients', 'my patients', 'list patients','view patient', 'patient list','list patient', 'patients', 'show patient']):
            return handle_view_patients(db)
        
        if any(p in message_lower for p in ['all prescriptions', 'list prescriptions', 'show prescriptions', 'view prescription','view prescriptions', 'prescription list']):
            return handle_view_prescriptions(db, None)
        
        if "statistics" in message_lower:
            return handle_statistics(db)
        
        if "help" in message_lower:
            help_text = f"""🤖 **Doctor AI Assistant - Help**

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
            return ChatResponse(response=help_text + f"\n\n⏸️ {addition_type} addition paused at step {step + 1}/7. Say 'continue' to resume or 'cancel' to abandon.", 
                               suggestions=["Continue", "Cancel", "Show patients"])
        
        return None