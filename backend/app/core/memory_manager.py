"""
Conversation memory management
"""

from typing import Dict, Any

conversation_memory: Dict[str, Dict[str, Any]] = {}

def get_empty_memory() -> Dict[str, Any]:
    """Return empty memory structure"""
    return {
        'mode': None,
        'current_step': 0,
        'collected_data': {},
        'pending_action': None,
        'update_field': None,
        'pending_update_patient': None,
        'pending_update_prescription': None,
        'update_prescription_field': None,
        'pending_search_term': None,
        'pending_search_patients': None,
        'pending_delete_patients': None,
        'pending_patients': None,
        'pending_medicine_name': None,
        'pending_dosage': None,
        'pending_duration': None,
        'pending_method': None,
        'selected_patient_id': None,
        'pending_interrupt_restore': False,
        'interrupted_mode': None,
        'interrupted_step': None,
        'interrupted_data': None,
        'interrupted_pending_action': None,
        'interrupted_pending_data': None,
        'interrupted_update_prescription': None,
        'interrupted_update_prescription_field': None,
        'interrupted_update_patient': None,
        'interrupted_update_field': None,
        'last_activity': None
    }


def get_memory(user_id: str) -> Dict[str, Any]:
    """Get memory for a user, create if not exists"""
    if user_id not in conversation_memory:
        conversation_memory[user_id] = get_empty_memory()
    return conversation_memory[user_id]


def reset_memory(user_id: str) -> None:
    """Reset memory for a user"""
    conversation_memory[user_id] = get_empty_memory()


def update_memory(user_id: str, updates: Dict[str, Any]) -> None:
    """Update specific fields in user memory"""
    memory = get_memory(user_id)
    for key, value in updates.items():
        memory[key] = value


def clear_memory(user_id: str) -> None:
    """Clear memory for a user"""
    if user_id in conversation_memory:
        del conversation_memory[user_id]