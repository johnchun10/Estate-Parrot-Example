"""
Utility functions for common database operations used throughout the application.
"""

import json
import logging
from typing import Optional, Any, List, Dict
from datetime import datetime, timedelta

from sqlalchemy import text, func, select

 
from sqlalchemy.orm import Session
from sqlalchemy.exc import SQLAlchemyError, NoResultFound

from .database import SQLDB, Client, Property, CalendarEvent

logger = logging.getLogger(__name__)

# TODO: Add better empty/error handling (fetchone returns None, return [] on None, etc.)

# TODO: Add better empty/error handling (fetchone returns None, return [] on None, etc.)

def get_last_processed_id(db: SQLDB, email: str) -> str | None:
    session = db.Session()
    select_query = text("""
        SELECT last_processed_id 
        FROM last_processed_id 
        WHERE email = :email
    """)

    try:
        result = session.execute(select_query, {"email": email})
        row = result.fetchone()
    except Exception as e:
        logger.error(f"Failed to retrieve last processed Gmail message ID for {email}: {e}")
        return None
    finally:
        session.close()
        
    if row and row[0]:
        logger.info(f"Retrieved last processed Gmail message ID for {email}: {row[0]}")
        return row[0]
    else:
        logger.info(f"No last processed Gmail message ID found in database for {email}")
        return None

def update_last_processed_id(db: SQLDB, email: str, id: str) -> bool:
    session = db.Session()
    try:
        # First, try to update an existing record
        update_query = text("""
            UPDATE last_processed_id 
            SET last_processed_id = :id
            WHERE email = :email
        """)
        
        result = session.execute(update_query, {"id": id, "email": email})
        
        # If no rows were updated, insert a new record
        if result.rowcount == 0:
            insert_query = text("""
                INSERT INTO last_processed_id (email, last_processed_id) 
                VALUES (:email, :id)
            """)
            session.execute(insert_query, {"email": email, "id": id})
        
        session.commit()
        
        logger.info(f"Successfully updated last processed Gmail message ID for {email} to: {id}")
        return True
        
    except Exception as e:
        session.rollback()
        logger.error(f"Failed to update last processed Gmail message ID for {email}: {e}")
        return False
    finally:
        session.close()
        
    return False  # This should never be reached, but needed for linter

# TODO: Add more functionality
def add_client(db: SQLDB, client_email: str) -> bool:
    logger.info(f"Adding client: {client_email}")
    session = db.Session()
    try:
        # Check if client already exists
        existing_client = session.query(Client).filter_by(client_email=client_email).first()
        if existing_client:
            logger.info(f"Client {client_email} already exists")
            return True
        
        # Create new client - ORM will apply default values automatically
        new_client = Client(
            client_email=client_email,
            registered_at=func.now()
        )
        session.add(new_client)
        session.commit()
        logger.info(f"Successfully added client: {client_email}")
        return True
    except Exception as e:
        session.rollback()
        session.rollback()
        logger.error(f"Failed to add client: {e}")
        return False
    finally:
        session.close()

    return False

def make_client_paying(db: SQLDB, client_email: str) -> bool:
    session = db.Session()
    try:
        update_query = text("""
            UPDATE clients
            SET paying = TRUE, last_paid_at = NOW()
            WHERE client_email = :client_email
        """)
        session.execute(update_query, {"client_email": client_email})
        session.commit()
        return True
    except Exception as e:
        session.rollback()
        logger.error(f"Failed to make client paying: {e}")
        return False
    finally:
        session.close()
    return False

def get_client_paying(db: SQLDB, client_email: str):
    session = db.Session()
    try:
        select_query = text("""
            SELECT paying
            FROM clients
            WHERE client_email = :client_email
        """)
        result = session.execute(select_query, {"client_email": client_email}).fetchone()
        if not result:
            return None
        return result[0]
    except Exception as e:
        logger.error(f"Failed to get client paying: {e}")
        return None

def get_time_since_last_paid(db: SQLDB, client_email: str) -> timedelta | None:
    session = db.Session()
    try:
        select_query = text("""
            SELECT NOW() - last_paid_at
            FROM clients
            WHERE client_email = :client_email
        """)
        result = session.execute(select_query, {"client_email": client_email}).fetchone()
        if not result:
            return None
        return result[0]
    except Exception as e:
        logger.error(f"Failed to get time since last paid: {e}")
        return None
    finally:
        session.close()
    return None

def get_time_since_registered(db: SQLDB, client_email: str) -> timedelta | None:
    session = db.Session()
    try:
        select_query = text("""
            SELECT NOW() - registered_at
            FROM clients
            WHERE client_email = :client_email
        """)
        result = session.execute(select_query, {"client_email": client_email}).fetchone()
        if not result or len(result) != 1:
            logger.error(f"Expected 1 result, got {len(result)} for client_email: {client_email}")
            return None
        return result[0]
    except Exception as e:
        logger.error(f"Failed to get time since registered: {e}")
        return None
    finally:
        session.close()
    return None

def get_unpaying_clients_with_time_since_registered(db: SQLDB, min_time_since_registered: timedelta) -> list[tuple[str, timedelta]] | None:
    session = db.Session()
    try:
        select_query = text("""
            SELECT client_email, NOW() - registered_at
            FROM clients
            WHERE paying = FALSE AND registered_at < NOW() - :min_time_since_registered
        """)
        result = session.execute(select_query, {"min_time_since_registered": min_time_since_registered}).fetchall()
        if not result:
            return []
        return [(row[0], row[1]) for row in result]
    except Exception as e:
        logger.error(f"Failed to get unpaying clients with time since registered: {e}")
        return None
    finally:
        session.close()
    return None

def set_client_defaults(db: SQLDB, client_email: str, client_defaults: dict[str, Any]) -> bool:
    session = db.Session()
    logger.info(f"Setting client defaults for {client_email}: {client_defaults}")
    try:
        query = text("""
            UPDATE clients
            SET client_defaults = :client_defaults
            WHERE client_email = :client_email
        """)
        session.execute(query, {"client_email": client_email, "client_defaults": client_defaults})
        session.commit()
        logger.info(f"Successfully set client defaults for {client_email} as {get_client_defaults(db, client_email)}")
        return True
    except Exception as e:
        logger.error(f"Failed to set client defaults: {e}")
        return False
    finally:
        session.close()
    return False

def get_client_defaults(db: SQLDB, client_email: str) -> dict[str, Any] | None:
    session = db.Session()
    try:
        query = text(""" 
            SELECT client_defaults
            FROM clients
            WHERE client_email = :client_email
        """)
        result = session.execute(query, {"client_email": client_email}).fetchone()
        if not result:
            return {}
        return result[0] or {}
    except Exception as e:
        logger.error(f"Failed to get client defaults: {e}")
        return None
    finally:
        session.close()

def add_thread(db: SQLDB, thread_id: str, client_email: str) -> bool:
    session = db.Session()
    try:
        insert_query = text("""
            INSERT INTO email_threads (thread_id, client_email)
            VALUES (:thread_id, :client_email)
            ON CONFLICT (thread_id) DO NOTHING
        """)
        session.execute(insert_query, {"thread_id": thread_id, "client_email": client_email})
        session.commit()
        return True
    except Exception as e:
        logger.error(f"Failed to add thread: {e}")
        return False

# Updates or sets the entire blob for a thread
def set_all_thread_kvs(db: SQLDB, thread_id: str, kvs: dict[str, Any]) -> bool:
    session = db.Session()
    try:
        update_query = text("""
            UPDATE email_threads
            SET thread_blob = :thread_blob
            WHERE thread_id = :thread_id
        """)
        session.execute(update_query, {"thread_id": thread_id, "thread_blob": kvs})
        session.commit()
        return True
    except Exception as e:
        logger.error(f"Failed to set all thread KV pairs: {e}")
        return False
    finally:
        session.close()

    return False

def get_thread_kvs(db: SQLDB, thread_id: str) -> dict[str, Any] | None:
    session = db.Session()
    try:
        select_query = text("""
            SELECT thread_blob
            FROM email_threads
            WHERE thread_id = :thread_id
            LIMIT 1
        """)
        result = session.execute(select_query, {"thread_id": thread_id}).fetchall()
        if len(result) == 0 or result[0][0] is None:
            return {}
        return result[0][0]
    except Exception as e:
        logger.error(f"Failed to get thread KV pairs: {e}")
        return None

    # Leaves old PDFs for same thread, same filename
def save_unfilled_pdf(db: SQLDB, client_email: str, thread_id, filename, file, summary) -> bool:
    session = db.Session()
    try:
        insert_query = text("""
            INSERT INTO unfilled_pdfs (client_email, thread_id, file, filename, summary)
            VALUES (:client_email, :thread_id, :file, :filename, :summary)
            ON CONFLICT (thread_id, filename) DO NOTHING
        """)
        session.execute(insert_query, {"client_email": client_email, "thread_id": thread_id, "file": file, "filename": filename, "summary": summary})
        session.commit()
        return True
    except Exception as e:
        logger.error(f"Failed to save unfilled PDF: {e}")
        return False
    finally:
        session.close()

    return False

def get_unfilled_pdfs(db: SQLDB, thread_id: str) -> list[str] | None:
    session = db.Session()
    try:
        select_query = text("""
            SELECT filename
            FROM unfilled_pdfs
            WHERE thread_id = :thread_id
        """)
        result = session.execute(select_query, {"thread_id": thread_id}).fetchall()
        return [row[0] for row in result]
    except Exception as e:
        logger.error(f"Failed to get unfilled PDFs: {e}")
        return None
    finally:
        session.close()

def get_unfilled_pdf_names_and_summaries(db: SQLDB, thread_id: str) -> list[tuple[str, str]] | None:
    session = db.Session()
    try:
        select_query = text("""
            SELECT filename, summary
            FROM unfilled_pdfs
            WHERE thread_id = :thread_id
        """)
        result = session.execute(select_query, {"thread_id": thread_id}).fetchall()
        return [(row[0], row[1]) for row in result]
    except Exception as e:
        logger.error(f"Failed to get unfilled PDF names and summaries: {e}")
        return None
    finally:
        session.close()

def get_unfilled_pdf_by_filename(db: SQLDB, thread_id: str, filename: str) -> bytes | None:
    session = db.Session()
    try:
        select_query = text("""
            SELECT file
            FROM unfilled_pdfs
            WHERE thread_id = :thread_id AND filename = :filename
        """)
        result = session.execute(select_query, {"thread_id": thread_id, "filename": filename}).fetchall()
        if len(result) != 1:
            logger.error(f"Expected 1 result, got {len(result)} for thread_id: {thread_id} and filename: {filename}")
            return None
        return result[0][0]
    except Exception as e:
        logger.error(f"Failed to get unfilled PDF by filename: {e}")
        return None
    finally:
        session.close()

def get_unfilled_pdf_summary_by_filename(db: SQLDB, thread_id: str, filename: str) -> str | None:
    session = db.Session()
    try:
        select_query = text("""
            SELECT summary
            FROM unfilled_pdfs
            WHERE thread_id = :thread_id AND filename = :filename
        """)
        result = session.execute(select_query, {"thread_id": thread_id, "filename": filename}).fetchall()
        if len(result) != 1:
            logger.error(f"Expected 1 result, got {len(result)} for thread_id: {thread_id} and filename: {filename}")
            return None
        return result[0][0]
    except Exception as e:
        logger.error(f"Failed to get unfilled PDF summary by filename: {e}")
        return None
    finally:
        session.close()
    return None


# Updates old PDF for same thread, same filename
def save_filled_pdf(db: SQLDB, client_email: str, thread_id, filename, file, summary, ambiguous_fields, confirmed: bool = False) -> bool:
    session = db.Session()
    try:
        insert_query = text("""
            INSERT INTO filled_pdfs (client_email, thread_id, filename, file, summary, ambiguous_fields, confirmed)
            VALUES (:client_email, :thread_id, :filename, :file, :summary, :ambiguous_fields, :confirmed)
            ON CONFLICT (thread_id, filename) DO UPDATE SET
                client_email = :client_email,
                summary = :summary,
                ambiguous_fields = :ambiguous_fields,
                confirmed = :confirmed
        """)
        fields = {
            "client_email": client_email,
            "thread_id": thread_id,
            "filename": filename,
            "file": file,
            "summary": summary,
            "ambiguous_fields": json.dumps(ambiguous_fields),
            "confirmed": confirmed
        }
        session.execute(insert_query, fields)
        session.commit()
        return True
    except Exception as e:
        logger.error(f"Failed to save filled PDF: {e}")
        return False
    finally:
        session.close()

    return False

def get_filled_pdfs(db: SQLDB, thread_id: str) -> list[str] | None:
    session = db.Session()
    try:
        select_query = text("""
            SELECT filename
            FROM filled_pdfs
            WHERE thread_id = :thread_id
        """)
        result = session.execute(select_query, {"thread_id": thread_id}).fetchall()
        return [row[0] for row in result]
    except Exception as e:
        logger.error(f"Failed to get filled PDFs: {e}")
        return None
    finally:
        session.close()

def get_current_pdfs(db: SQLDB, thread_id: str) -> list[str] | None:
    session = db.Session()
    try:
        select_query = text("""
            SELECT filename
            FROM current_pdfs
            WHERE thread_id = :thread_id
        """)
        result = session.execute(select_query, {"thread_id": thread_id}).fetchall()
        return [row[0] for row in result]
    except Exception as e:
        logger.error(f"Failed to get current PDFs: {e}")
        return None
    finally:
        session.close()

    return None

def update_current_pdfs(db: SQLDB, thread_id, filenames) -> bool:
    session = db.Session()
    try:
        remove_query = text("""
            DELETE FROM current_pdfs
            WHERE thread_id = :thread_id
        """)
        session.execute(remove_query, {"thread_id": thread_id})

        update_query = text("""
            INSERT INTO current_pdfs (thread_id, filename)
            VALUES (:thread_id, :filename)
        """)
        for filename in filenames:
            session.execute(update_query, {"thread_id": thread_id, "filename": filename})
        session.commit()
        return True
    except Exception as e:
        session.rollback()
        logger.error(f"Failed to update current PDF: {e}")
        return False
    finally:
        session.close()

    return False

def get_saved_templates(db: SQLDB, client_email: str):
    session = db.Session()
    try:
        select_query = text("""
            SELECT filename, summary
            FROM templates
            WHERE client_email = :client_email
        """)
        result = session.execute(select_query, {"client_email": client_email}).fetchall()
        return [(row[0], row[1]) for row in result]
    except Exception as e:
        logger.error(f"Failed to get saved templates: {e}")
        return None
    finally:
        session.close()

def get_template_by_filename(db: SQLDB, client_email: str, filename: str) -> bytes | None:
    session = db.Session()
    try:
        select_query = text("""
            SELECT file
            FROM templates
            WHERE client_email = :client_email AND filename = :filename
        """)
        result = session.execute(select_query, {"client_email": client_email, "filename": filename}).fetchall()
        if len(result) != 1:
            logger.error(f"Expected 1 result, got {len(result)} for client_email: {client_email} and filename: {filename}")
            return None
        return result[0][0]
    except Exception as e:
        logger.error(f"Failed to get template by filename: {e}")
        return None
    finally:
        session.close()

def save_template(db: SQLDB, client_email: str, filename: str, file: bytes, summary: str) -> bool:
    session = db.Session()
    try:
        insert_query = text("""
            INSERT INTO templates (client_email, filename, file, summary)
            VALUES (:client_email, :filename, :file, :summary)
        """)
        fields = {
            "client_email": client_email,
            "filename": filename,
            "file": file,
            "summary": summary
        }
        session.execute(insert_query, fields)
        session.commit()
        return True
    except Exception as e:
        logger.error(f"Failed to save template: {e}")
        return False
    finally:
        session.close()
    return False

def add_action(db: SQLDB, client_email: str, message_id: str, thread_id: str, action: str) -> bool:
    session = db.Session()
    try:
        actions_query = text("""
            INSERT INTO actions (timestamp, client_email, message_id, thread_id, action)
            VALUES (NOW(), :client_email, :message_id, :thread_id, :action)
        """)
        actions_args = {
            "client_email": client_email,
            "message_id": message_id,
            "thread_id": thread_id,
            "action": action
        }
        count_query = text("""
            INSERT INTO action_counts (client_email, action, count)
            VALUES (:client_email, :action, 1)
            ON CONFLICT (client_email, action) DO UPDATE SET
                count = action_counts.count + 1
        """)
        count_args = {
            "client_email": client_email,
            "action": action
        }
        session.execute(count_query, count_args)
        session.execute(actions_query, actions_args)
        session.commit()
        return True
    except Exception as e:
        session.rollback()
        logger.error(f"Failed to add action: {e}")
        return False
    finally:
        session.close()

    return False

def add_warning(db: SQLDB, client_email: str, message_id: str, thread_id: str, level: str, warning: str) -> bool:
    session = db.Session()
    try:
        insert_query = text("""
            INSERT INTO warnings (client_email, message_id, thread_id, level, warning, timestamp)
            VALUES (:client_email, :message_id, :thread_id, :level, :warning, NOW())
        """)
        insert_args = {
            "client_email": client_email,
            "message_id": message_id,
            "thread_id": thread_id,
            "level": level,
            "warning": warning
        }
        session.execute(insert_query, insert_args)
        session.commit()
        return True
    except Exception as e:
        session.rollback()
        # Don't log errors, they will cause infinite recursion due to logger callbacks
        print(f"Failed to add warning to database: {e}", file=__import__('sys').stderr)
        return False
    finally:
        session.close()
    return False


def get_current_time(db: SQLDB) -> datetime | None:
    session = db.Session()
    try:
        select_query = text("""
            SELECT NOW()
        """)
        result = session.execute(select_query).fetchone()
        print(f"Current time: {result[0]}")
        print(type(result[0]))
        return result[0]
    except Exception as e:
        logger.error(f"Failed to get current time: {e}")
        return None
    finally:
        session.close()
    return None

def get_property_data(db: SQLDB, address: str) -> dict[str, Any] | None:
    session = db.Session()
    try:
        select_query = text("""
            SELECT data_blob, been_scraped
            FROM properties
            WHERE address = :address
        """)
        result = session.execute(select_query, {"address": address}).fetchall()
        if not result or len(result) != 1:
            logger.error(f"Expected 1 result, got {len(result)} for address: {address}")
            return {
                "success": True,
                "data": None,
                "been_scraped": None
            }
        blob, scraped = result[0][0], result[0][1]
        if blob is None:
            blob = {}
        return {
            "success": True,
            "data": blob,
            "been_scraped": scraped
        }
    except Exception as e:
        logger.error(f"Failed to get property data: {e}")
        return {
            "success": False,
        }
    finally:
        session.close()

    return None

def set_property_data(db: SQLDB, address: str, data: dict[str, Any], scraped_now: bool) -> bool:
    session = db.Session()
    try:
        property_obj = session.get(Property, address) or Property(address=address, been_scraped=False)
        property_obj.data_blob = data
        property_obj.been_scraped = property_obj.been_scraped or scraped_now
        session.merge(property_obj)
        session.commit()
        return True
    except Exception as e:
        session.rollback()
        logger.error(f"Failed to set property data: {e}")
        return False
    finally:
        session.close()

    return False

def get_time_payed(db: SQLDB, client_email: str) -> tuple[datetime, datetime] | None:
    session = db.Session()
    try:
        select_query = text("""
            SELECT NOW(), last_paid_at
            FROM clients
            WHERE client_email = :client_email
        """)
        result = session.execute(select_query, {"client_email": client_email}).fetchone()
        if not result:
            logger.error(f"Expected 1 result, got {len(result)} for client_email: {client_email}")
            return None
        # Get current time using SQLAlchemy ORM
        current_time = session.execute(select(func.now())).scalar()
        print("current_time", type(current_time), current_time)
        print("now", type(result[0]), result[0])
        print("last_paid_at", type(result[1]), result[1])
        return result[0], result[1]
    except Exception as e:
        logger.error(f"Failed to get time payed: {e}")
        return None
    finally:
        session.close()
    return None

def get_client_by_email(db: SQLDB, email: str) -> Optional[Client]:
    """
    Retrieves a client from the database by their email address.
    
    Args:
        db: The SQLDB instance.
        email: The email address of the client to retrieve.
        
    Returns:
        The Client object if found, otherwise None.
    """
    session: Session = db.Session()
    try:
        client = session.query(Client).filter(Client.client_email == email).one_or_none()
        if client:
            logger.info(f"Found client: {client.client_email}")
        else:
            logger.info(f"No client found with email: {email}")
        return client
    except NoResultFound:
        logger.info(f"No client found with email: {email}")
        return None
    except SQLAlchemyError as e:
        logger.error(f"Database error while getting client by email: {e}")
        return None
    except Exception as e:
        logger.error(f"Unexpected error while getting client by email: {e}")
        return None
    finally:
        session.close()

def update_client_stripe_id(db: SQLDB, client_email: str, stripe_customer_id: str) -> bool:
    """
    Updates the stripe_customer_id for a given client.
    
    Args:
        db: The SQLDB instance.
        client_email: The email of the client to update.
        stripe_customer_id: The new stripe_customer_id.
        
    Returns:
        True if the update was successful, False otherwise.
    """
    session: Session = db.Session()
    try:
        client = session.query(Client).filter(Client.client_email == client_email).one()
        client.stripe_customer_id = stripe_customer_id
        session.commit()
        logger.info(f"Successfully updated stripe_customer_id for {client_email}")
        return True
    except NoResultFound:
        logger.error(f"Failed to update stripe_customer_id: client {client_email} not found.")
        return False
    except SQLAlchemyError as e:
        session.rollback()
        logger.error(f"Database error while updating stripe_customer_id for {client_email}: {e}")
        return False
    except Exception as e:
        session.rollback()
        logger.error(f"Unexpected error while updating stripe_customer_id for {client_email}: {e}")
        return False
    finally:
        session.close()

def is_duplicate_calendar_event(db: SQLDB, 
                               client_email: str,
                               summary: str,
                               event_date: Optional[datetime] = None) -> bool:
    """
    Check if a calendar event is a duplicate based on similar summary and same date.
    
    Args:
        db: Database instance
        client_email: Client's email address
        summary: Event summary to check
        event_date: Event date to check (can be start_time, start_date, etc.)
    
    Returns:
        True if a similar event exists, False otherwise
    """
    if not summary or not client_email:
        return False
        
    session = db.Session()
    try:
        # Normalize summary for comparison (lowercase, strip whitespace)
        normalized_summary = summary.lower().strip()
        
        # Query for events with similar summaries
        query = session.query(CalendarEvent).filter(
            CalendarEvent.client_email == client_email
        )
        
        existing_events = query.all()
        
        for event in existing_events:
            # Check for similar summary (case insensitive, basic similarity)
            existing_summary = (event.summary or "").lower().strip()
            
            # Simple similarity check - contains key words or exact match
            if (existing_summary == normalized_summary or 
                (len(normalized_summary) > 5 and normalized_summary in existing_summary) or
                (len(existing_summary) > 5 and existing_summary in normalized_summary)):
                
                # If summaries are similar, check date
                if event_date:
                    event_date_only = event_date.date() if hasattr(event_date, 'date') else event_date
                    
                    # Check against start_time date
                    if event.start_time:
                        existing_date = event.start_time.date()
                        if existing_date == event_date_only:
                            logger.info(f"Duplicate event found: '{summary}' on {event_date_only}")
                            return True
                    
                    # Check against start_date
                    if event.start_date:
                        existing_date = event.start_date.date() if hasattr(event.start_date, 'date') else event.start_date
                        if existing_date == event_date_only:
                            logger.info(f"Duplicate event found: '{summary}' on {event_date_only}")
                            return True
                else:
                    # If no date provided, just check summary similarity
                    logger.info(f"Duplicate event found based on summary: '{summary}'")
                    return True
        
        return False
        
    except Exception as e:
        logger.error(f"Error checking for duplicate calendar event: {e}")
        return False
    finally:
        session.close()


def add_calendar_event(db: SQLDB, 
                      client_email: str,
                      google_calendar_id: str,
                      google_event_id: str,
                      summary: str,
                      description: Optional[str] = None,
                      location: Optional[str] = None,
                      start_time: Optional[datetime] = None,
                      end_time: Optional[datetime] = None,
                      start_date: Optional[datetime] = None,
                      end_date: Optional[datetime] = None,
                      is_all_day: bool = False,
                      recurrence: Optional[str] = None,
                      notifications: Optional[str] = None,  # JSON string
                      source_email_id: Optional[str] = None,
                      source_thread_id: Optional[str] = None,
                      event_type: str = 'meeting') -> bool:
    """Add a calendar event to the database with duplicate checking."""
    
    # Check for duplicates before adding
    event_date = start_time or start_date
    if is_duplicate_calendar_event(db, client_email, summary, event_date):
        logger.info(f"Skipping duplicate calendar event: '{summary}' for {client_email}")
        return True  # Return True as the event "exists" (not an error)
    
    session = db.Session()
    try:
        event = CalendarEvent(
            client_email=client_email,
            google_calendar_id=google_calendar_id,
            google_event_id=google_event_id,
            summary=summary,
            description=description,
            location=location,
            start_time=start_time,
            end_time=end_time,
            start_date=start_date,
            end_date=end_date,
            is_all_day=is_all_day,
            recurrence=recurrence,
            notifications=notifications,  # Already a JSON string
            source_email_id=source_email_id,
            source_thread_id=source_thread_id,
            event_type=event_type
        )
        session.add(event)
        session.commit()
        logger.info(f"Successfully added calendar event: '{summary}' for {client_email}")
        return True
    except Exception as e:
        session.rollback()
        logger.error(f"Failed to add calendar event: {e}")
        return False
    finally:
        session.close()

def get_calendar_events(db: SQLDB, 
                       client_email: str,
                       start_date: Optional[datetime] = None,
                       end_date: Optional[datetime] = None,
                       event_type: Optional[str] = None) -> List[Dict[str, Any]]:
    """Get calendar events for a client within a date range."""
    session = db.Session()
    try:
        query = session.query(CalendarEvent).filter(CalendarEvent.client_email == client_email)
        
        if start_date:
            query = query.filter(
                (CalendarEvent.start_time >= start_date) |
                (CalendarEvent.start_date >= start_date)
            )
        
        if end_date:
            query = query.filter(
                (CalendarEvent.end_time <= end_date) |
                (CalendarEvent.end_date <= end_date)
            )
            
        if event_type:
            query = query.filter(CalendarEvent.event_type == event_type)
            
        events = query.all()
        
        return [{
            'id': event.id,
            'google_calendar_id': event.google_calendar_id,
            'google_event_id': event.google_event_id,
            'summary': event.summary,
            'description': event.description,
            'location': event.location,
            'start_time': event.start_time,
            'end_time': event.end_time,
            'start_date': event.start_date,
            'end_date': event.end_date,
            'is_all_day': event.is_all_day,
            'recurrence': event.recurrence,
            'notifications': event.notifications,
            'created_at': event.created_at,
            'updated_at': event.updated_at,
            'source_email_id': event.source_email_id,
            'source_thread_id': event.source_thread_id,
            'event_type': event.event_type
        } for event in events]
    except Exception as e:
        logger.error(f"Failed to get calendar events: {e}")
        return []
    finally:
        session.close()

def update_calendar_event(db: SQLDB, 
                         client_email: str,
                         google_event_id: str,
                         updated_data: Dict[str, Any]) -> bool:
    """Update a calendar event in the database."""
    session = db.Session()
    try:
        event = session.query(CalendarEvent).filter(
            CalendarEvent.client_email == client_email,
            CalendarEvent.google_event_id == google_event_id
        ).first()
        
        if not event:
            logger.error(f"Calendar event not found: {google_event_id}")
            return False
            
        for key, value in updated_data.items():
            if hasattr(event, key):
                setattr(event, key, value)
                
        session.commit()
        return True
    except Exception as e:
        session.rollback()
        logger.error(f"Failed to update calendar event: {e}")
        return False
    finally:
        session.close()

def delete_calendar_event(db: SQLDB, client_email: str, google_event_id: str) -> bool:
    """Delete a calendar event from the database."""
    session = db.Session()
    try:
        event = session.query(CalendarEvent).filter(
            CalendarEvent.client_email == client_email,
            CalendarEvent.google_event_id == google_event_id
        ).first()
        
        if not event:
            logger.error(f"Calendar event not found: {google_event_id}")
            return False
            
        session.delete(event)
        session.commit()
        return True
    except Exception as e:
        session.rollback()
        logger.error(f"Failed to delete calendar event: {e}")
        return False
    finally:
        session.close()

def get_calendar_events_by_thread(db: SQLDB, client_email: str, thread_id: str) -> List[Dict[str, Any]]:
    """Get all calendar events associated with an email thread."""
    session = db.Session()
    try:
        events = session.query(CalendarEvent).filter(
            CalendarEvent.client_email == client_email,
            CalendarEvent.source_thread_id == thread_id
        ).all()
        
        return [{
            'id': event.id,
            'google_calendar_id': event.google_calendar_id,
            'google_event_id': event.google_event_id,
            'summary': event.summary,
            'description': event.description,
            'location': event.location,
            'start_time': event.start_time,
            'end_time': event.end_time,
            'start_date': event.start_date,
            'end_date': event.end_date,
            'is_all_day': event.is_all_day,
            'recurrence': event.recurrence,
            'notifications': event.notifications,
            'created_at': event.created_at,
            'updated_at': event.updated_at,
            'source_email_id': event.source_email_id,
            'source_thread_id': event.source_thread_id,
            'event_type': event.event_type
        } for event in events]
    except Exception as e:
        logger.error(f"Failed to get calendar events by thread: {e}")
        return []
    finally:
        session.close()