#!/usr/bin/env python3
"""
Google Calendar Service Module

Core calendar operations for AI agent integration.
"""
import os
import logging
from datetime import datetime
from typing import Optional, Dict, Any, List, Union
from email.utils import parsedate_tz
from sqlalchemy.orm import Session

# Import Google Calendar libraries
try:
    from google.oauth2.credentials import Credentials
    from google.auth.transport.requests import Request
    from googleapiclient.discovery import build
    from googleapiclient.errors import HttpError
    GOOGLE_CALENDAR_AVAILABLE = True
except ImportError:
    Credentials = None
    Request = None
    build = None
    HttpError = Exception  # Use base Exception class as fallback
    GOOGLE_CALENDAR_AVAILABLE = False
    logger = logging.getLogger(__name__)
    logger.error("❌ Failed to import Google Calendar libraries. Please install them with: pip install google-api-python-client google-auth-httplib2 google-auth-oauthlib")

# Simple config path
TOKEN_PATH = "token.json"

logger = logging.getLogger(__name__)

from database.database import SQLDB
from database.database import CalendarEvent

class CalendarError(Exception):
    """Custom exception for calendar-related errors."""
    pass

class CalendarService:
    """Calendar service for managing Google Calendar events"""
    
    def __init__(self, token_path: str, db: SQLDB):
        """Initialize calendar service with token path and database"""
        self.db = db
        self.service = None
        
        if not GOOGLE_CALENDAR_AVAILABLE:
            raise CalendarError("Google Calendar libraries not available")
            
        try:
            if not os.path.exists(token_path):
                raise CalendarError(f"Token file not found at {token_path}")
                
            with open(token_path, 'r'):
                if Credentials is None:
                    raise CalendarError("Google Calendar credentials not available")
                    
                creds = Credentials.from_authorized_user_file(token_path, ['https://www.googleapis.com/auth/calendar'])
                
                if not creds or not creds.valid:
                    if creds and creds.expired and creds.refresh_token:
                        try:
                            if Request is None:
                                raise CalendarError("Google Calendar request not available")
                            creds.refresh(Request())
                        except Exception as e:
                            raise CalendarError(f"Failed to refresh credentials: {e}")
                    else:
                        raise CalendarError("Token is not valid or refreshable")
                    
                if build is None:
                    raise CalendarError("Google Calendar build function not available")
                    
                self.service = build('calendar', 'v3', credentials=creds)
                if not self.service:
                    raise CalendarError("Failed to build calendar service")
                    
                logger.info("✅ Calendar service initialized successfully")
        except Exception as e:
            logger.error(f"❌ Failed to initialize calendar service: {e}")
            raise CalendarError(str(e))

    def _get_timezone_from_email(self, email_data: Optional[Dict[str, Any]]) -> str:
        """Extract timezone from email data or default to UTC"""
        if not email_data or 'date' not in email_data:
            return 'UTC'
            
        try:
            parsed_date = parsedate_tz(email_data['date'])
            if parsed_date and parsed_date[-1] is not None:
                offset_hours = parsed_date[-1] // 3600
                timezone_map = {
                    -8: 'America/Los_Angeles', -7: 'America/Denver', -6: 'America/Chicago',
                    -5: 'America/New_York', 0: 'UTC', 1: 'Europe/London', 2: 'Europe/Berlin'
                }
                return timezone_map.get(offset_hours, 'UTC')
        except Exception:
            pass
        return 'UTC'

    def create_event(self, calendar_id: str, event_data: Dict[str, Any], 
                    is_all_day: bool = False, email_data: Optional[Dict[str, Any]] = None,
                    recurrence: Optional[str] = None,
                    notifications: Optional[List[Dict[str, Union[str, int]]]] = None,
                    location: Optional[str] = None,
                    attendees: Optional[List[str]] = None) -> Optional[str]:
        """Create a new calendar event
        
        Args:
            calendar_id: Calendar to create event in
            event_data: Basic event details (summary, description, etc.)
            is_all_day: Whether this is an all-day event
            email_data: Optional email metadata for timezone detection
            recurrence: Optional RRULE string for recurring events
            notifications: Optional list of notification settings
            location: Optional event location or meeting link
            attendees: Optional list of email addresses to invite
        """
        if not self.service:
            raise CalendarError("Calendar service not initialized")
            
        try:
            # Basic validation of required fields
            if is_all_day and 'date' not in event_data:
                raise CalendarError("Missing date for all-day event")
            elif not is_all_day and 'start_datetime' not in event_data:
                raise CalendarError("Missing start time for event")
            
            # Build event object
            event = {
                'summary': event_data.get('summary', 'Untitled Event'),
                'description': event_data.get('description', '')
            }
            
            # Handle datetime formatting
            if 'start_datetime' in event_data and 'end_datetime' in event_data:
                event['start'] = {
                    'dateTime': event_data['start_datetime'],
                    'timeZone': 'America/New_York'  # Use EST/EDT timezone
                }
                event['end'] = {
                    'dateTime': event_data['end_datetime'],
                    'timeZone': 'America/New_York'  # Use EST/EDT timezone
                }
            elif 'date' in event_data:
                event['start'] = {'date': event_data['date']}
                event['end'] = {'date': event_data['date']}
            
            # Add optional fields
            if location:
                event['location'] = location
                if 'meet.google.com' in location.lower():
                    event['conferenceData'] = {
                        'createRequest': {
                            'requestId': f"meet_{datetime.now().strftime('%Y%m%d_%H%M%S')}",
                            'conferenceSolutionKey': {'type': 'hangoutsMeet'}
                        }
                    }
            
            if recurrence:
                event['recurrence'] = [f'RRULE:{recurrence}']
            
            if notifications:
                overrides = [
                    {'method': n['method'], 'minutes': n['minutes']}
                    for n in notifications
                    if n.get('method') in ['email', 'popup'] and n.get('minutes')
                ]
                if overrides:
                    event['reminders'] = {'useDefault': False, 'overrides': overrides}
            
            # Add attendees if provided
            if attendees:
                event['attendees'] = [{'email': email, 'responseStatus': 'accepted'} for email in attendees]
                
            # Set full modification permissions for all users
            event['guestsCanModify'] = True
            event['guestsCanInviteOthers'] = True
            event['anyoneCanAddSelf'] = True
            
            # Set owner permissions
            event['organizer'] = {'self': True}
            
            try:
                logger.info(f"Creating calendar event with data: {event}")
                logger.info(f"Using calendar ID: {calendar_id}")
                
                result = self.service.events().insert(
                    calendarId=calendar_id,
                    body=event,
                    conferenceDataVersion=1 if 'conferenceData' in event else 0,
                    sendUpdates='none'  # Don't send invitation emails
                ).execute()
                
                event_id = result.get('id')
                logger.info(f"Successfully created calendar event with ID: {event_id}")
                
                return event_id
            except HttpError as e:
                logger.error(f"HttpError creating calendar event: {e}")
                if hasattr(e, 'resp') and hasattr(e.resp, 'status'):
                    if e.resp.status == 403:
                        raise CalendarError("Permission denied for calendar")
                    elif e.resp.status == 404:
                        raise CalendarError("Calendar not found")
                    elif e.resp.status == 429:
                        raise CalendarError("Rate limit exceeded - please try again later")
                raise CalendarError(f"Failed to create event: {str(e)}")
                    
        except Exception as e:
            logger.error(f"Failed to create event: {str(e)}")
            raise CalendarError(str(e))

    def get_or_create_calendar(self, client_email: str) -> str:
        """Get existing calendar ID or create a new calendar for the client.
        
        Args:
            client_email: Email of the client
            
        Returns:
            Calendar ID string
            
        Raises:
            CalendarError: If calendar operations fail
        """
        if not self.service:
            raise CalendarError("Calendar service not initialized")
            
        try:
            # First check if we have a calendar ID stored in database
            session: Session = self.db.Session()
            try:
                # Look for any calendar event for this client to get the calendar ID
                event = session.query(CalendarEvent).filter(
                    CalendarEvent.client_email == client_email
                ).order_by(CalendarEvent.created_at.desc()).first()
                
                if event and event.google_calendar_id:
                    return event.google_calendar_id
            finally:
                session.close()
            
            # If not in database, try to find in Google Calendar
            calendar_list = self.service.calendarList().list().execute()
            for calendar in calendar_list.get('items', []):
                summary = calendar.get('summary', '').lower()
                if f"calendar for {client_email}".lower() in summary:
                    # Found existing calendar, store ID in database
                    self._store_calendar_id(client_email, calendar['id'])
                    return calendar['id']
            
            # Calendar not found, create new one
            try:
                calendar = {
                    'summary': f"Calendar for {client_email}",
                    'timeZone': 'UTC'
                }
                created_calendar = self.service.calendars().insert(body=calendar).execute()
                if not created_calendar or not created_calendar.get('id'):
                    raise CalendarError("Failed to create calendar - no ID returned")
                
                # Set permissions
                rule = {
                    'scope': {
                        'type': 'user',
                        'value': client_email
                    },
                    'role': 'owner'
                }
                
                try:
                    self.service.acl().insert(calendarId=created_calendar['id'], body=rule).execute()
                    # Store new calendar ID in database
                    self._store_calendar_id(client_email, created_calendar['id'])
                    return created_calendar['id']
                except Exception as e:
                    # If setting permissions fails, delete the calendar and raise error
                    try:
                        self.service.calendars().delete(calendarId=created_calendar['id']).execute()
                    except Exception:
                        pass
                    raise CalendarError(f"Failed to set calendar permissions: {str(e)}")
                    
            except Exception as e:
                # Handle common error cases based on error message
                error_msg = str(e).lower()
                if any(msg in error_msg for msg in ["permission denied", "forbidden", "unauthorized"]):
                    raise CalendarError("Permission denied to create calendar")
                raise CalendarError(f"Failed to create calendar: {str(e)}")
                    
        except Exception as e:
            logger.error(f"Failed to get/create calendar: {str(e)}")
            raise CalendarError(str(e))

    def _store_calendar_id(self, client_email: str, calendar_id: str) -> None:
        """Store the calendar ID in the database for future lookup"""
        try:
            # Create a minimal calendar event to store the calendar ID
            event_data = {
                'summary': 'Calendar ID Reference',
                'description': 'This event is used to store the calendar ID',
                'date': datetime.now().strftime('%Y-%m-%d')
            }
            
            # Create a hidden event in the calendar
            event_id = self.create_event(
                calendar_id=calendar_id,
                event_data=event_data,
                is_all_day=True
            )
            
            if event_id:
                # Store in database using add_calendar_event helper
                from database.database_helpers import add_calendar_event
                add_calendar_event(
                    db=self.db,
                    client_email=client_email,
                    google_calendar_id=calendar_id,
                    google_event_id=event_id,
                    summary='Calendar ID Reference',
                    description='System event to store calendar ID',
                    start_date=datetime.now(),
                    end_date=datetime.now(),
                    is_all_day=True,
                    event_type='system'
                )
        except Exception as e:
            logger.error(f"Failed to store calendar ID: {e}")
            # Don't raise the error as this is a non-critical operation

    def update_event(self, calendar_id: str, event_id: str, event_data: Dict[str, Any],
                    is_all_day: bool = False, email_data: Optional[Dict[str, Any]] = None,
                    recurrence: Optional[str] = None,
                    attendees: Optional[List[str]] = None) -> Optional[str]:
        """Update an existing calendar event.
        
        Args:
            calendar_id: Calendar containing the event
            event_id: ID of the event to update
            event_data: Dictionary containing fields to update
            is_all_day: Whether this is an all-day event
            email_data: Optional email data for context
            recurrence: Optional recurrence rule (e.g. 'FREQ=WEEKLY;COUNT=10')
            attendees: Optional list of attendee email addresses
            
        Returns:
            Updated event ID if successful, None otherwise
        """
        if not self.service:
            raise CalendarError("Calendar service not initialized")
            
        try:
            # Get existing event first
            try:
                existing_event = self.service.events().get(
                    calendarId=calendar_id,
                    eventId=event_id
                ).execute()
            except Exception as e:
                error_msg = str(e).lower()
                if "not found" in error_msg:
                    raise CalendarError("Event not found")
                elif any(msg in error_msg for msg in ["permission denied", "forbidden", "unauthorized"]):
                    raise CalendarError("Permission denied to access event")
                raise CalendarError(f"Failed to get event: {str(e)}")
            
            # Build update object with only changed fields
            update_data = {}
            
            if 'summary' in event_data:
                update_data['summary'] = event_data['summary']
            if 'description' in event_data:
                update_data['description'] = event_data['description']
            if 'location' in event_data:
                update_data['location'] = event_data['location']
                
            # Handle date/time updates
            if is_all_day and 'date' in event_data:
                update_data['start'] = {'date': event_data['date']}
                update_data['end'] = {'date': event_data['date']}
            elif not is_all_day:
                timezone = self._get_timezone_from_email(email_data)
                if 'start_datetime' in event_data:
                    update_data['start'] = {
                        'dateTime': event_data['start_datetime'],
                        'timeZone': timezone
                    }
                if 'end_datetime' in event_data:
                    update_data['end'] = {
                        'dateTime': event_data['end_datetime'],
                        'timeZone': timezone
                    }
                    
            # Handle recurrence
            if recurrence:
                update_data['recurrence'] = [f'RRULE:{recurrence}']
                
            # Handle attendees
            if attendees is not None:
                update_data['attendees'] = [
                    {'email': email, 'responseStatus': 'accepted'} 
                    for email in attendees
                ]
            
            # Preserve existing reminders/notifications
            if 'reminders' in existing_event:
                update_data['reminders'] = existing_event['reminders']
            
            # Update the event
            updated_event = self.service.events().update(
                calendarId=calendar_id,
                eventId=event_id,
                body=update_data,
                sendUpdates='none'  # Don't send invitation emails
            ).execute()
            
            return updated_event.get('id')
            
        except Exception as e:
            logger.error(f"Failed to update event: {str(e)}")
            raise CalendarError(str(e))

    def delete_event(self, calendar_id: str, event_id: str) -> bool:
        """Delete a calendar event.
        
        Args:
            calendar_id: Calendar containing the event
            event_id: ID of the event to delete
            
        Returns:
            True if deletion was successful, False otherwise
        """
        if not self.service:
            raise CalendarError("Calendar service not initialized")
            
        try:
            self.service.events().delete(
                calendarId=calendar_id,
                eventId=event_id
            ).execute()
            return True
            
        except Exception as e:
            error_msg = str(e).lower()
            if "not found" in error_msg:
                logger.warning(f"Event {event_id} not found for deletion")
                return True  # Consider it successful if already gone
            elif any(msg in error_msg for msg in ["permission denied", "forbidden", "unauthorized"]):
                raise CalendarError("Permission denied to delete event")
            else:
                logger.error(f"Failed to delete event: {str(e)}")
                raise CalendarError(str(e))

if __name__ == '__main__':
    pass 