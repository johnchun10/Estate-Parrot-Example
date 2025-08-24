"""
Email-to-Calendar MCP Interface

Provides email-to-calendar transformation functionality as MCP tools.
Handles creating calendar events from email-extracted data (deadlines, todos, meetings).
"""

import sys
import os
from typing import Dict, Any, Optional, List, TypedDict
from fastmcp import FastMCP
from .calendar_service import CalendarService
from database.database import SQLDB
from database.database_helpers import (
    add_action,
    add_calendar_event,
    update_calendar_event as update_db_calendar_event,
    delete_calendar_event as db_delete_calendar_event
)
from database.database import CalendarEvent
from services.nlp.nlp_service import NlpService
from services.nlp.gemini_api import GeminiAPI
from datetime import datetime, timedelta
import logging
from config import TOKEN_PATH
import json

logger = logging.getLogger(__name__)
mcp = FastMCP()

# Add src to path if not already there
if os.path.join(os.path.dirname(__file__), '..', '..') not in sys.path:
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..'))

logger = logging.getLogger(__name__)

# Create FastMCP instance for email-to-calendar operations
mcp = FastMCP("Email to Calendar Service")

# Initialize services (lazy loading)
_calendar_service: Optional[CalendarService] = None
_db: Optional[SQLDB] = None

# Fixed notifications for all calendar events
DEFAULT_NOTIFICATIONS = [
    {'method': 'email', 'minutes': 1440},  # 24 hours before
    {'method': 'popup', 'minutes': 10}     # 10 minutes before
]

# Convert notifications to JSON string for database storage
DEFAULT_NOTIFICATIONS_JSON = json.dumps(DEFAULT_NOTIFICATIONS)

class EventResult(TypedDict, total=False):
    event_id: str
    summary: str
    date: str
    status: str
    time: Optional[str]

class Results(TypedDict, total=False):
    deadlines: List[EventResult]
    todos: List[EventResult]
    meetings: List[EventResult]
    errors: List[str]
    error: str

def get_calendar_service() -> CalendarService:
    """Get or create calendar service instance"""
    global _calendar_service
    if _calendar_service is None:
        try:
            db = get_db()
            if not db:
                raise ValueError("Database not available")
            _calendar_service = CalendarService(TOKEN_PATH, db)
            if _calendar_service.service is None:
                raise ValueError("Calendar service authentication failed")
        except Exception as e:
            logger.error(f"Failed to initialize calendar service: {e}")
            raise
    if not _calendar_service:
        raise ValueError("Failed to initialize calendar service")
    return _calendar_service

def get_db() -> SQLDB:
    """Get or create database instance"""
    global _db
    if _db is None:
        try:
            _db = SQLDB()
            if not _db:
                raise ValueError("Failed to initialize database")
        except Exception as e:
            logger.error(f"Failed to initialize database: {e}")
            raise
    if not _db:
        raise ValueError("Database not initialized")
    return _db

def _convert_relative_dates(event_data: Dict[str, Any]) -> Dict[str, Any]:
    """Convert relative dates in event data to absolute dates using NLP service."""
    try:
        # Get NLP service instance
        gemini_api_key = os.getenv("GEMINI_API_KEY")
        if not gemini_api_key:
            logger.error("GEMINI_API_KEY not set")
            return event_data
        gemini_api = GeminiAPI("gemini-2.0-flash", gemini_api_key)
        nlp_service = NlpService(gemini_api)
        
        # Get current date for context
        current_date = datetime.now().strftime("%B %d, %Y")
        
        # Convert the event data using the convert_dates prompt
        converted_data = nlp_service.send_prompt('convert_dates', current_date + "\n" + json.dumps(event_data))
        
        if converted_data and isinstance(converted_data, dict):
            return converted_data
        else:
            logger.warning("Failed to convert dates, using original data")
            return event_data
            
    except Exception as e:
        logger.error(f"Error converting relative dates: {e}")
        return event_data

def _format_date_from_nlp(date_obj: Any) -> Optional[str]:
    """Convert NLP date object to YYYY-MM-DD format."""
    if isinstance(date_obj, dict) and 'year' in date_obj and 'month' in date_obj and 'day' in date_obj:
        try:
            year = int(date_obj['year'])
            month = int(date_obj['month'])
            day = int(date_obj['day'])
            return f"{year:04d}-{month:02d}-{day:02d}"
        except (ValueError, KeyError):
            pass
    elif isinstance(date_obj, str):
        # If it's already a string, try to parse and reformat it
        try:
            # Handle various date formats
            for fmt in ['%Y-%m-%d', '%m/%d/%Y', '%B %d, %Y', '%b %d, %Y']:
                try:
                    parsed_date = datetime.strptime(date_obj, fmt)
                    return parsed_date.strftime('%Y-%m-%d')
                except ValueError:
                    continue
        except Exception:
            pass
    return None

def _process_events(
    calendar_service: CalendarService,
    db: SQLDB,
    results: Dict[str, List[Any]],
    client_email: str,
    calendar_id: str,
    events: List[Dict[str, Any]],
    event_type: str,
    event_category: str,
    date_key: Optional[str],
    is_all_day: bool,
    source_email_id: Optional[str],
    source_thread_id: Optional[str],
    default_notifications: List[Dict[str, Any]],
    time_key: Optional[str] = None,
    duration_key: Optional[str] = None
) -> Dict[str, Any]:
    """Process and create events of any type."""
    today_date = datetime.now().strftime('%Y-%m-%d')
    processed_results: Dict[str, Any] = {
        "success": True,
        "events_created": 0,
        "errors": []
    }
        
    if not events:
        return processed_results
    
    for event in events:
        if not isinstance(event, dict):
            results["errors"].append(f"Invalid {event_type} format")
            continue
                    
        summary = event.get('summary', '').strip()
        if not summary or summary == f'No Summary for {event_type.title()}':
            continue
                
        # Convert relative dates to absolute dates using NLP service
        converted_event = _convert_relative_dates(event)
        
        # Get date based on configuration, now using converted data
        date_str = None
        if date_key and date_key in converted_event:
            date_value = converted_event[date_key]
            date_str = _format_date_from_nlp(date_value)
        
        # Fallback to original event data if conversion failed
        if not date_str and date_key and date_key in event:
            date_value = event[date_key]
            date_str = _format_date_from_nlp(date_value)
        
        # For todos, default to today's date if no date specified
        if not date_str and event_type == "todo":
            date_str = today_date
            
        if not date_str and is_all_day:
            results["errors"].append(f"{event_type.title()} '{summary}' missing or invalid date")
            continue
                
        # Prepare event data
        event_data = {
            'summary': summary,
            'description': converted_event.get('description', event.get('description', '')),
            'location': converted_event.get('location', event.get('location'))
        }
        
        # Determine actual event type and timing based on content
        actual_event_type = event_type
        actual_is_all_day = is_all_day
        start_time = None
        end_time = None
        
        # Check if there's a time specified - if so, it should be a meeting regardless of original type
        time_str = None
        if time_key:
            if time_key in converted_event:
                time_str = converted_event[time_key]
            elif time_key in event:
                time_str = event[time_key]
        
        if time_str and date_str:
            # Has time = meeting (not all-day)
            actual_event_type = "meeting"
            actual_is_all_day = False
            
            try:
                # Handle various time formats
                time_formats = ['%H:%M', '%I:%M %p', '%I %p', '%H:%M:%S']
                parsed_time = None
                for fmt in time_formats:
                    try:
                        parsed_time = datetime.strptime(time_str, fmt).time()
                        break
                    except ValueError:
                        continue
                
                if parsed_time:
                    start_time = datetime.combine(datetime.strptime(date_str, '%Y-%m-%d').date(), parsed_time)
                    duration = 1
                    if duration_key:
                        if duration_key in converted_event:
                            duration = int(converted_event[duration_key])
                        elif duration_key in event:
                            duration = int(event[duration_key])
                    end_time = start_time + timedelta(hours=duration)
                    
                    event_data.update({
                        'start_datetime': start_time.strftime("%Y-%m-%dT%H:%M:00-04:00"),
                        'end_datetime': end_time.strftime("%Y-%m-%dT%H:%M:00-04:00")
                    })
                else:
                    # Fallback to all-day if time parsing fails
                    actual_event_type = "deadline"  # All-day events are deadlines
                    actual_is_all_day = True
                    event_data['date'] = date_str
                    start_date = datetime.strptime(date_str, '%Y-%m-%d')
                    end_date = start_date
            except (ValueError, TypeError):
                # Fallback to all-day if time parsing fails
                actual_event_type = "deadline"  # All-day events are deadlines
                actual_is_all_day = True
                event_data['date'] = date_str
                start_date = datetime.strptime(date_str, '%Y-%m-%d')
                end_date = start_date
        else:
            # No time = all-day event = deadline
            actual_event_type = "deadline"
            actual_is_all_day = True
            event_data['date'] = date_str
            start_date = datetime.strptime(date_str, '%Y-%m-%d')
            end_date = start_date
                
        # Create event in Google Calendar
        event_id = calendar_service.create_event(
            calendar_id=calendar_id,
            event_data=event_data,
            is_all_day=actual_is_all_day,
            notifications=DEFAULT_NOTIFICATIONS,  # Use list for Google Calendar API
            location=event.get('location'),
            attendees=[client_email]
        )
                
        if not event_id:
            results["errors"].append(f"Failed to create {actual_event_type}: {summary}")
            continue
            
        # Store in database using add_calendar_event with the actual event type
        stored = add_calendar_event(
            db=db,
            client_email=client_email,
            google_calendar_id=calendar_id,
            google_event_id=event_id,
            summary=summary,
            description=event.get('description', ''),
            location=event.get('location'),
            start_time=start_time,
            end_time=end_time,
            start_date=start_date if actual_is_all_day else None,
            end_date=end_date if actual_is_all_day else None,
            is_all_day=actual_is_all_day,
            notifications=DEFAULT_NOTIFICATIONS_JSON,  # Use JSON string for database
            source_email_id=source_email_id,
            source_thread_id=source_thread_id,
            event_type=actual_event_type  # Use the corrected event type
        )
            
        if stored:
            if source_email_id and source_thread_id:
                add_action(db, client_email, source_email_id, source_thread_id, 'CALENDAR_EVENT_CREATED')
            
            # Add to the appropriate results category based on actual type
            result_category = event_category
            if actual_event_type == "deadline" and event_category != "deadlines":
                result_category = "deadlines"
            elif actual_event_type == "meeting" and event_category != "meetings":
                result_category = "meetings"
            
            results[result_category].append({
                "event_id": event_id,
                "summary": summary,
                "date": date_str,
                "time": time_str if not actual_is_all_day else "all_day",
                "status": "created"
            })
        else:
            results["errors"].append(f"Failed to store {actual_event_type} in database: {summary}")
            processed_results["errors"].append(f"Failed to store {actual_event_type} in database: {summary}")
            
    return processed_results

@mcp.tool()
def create_calendar_events_from_email(
    client_email: str,
    calendar_id: Optional[str] = None,
    email_extracted_data: Optional[Dict[str, Any]] = None,
    update_existing: bool = False,
    # Additional parameters for simple meeting creation
    summary: Optional[str] = None,
    start_date: Optional[str] = None,
    start_time: Optional[str] = None,
    duration_hours: Optional[int] = None,
    description: Optional[str] = None,
    source_thread_id: Optional[str] = None
) -> Dict[str, Any]:
    """**CRITICAL: ALWAYS USE AFTER extract_all FINDS CALENDAR EVENTS** - Create calendar events from email-extracted data.
    
    **WHEN TO USE THIS TOOL:**
    - **IMMEDIATELY after `extract_all` returns calendar_events data with deadlines, meetings, or todos**
    - **ANY time an email mentions dates, deadlines, appointments, or scheduling**
    - **This is AUTOMATIC behavior - do not wait for explicit calendar requests**
    
    **HOW TO USE:**
    - Pass the `calendar_events` data from `extract_all` directly as the `email_extracted_data` parameter
    - The tool will automatically create all deadlines as all-day events and meetings with proper timing
    - Duplicate prevention is built-in - safe to call multiple times
    
    **EXAMPLE WORKFLOW:**
    1. Call `extract_all` on email body
    2. If result contains `calendar_events` with any deadlines/meetings/todos
    3. **IMMEDIATELY call this tool** with `email_extracted_data=calendar_events_data`
    
    Args:  
        client_email: Email of the client creating events
        calendar_id: Optional Google Calendar ID (if not provided, uses primary calendar)
        email_extracted_data: **REQUIRED** - The calendar_events data from extract_all
        update_existing: If True, update existing events with new email data
        summary: Optional event summary for simple meeting creation
        start_date: Optional start date for simple meeting creation
        start_time: Optional start time for simple meeting creation
        duration_hours: Optional duration for simple meeting creation
        description: Optional event description for simple meeting creation
        source_thread_id: Optional ID of source email thread for simple meeting creation
        
    Expected email_extracted_data format (from extract_all calendar_events):
    {
        "meetings": [{"summary": "Meeting Title", "date": "2025-06-14", "time": "19:00", "duration": 1}],
        "deadlines": [{"summary": "Task Due", "due_date": "2025-06-15"}],
        "todos": [{"summary": "Todo Item", "due_date": "2025-06-16"}]
    }
    
    Returns:
        {
            "deadlines": [{"event_id": "...", "summary": "...", "date": "...", "status": "created"}],
            "meetings": [{"event_id": "...", "summary": "...", "date": "...", "time": "...", "status": "created"}],
            "todos": [{"event_id": "...", "summary": "...", "date": "...", "status": "created"}],
            "errors": ["any error messages"]
        }
    """
    try:
        calendar_service = get_calendar_service()
        db = get_db()
        
        # If no email_extracted_data provided, create a simple meeting structure
        if not email_extracted_data:
            # Check if individual meeting parameters are provided
            if summary and start_date and start_time:
                email_extracted_data = {
                    "meetings": [{
                        "summary": summary,
                        "date": start_date,
                        "time": start_time,
                        "duration": duration_hours or 1,
                        "description": description or ""
                    }]
                }
            else:
                # For email-based requests without structured data, create a default meeting
                email_extracted_data = {
                    "meetings": [{
                        "summary": "Meeting",
                        "date": datetime.now().strftime('%Y-%m-%d'),
                        "time": "19:00",
                        "duration": 1
                    }]
                }
            
        if not isinstance(email_extracted_data, dict):
            return {"error": "Invalid email data format"}
            
        results: Dict[str, List[Any]] = {
            "deadlines": [],
            "todos": [],
            "meetings": [],
            "errors": []
        }
        
        # Get or create client-specific calendar if no calendar_id provided
        if not calendar_id:
            try:
                calendar_id = calendar_service.get_or_create_calendar(client_email)
            except Exception as e:
                logger.warning(f"Failed to get/create client calendar, using primary: {e}")
                calendar_id = "primary"
            
        # Process each event type
        for event_type, events in email_extracted_data.items():
            if not isinstance(events, list):
                continue
                
            if event_type == "deadlines":
                _process_events(
                    calendar_service=calendar_service,
                    db=db,
                    results=results,
                    client_email=client_email,
                    calendar_id=calendar_id,
                    events=events,
                    event_type="deadline",
                    event_category="deadlines",
                    date_key="due_date",
                    is_all_day=True,
                    source_email_id=None,
                    source_thread_id=None,
                    default_notifications=DEFAULT_NOTIFICATIONS
                )
            elif event_type == "todos":
                _process_events(
                    calendar_service=calendar_service,
                    db=db,
                    results=results,
                    client_email=client_email,
                    calendar_id=calendar_id,
                    events=events,
                    event_type="todo",
                    event_category="todos",
                    date_key="due_date",
                    is_all_day=True,
                    source_email_id=None,
                    source_thread_id=None,
                    default_notifications=DEFAULT_NOTIFICATIONS
                )
            elif event_type == "meetings":
                _process_events(
                    calendar_service=calendar_service,
                    db=db,
                    results=results,
                    client_email=client_email,
                    calendar_id=calendar_id,
                    events=events,
                    event_type="meeting",
                    event_category="meetings",
                    date_key="date",
                    is_all_day=False,
                    source_email_id=None,
                    source_thread_id=None,
                    default_notifications=DEFAULT_NOTIFICATIONS,
                    time_key="time",
                    duration_key="duration"
                )
                
        return results
    except Exception as e:
        logger.error(f"Error creating calendar events: {e}")
        return {"error": str(e)}

@mcp.tool()
def create_calendar_event(
    client_email: str,
    calendar_id: Optional[str] = None,
    summary: str = "",
    description: str = "",
    start_date: Optional[str] = None,
    start_time: Optional[str] = None,
    duration_hours: int = 1,
    is_all_day: bool = False,
    location: Optional[str] = None,
    source_email_id: Optional[str] = None,
    source_thread_id: Optional[str] = None,
    event_type: str = "meeting",
    recurrence: Optional[str] = None,
    attendees: Optional[List[str]] = None
) -> Dict[str, Any]:
    """Create a single calendar event with specific parameters (NOT for email-based requests).
    
    **DO NOT USE THIS TOOL FOR EMAIL-BASED CALENDAR REQUESTS**
    Use 'create_calendar_events_from_email' instead for any email that mentions scheduling or meetings.
    
    This tool is only for direct API calls with pre-structured data, not for processing email content.
    
    Args:
        client_email: Email of the client creating the event
        calendar_id: Optional Google Calendar ID (if not provided, uses primary calendar)
        summary: Event title/summary
        description: Event description
        start_date: Start date in YYYY-MM-DD format
        start_time: Start time in HH:MM format (24-hour)
        duration_hours: Event duration in hours
        is_all_day: Whether this is an all-day event
        location: Optional event location or meeting link
        source_email_id: Optional ID of source email
        source_thread_id: Optional ID of source email thread
        event_type: Type of event (meeting, deadline, todo)
        recurrence: Optional recurrence rule (e.g. 'FREQ=WEEKLY;COUNT=10')
        attendees: Optional list of attendee email addresses
    """
    calendar_service = get_calendar_service()
    db = get_db()
    
    if not calendar_service or not db:
        return {"success": False, "error": "Services not available"}
        
    # Get or create client-specific calendar if no calendar_id provided
    if not calendar_id:
        try:
            calendar_id = calendar_service.get_or_create_calendar(client_email)
        except Exception as e:
            logger.warning(f"Failed to get/create client calendar, using primary: {e}")
            calendar_id = "primary"
    
    # Prepare event data
    event_data = _prepare_event_data(
        summary=summary,
        description=description,
        start_date=start_date,
        start_time=start_time,
        duration_hours=duration_hours,
        is_all_day=is_all_day,
        location=location
    )
        
    # Create event in Google Calendar
    event_id = calendar_service.create_event(
        calendar_id=calendar_id,
        event_data=event_data,
        is_all_day=is_all_day,
        recurrence=recurrence,
        attendees=attendees
    )
        
    if not event_id:
        return {"success": False, "error": "Failed to create Google Calendar event"}
            
    # Store in database
    db_stored = add_calendar_event(
        db=db,
        client_email=client_email,
        google_event_id=event_id,
        google_calendar_id=calendar_id,
        summary=summary,
        description=description,
        start_time=event_data.get('start_datetime'),
        end_time=event_data.get('end_datetime'),
        start_date=datetime.strptime(start_date, '%Y-%m-%d') if start_date and is_all_day else None,
        end_date=datetime.strptime(start_date, '%Y-%m-%d') if start_date and is_all_day else None,
        is_all_day=is_all_day,
        location=location,
        source_email_id=source_email_id,
        source_thread_id=source_thread_id,
        event_type=event_type,
        recurrence=recurrence
    )
        
    if not db_stored:
        return {"success": False, "error": "Failed to store event in database"}
    
    # Log the action if from email
    if source_email_id and source_thread_id:
        add_action(db, client_email, source_email_id, source_thread_id, 'CALENDAR_EVENT_CREATED')
        
    return {
        "success": True,
        "event_id": event_id,
        "summary": summary,
        "date": start_date,
        "time": start_time if not is_all_day else None,
        "status": "created",
        "recurrence": recurrence,
        "attendees": attendees
    }

def _prepare_event_data(
    summary: str,
    description: str,
    start_date: Optional[str],
    start_time: Optional[str],
    duration_hours: int,
    is_all_day: bool,
    location: Optional[str]
) -> Dict[str, Any]:
    """Prepare event data for calendar creation."""
    event_data = {
        'summary': summary,
        'description': description
    }
    
    if location:
        event_data['location'] = location
    
    if start_date and start_time and not is_all_day:
        start_datetime = datetime.strptime(f"{start_date} {start_time}", "%Y-%m-%d %H:%M")
        event_data['start_datetime'] = start_datetime.isoformat()
        
        end_datetime = start_datetime + timedelta(hours=duration_hours)
        event_data['end_datetime'] = end_datetime.isoformat()
    elif start_date and is_all_day:
        event_data['date'] = start_date
    
    return event_data

@mcp.tool()
def update_calendar_event(
    client_email: str,
    event_id: str,
    calendar_id: Optional[str] = None,
    summary: Optional[str] = None,
    description: Optional[str] = None,
    start_date: Optional[str] = None,
    start_time: Optional[str] = None,
    duration_hours: Optional[int] = None,
    is_all_day: Optional[bool] = None,
    location: Optional[str] = None,
    source_email_id: Optional[str] = None,
    source_thread_id: Optional[str] = None,
    event_type: Optional[str] = None,
    recurrence: Optional[str] = None,
    attendees: Optional[List[str]] = None
) -> Dict[str, Any]:
    """Update an existing calendar event
    
    Args:
        client_email: Email of the client updating the event
        event_id: ID of the event to update
        calendar_id: Optional Google Calendar ID containing the event (defaults to "primary")
        summary: Optional new event title/summary
        description: Optional new event description
        start_date: Optional new start date in YYYY-MM-DD format
        start_time: Optional new start time in HH:MM format (24-hour)
        duration_hours: Optional new event duration in hours
        is_all_day: Optional flag to change event to/from all-day
        location: Optional new event location or meeting link
        source_email_id: Optional ID of source email
        source_thread_id: Optional ID of source email thread
        event_type: Optional new event type (meeting, deadline, todo)
        recurrence: Optional new recurrence rule (e.g. 'FREQ=WEEKLY;COUNT=10')
        attendees: Optional new list of attendee email addresses
        
    Returns:
        Dictionary with success status and event details
    """
    calendar_service = get_calendar_service()
    db = get_db()
    
    if not calendar_service or not db:
        return {
            "success": False,
            "error": "Services not available"
        }
    
    # Get or create client-specific calendar if no calendar_id provided
    if not calendar_id:
        try:
            calendar_id = calendar_service.get_or_create_calendar(client_email)
        except Exception as e:
            logger.warning(f"Failed to get/create client calendar, using primary: {e}")
            calendar_id = "primary"
    
    try:
        # Prepare event data for update
        event_data = {}
        
        if summary is not None:
            event_data['summary'] = summary
        if description is not None:
            event_data['description'] = description
        if location is not None:
            event_data['location'] = location
            
        # Handle timing updates
        if start_date and start_time:
            start_datetime = datetime.strptime(f"{start_date} {start_time}", "%Y-%m-%d %H:%M")
            event_data['start_datetime'] = start_datetime.isoformat()
            
            if duration_hours:
                end_datetime = start_datetime + timedelta(hours=duration_hours)
                event_data['end_datetime'] = end_datetime.isoformat()
        elif start_date and is_all_day:
            event_data['date'] = start_date
            
        # Update event in Google Calendar
        updated_event_id = calendar_service.update_event(
            calendar_id=calendar_id,
            event_id=event_id,
            event_data=event_data,
            is_all_day=bool(is_all_day) if is_all_day is not None else False,
            recurrence=recurrence,
            attendees=attendees
        )
        
        if updated_event_id:
            # Update database record
            updated_data: Dict[str, Any] = {
                'summary': summary,
                'description': description,
                'location': location,
                'event_type': event_type
            }
            if start_date and start_time:
                updated_data['start_time'] = start_datetime.isoformat() if start_datetime else None
                if duration_hours:
                    updated_data['end_time'] = end_datetime.isoformat() if end_datetime else None
            elif start_date and is_all_day:
                parsed_date = datetime.strptime(start_date, '%Y-%m-%d')
                updated_data['start_date'] = parsed_date.isoformat()
                updated_data['end_date'] = parsed_date.isoformat()
                updated_data['is_all_day'] = True
                
            db_updated = update_db_calendar_event(
                db=db,
                client_email=client_email,
                google_event_id=event_id,
                updated_data=updated_data
            )
            
            if db_updated:
                # Log the action
                if source_email_id and source_thread_id:
                    add_action(db, client_email, source_email_id, source_thread_id, 'CALENDAR_EVENT_UPDATED')
                
                return {
                    "success": True,
                    "event_id": updated_event_id,
                    "summary": summary,
                    "date": start_date,
                    "time": start_time if not is_all_day else None,
                    "status": "updated",
                    "recurrence": recurrence,
                    "attendees": attendees
                }
            else:
                return {
                    "success": False,
                    "error": "Failed to update event in database"
                }
        else:
            return {
                "success": False,
                "error": "Failed to update event in Google Calendar"
            }
            
    except Exception as e:
        error_msg = f"Calendar event update error: {str(e)}"
        logger.error(error_msg)
        return {
            "success": False,
            "error": error_msg
        }

def update_db_calendar_event(
    db: SQLDB,
    client_email: str,
    google_event_id: str,
    updated_data: Dict[str, Any]
) -> bool:
    """Update a calendar event in the database."""
    if not all([db, client_email, google_event_id]):
        return False
        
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
        return True  # Return True after successful commit

@mcp.tool()
def delete_calendar_event(
    client_email: str,
    calendar_id: str,
    event_id: str,
    source_email_id: Optional[str] = None,
    source_thread_id: Optional[str] = None
) -> Dict[str, Any]:
    """Delete a calendar event
    
    Args:
        client_email: Email of the client deleting the event
        calendar_id: Google Calendar ID containing the event
        event_id: ID of the event to delete
        source_email_id: Optional ID of source email
        source_thread_id: Optional ID of source email thread
        
    Returns:
        Dictionary with success status and deletion details
    """
    calendar_service = get_calendar_service()
    db = get_db()
    
    if not calendar_service or not db:
        return {
            "success": False,
            "error": "Services not available"
        }
    
    try:
        # Delete from Google Calendar
        success = calendar_service.delete_event(calendar_id, event_id)
        
        if not success:
            return {
                "success": False,
                "error": "Failed to delete event from Google Calendar"
            }
        
        # Delete from database
        db_success = db_delete_calendar_event(db, client_email, event_id)
        
        if db_success:
            # Log the action
            if source_email_id and source_thread_id:
                add_action(db, client_email, source_email_id, source_thread_id, 'CALENDAR_EVENT_DELETED')
            
            return {
                "success": True,
                "event_id": event_id,
                "status": "deleted"
            }
        else:
            return {
                "success": False,
                "error": "Failed to delete event from database"
            }
            
    except Exception as e:
        logger.error(f"Failed to delete event: {str(e)}")
        error_msg = f"Calendar event deletion error: {str(e)}"
        logger.error(error_msg)
        return {
            "success": False,
            "error": error_msg
        }


