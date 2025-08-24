from enum import Enum
from typing import Any

from config import FREE_TRIAL_LENGTH, FREE_TRIAL_REMINDER_LENGTH, PAYMENT_DURATION
from dependencies import get_database
from database.database_helpers import get_time_since_registered, get_time_since_last_paid, get_unpaying_clients_with_time_since_registered, get_client_paying

db = get_database()

def get_free_trial_reminders():
    return get_unpaying_clients_with_time_since_registered(db, FREE_TRIAL_REMINDER_LENGTH)

def get_free_trial_ended():
    return get_unpaying_clients_with_time_since_registered(db, FREE_TRIAL_LENGTH)

class Reason(Enum):
    FREE_TRIAL_ENDED = "free_trial_ended"
    PAYMENT_DURATION_ENDED = "payment_duration_ended"

def validate_client(client_id: str) -> dict[str, Any]:

    """
    Validate a client by checking if they are registered and paying.
    Updates the client's paying status in the database.
    """
    paying =get_client_paying(db, client_id)
    if paying is None:
        return {
            "success": False,
        }
    if paying:
        time_since_last_paid = get_time_since_last_paid(db, client_id)
        if time_since_last_paid is None:
            return {
                "success": False,
            }
        if time_since_last_paid > PAYMENT_DURATION:
            return {
                "success": True,
                "valid": False,
                "reason": Reason.PAYMENT_DURATION_ENDED
            }
        return {
            "success": True,
            "valid": True,
        }
    else:
        time_since_registered = get_time_since_registered(db, client_id)
        if time_since_registered is None:
            return {
                "success": False,
            }
        if time_since_registered > FREE_TRIAL_LENGTH:
            return {
                "success": True,
                "valid": False,
                "reason": Reason.FREE_TRIAL_ENDED
            }
        return {
            "success": True,
            "valid": True,
        }

# Set payment date to now + remaining free trial days
def set_client_paying(client_id: str):
    pass    
