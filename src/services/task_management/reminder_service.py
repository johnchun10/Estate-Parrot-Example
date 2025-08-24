#!/usr/bin/env python3
"""
Deadline Reminder Email Tool

Core module for sending morning deadline reminder emails to clients.

SCHEDULING:
This tool is designed to be triggered by external schedulers:
- Google Cloud Scheduler (production): Calls /send-deadlines endpoint daily
- Cron jobs (alternative): Can call the endpoint or run the tool directly
- Manual testing: Set DEADLINE_REMINDER_TEST_EMAIL environment variable

The tool does NOT run automatically on server startup - it only runs when:
1. The /send-deadlines endpoint is called (recommended)
2. The tool is executed directly via tool manager
"""

import base64
import logging
import os
from datetime import datetime, date, timedelta
from typing import Any, List, Dict
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

from googleapiclient.errors import HttpError
from sqlalchemy.orm import Session
from sqlalchemy import func

from database.database import CalendarEvent, Client

logger = logging.getLogger(__name__)


class DeadlineEmailTool:
    """
    Tool for sending daily deadline reminders to clients whose deadlines are stored in a SQL database.
    
    Follows a structure similar to PerplexityPropertyScraper: initialization loads template and ensures directories,
    helper methods handle fetching data and composing emails, and a public run() method ties everything together.
    """

    def __init__(self, sql_db: Any, gmail_service: Any, email_template_path: str):
        """
        Initialize the DeadlineEmailTool.

        Args:
            sql_db: Database connection instance
            gmail_service: Gmail service instance for sending emails
            email_template_path: Path to the HTML email template file
        """
        self.sql_db = sql_db
        self.gmail_service = gmail_service
        self.template_html = self._load_template(email_template_path)

        # Ensure an output folder exists (for logging or artifacts if needed)
        self._ensure_output_folder("deadline_output")

    def _ensure_output_folder(self, folder_name: str):
        """
        Ensure the output folder exists.
        """
        if not os.path.exists(folder_name):
            os.makedirs(folder_name)

    def _load_template(self, path: str) -> str:
        """
        Load the HTML template from the given file path.

        Args:
            path: Path to the HTML template file

        Returns:
            The HTML template as a string
        """
        try:
            with open(path, 'r', encoding='utf-8') as f:
                return f.read()
        except Exception as e:
            logger.error(f"Failed to load email template from {path}: {e}")
            return "<html><body><p>Error loading template</p></body></html>"

    def _fetch_all_clients(self) -> List[Dict[str, str]]:
        """
        Fetch all clients from the database that have valid email addresses.

        Returns:
            List of dicts with client_email and email fields
        """
        session: Session = self.sql_db.Session()
        try:
            clients = session.query(Client).filter(
                Client.client_email.isnot(None),
                Client.client_email != ''
            ).all()
            
            return [{"client_email": client.client_email, "email": client.client_email} for client in clients]
        except Exception as e:
            logger.error(f"Failed to fetch clients: {e}")
            return []
        finally:
            session.close()

    def _fetch_client_events(self, client_email: str, cutoff_date: date) -> List[Dict[str, Any]]:
        """
        Fetch all calendar events for a given client with date >= cutoff_date.

        Args:
            client_email: The client_email to query
            cutoff_date: Date object representing the cutoff (inclusive)

        Returns:
            List of dicts: [{ "summary": ..., "due_date": "YYYY-MM-DD", "status": ..., "event_type": ... }, ...]
        """
        session: Session = self.sql_db.Session()
        try:
            # Query for all calendar events (deadlines, meetings, todos)
            events = session.query(CalendarEvent).filter(
                CalendarEvent.client_email == client_email,
                (
                    (CalendarEvent.start_time.isnot(None) & (func.date(CalendarEvent.start_time) >= cutoff_date)) |
                    (CalendarEvent.start_date.isnot(None) & (func.date(CalendarEvent.start_date) >= cutoff_date))
                )
            ).order_by(
                CalendarEvent.start_time.asc().nullslast(),
                CalendarEvent.start_date.asc().nullslast()
            ).all()
            
            results = []
            for event in events:
                # Use start_time if available, otherwise start_date
                if event.start_time:
                    due_str = event.start_time.date().isoformat()
                    time_str = event.start_time.strftime("%H:%M") if not event.is_all_day else None
                elif event.start_date:
                    due_str = event.start_date.date().isoformat()
                    time_str = None
                else:
                    due_str = cutoff_date.isoformat()
                    time_str = None
                    
                results.append({
                    "summary": event.summary or "",
                    "due_date": due_str,
                    "time": time_str,
                    "event_type": event.event_type or "event",
                    "is_all_day": event.is_all_day,
                    "status": "upcoming"
                })
            return results
        except Exception as e:
            logger.error(f"Failed to fetch calendar events: {e}")
            return []
        finally:
            session.close()

    def _fetch_todays_events(self, client_email: str, today: date) -> List[Dict[str, Any]]:
        """Fetch events happening specifically today."""
        session: Session = self.sql_db.Session()
        try:
            events = session.query(CalendarEvent).filter(
                CalendarEvent.client_email == client_email,
                (
                    (CalendarEvent.start_time.isnot(None) & (func.date(CalendarEvent.start_time) == today)) |
                    (CalendarEvent.start_date.isnot(None) & (func.date(CalendarEvent.start_date) == today))
                )
            ).order_by(
                CalendarEvent.start_time.asc().nullslast(),
                CalendarEvent.start_date.asc().nullslast()
            ).all()
            
            results = []
            for event in events:
                if event.start_time:
                    due_str = event.start_time.date().isoformat()
                    time_str = event.start_time.strftime("%H:%M") if not event.is_all_day else None
                elif event.start_date:
                    due_str = event.start_date.date().isoformat()
                    time_str = None
                else:
                    due_str = today.isoformat()
                    time_str = None
                    
                results.append({
                    "summary": event.summary or "",
                    "due_date": due_str,
                    "time": time_str,
                    "event_type": event.event_type or "event",
                    "is_all_day": event.is_all_day,
                    "status": "upcoming"
                })
            return results
        except Exception as e:
            logger.error(f"Failed to fetch today's events: {e}")
            return []
        finally:
            session.close()

    def _fetch_upcoming_events(self, client_email: str, today: date) -> List[Dict[str, Any]]:
        """Fetch events in the next 7 days (excluding today)."""
        tomorrow = today + timedelta(days=1)
        week_from_today = today + timedelta(days=7)
        
        session: Session = self.sql_db.Session()
        try:
            events = session.query(CalendarEvent).filter(
                CalendarEvent.client_email == client_email,
                (
                    (CalendarEvent.start_time.isnot(None) & 
                     (func.date(CalendarEvent.start_time) >= tomorrow) &
                     (func.date(CalendarEvent.start_time) <= week_from_today)) |
                    (CalendarEvent.start_date.isnot(None) & 
                     (func.date(CalendarEvent.start_date) >= tomorrow) &
                     (func.date(CalendarEvent.start_date) <= week_from_today))
                )
            ).order_by(
                CalendarEvent.start_time.asc().nullslast(),
                CalendarEvent.start_date.asc().nullslast()
            ).all()
            
            results = []
            for event in events:
                if event.start_time:
                    due_str = event.start_time.date().isoformat()
                    time_str = event.start_time.strftime("%H:%M") if not event.is_all_day else None
                elif event.start_date:
                    due_str = event.start_date.date().isoformat()
                    time_str = None
                else:
                    continue  # Skip events without dates
                    
                results.append({
                    "summary": event.summary or "",
                    "due_date": due_str,
                    "time": time_str,
                    "event_type": event.event_type or "event",
                    "is_all_day": event.is_all_day,
                    "status": "upcoming"
                })
            return results
        except Exception as e:
            logger.error(f"Failed to fetch upcoming events: {e}")
            return []
        finally:
            session.close()

    def _compose_events_html(self, events: List[Dict[str, Any]], today: date, is_todays_events: bool = False) -> str:
        """
        Given a list of event dicts, produce the HTML <li>...</li> fragment.

        Args:
            events: List of events from _fetch_client_events
            today: Current date object
            is_todays_events: True if these are today's events, False if upcoming events

        Returns:
            A single string containing <li> elements (or a "no active events" placeholder)
        """
        if not events:
            return "<li class=\"no-items\">No upcoming events.</li>"

        html_list = ""
        for event in events:
            summary = event["summary"] or "No summary"
            due_date_str = event["due_date"]
            event_type = event.get("event_type", "event").title()
            time_str = event.get("time")
            is_all_day = event.get("is_all_day", False)

            # Create event type badge
            type_badge = f"<span class=\"event-type\">[{event_type}]</span> "

            # Build the complete line
            if is_todays_events:
                # For today's events: [Type] Summary (time in 12-hour format if available)
                if time_str and not is_all_day:
                    # Convert 24-hour to 12-hour format
                    try:
                        time_obj = datetime.strptime(time_str, "%H:%M")
                        time_12hr = time_obj.strftime("%I:%M %p").lstrip('0')
                        html_list += f"<li>{type_badge}<strong>{summary}</strong> at {time_12hr}</li>"
                    except ValueError:
                        html_list += f"<li>{type_badge}<strong>{summary}</strong> at {time_str}</li>"
                else:
                    # All-day event or no time - just show summary
                    html_list += f"<li>{type_badge}<strong>{summary}</strong></li>"
            else:
                # For upcoming events: [Type] Summary - Day of week (time in 12-hour format if available)
                try:
                    event_date = datetime.strptime(due_date_str, "%Y-%m-%d")
                    day_of_week = event_date.strftime("%A")  # Full day name (Monday, Tuesday, etc.)
                    
                    if time_str and not is_all_day:
                        # Convert 24-hour to 12-hour format
                        try:
                            time_obj = datetime.strptime(time_str, "%H:%M")
                            time_12hr = time_obj.strftime("%I:%M %p").lstrip('0')
                            html_list += f"<li>{type_badge}<strong>{summary}</strong> - {day_of_week} at {time_12hr}</li>"
                        except ValueError:
                            html_list += f"<li>{type_badge}<strong>{summary}</strong> - {day_of_week} at {time_str}</li>"
                    else:
                        # All-day event - just show day of week
                        html_list += f"<li>{type_badge}<strong>{summary}</strong> - {day_of_week}</li>"
                except ValueError:
                    # Fallback if date parsing fails
                    html_list += f"<li>{type_badge}<strong>{summary}</strong> - {due_date_str}</li>"

        return html_list

    def _send_email(self, service: Any, recipient_email: str, subject: str, html_body: str) -> None:
        """
        Send a single HTML email via Gmail API.

        Args:
            service: Authenticated Gmail API service
            recipient_email: Destination email address
            subject: Email subject line
            html_body: HTML content of the email
        """
        try:
            message = MIMEMultipart("alternative")
            message["To"] = recipient_email
            message["Subject"] = subject
            message.attach(MIMEText(html_body, "html"))

            raw_message = base64.urlsafe_b64encode(message.as_bytes()).decode()
            body = {"raw": raw_message}

            sent = service.users().messages().send(userId="me", body=body).execute()
            logger.info(f"Sent to {recipient_email}: Message ID {sent.get('id')}")
        except HttpError as error:
            logger.error(f"Failed to send email to {recipient_email}: {error}")
        except Exception as e:
            logger.error(f"Unexpected error sending email to {recipient_email}: {e}", exc_info=True)

    def run(self) -> int:
        """
        Public method to fetch all clients, get their deadlines, compose HTML, and send emails.
        Should be invoked once daily (e.g., by a scheduler).
        
        Returns:
            Number of reminders sent
        """
        operation_id = f"send_deadlines_{datetime.now().strftime('%H%M%S')}"
        logger.info(f"[{operation_id}] Starting deadline reminder run.")

        today = datetime.now().date()
        today + timedelta(days=7)
        service = self.gmail_service.api
        reminders_sent = 0

        # Check for test email from environment variable
        # When None/empty, sends to all clients; when set, sends only to that email for testing
        test_email = os.getenv("DEADLINE_REMINDER_TEST_EMAIL")

        # 1) Fetch all clients or just the test client
        try:
            if test_email:
                clients = [{"client_email": test_email, "email": test_email}]
                logger.info(f"[{operation_id}] Running test for client: {test_email}")
            else:
                clients = self._fetch_all_clients()
                logger.info(f"[{operation_id}] Retrieved {len(clients)} clients.")
        except Exception as e:
            logger.error(f"[{operation_id}] Error fetching clients: {e}", exc_info=True)
            return 0

        if not clients:
            logger.info(f"[{operation_id}] No clients found, aborting run.")
            return 0

        # 2) Iterate over clients
        for client in clients:
            client_email = client["client_email"]

            # Skip invalid emails
            if not client_email or "@" not in client_email:
                logger.warning(f"[{operation_id}] Skipping client {client_email}: invalid email '{client_email}'.")
                continue

            # 3) Fetch TODAY'S events and UPCOMING events
            try:
                todays_events = self._fetch_todays_events(client_email, today)
                upcoming_events = self._fetch_upcoming_events(client_email, today)
            except Exception as e:
                logger.error(f"[{operation_id}] Error fetching events for {client_email}: {e}", exc_info=True)
                continue

            # 4) Compose HTML fragments for each section
            todays_html = self._compose_events_html(todays_events, today, True)
            upcoming_html = self._compose_events_html(upcoming_events, today, False)

            # 5) Fill in template
            client_name = client_email.split("@")[0]
            final_html = self.template_html.replace("[Client Name/User]", client_name)
            final_html = final_html.replace("<!-- Placeholder for today's deadlines -->", todays_html)
            final_html = final_html.replace("<!-- Placeholder for upcoming deadlines -->", upcoming_html)

            # 6) Send the email
            subject = f"Daily Calendar Reminder - {today.strftime('%Y-%m-%d')}"
            self._send_email(service, client_email, subject, final_html)
            reminders_sent += 1

        logger.info(f"[{operation_id}] Completed deadline reminder run. Sent {reminders_sent} reminders.")
        return reminders_sent

    def _fetch_client_deadlines_for_date(self, client_email: str, start_date: date, end_date: date) -> List[Dict[str, Any]]:
        """
        Fetch deadlines for a given client within a specific date range.
        """
        session: Session = self.sql_db.Session()
        try:
            deadlines = session.query(CalendarEvent).filter(
                CalendarEvent.client_email == client_email,
                CalendarEvent.event_type == 'deadline',
                CalendarEvent.start_time >= start_date,
                CalendarEvent.start_time <= end_date
            ).order_by(CalendarEvent.start_time.asc()).all()
            
            # Convert result to list of dicts
            results = []
            for deadline in deadlines:
                results.append({
                    'summary': deadline.summary,
                    'description': deadline.description,
                    'due_datetime': deadline.start_time,
                    'status': 'ongoing'  # Default status since CalendarEvent doesn't have status column
                })
                
            return results
        except Exception as e:
            logger.error(f"Failed to fetch deadlines: {e}")
            return []
        finally:
            session.close()

    def _compose_deadlines_html_format(self, deadlines: List[Dict[str, Any]], today: date, is_today: bool = False) -> str:
        """
        Compose HTML for deadlines with proper formatting.
        """
        if not deadlines:
            return "<li class=\"no-items\">No active deadlines.</li>"

        html_list = ""
        for d in deadlines:
            summary = d.get("summary", "No summary")
            due_datetime = d.get("due_datetime")
            status = d.get("status", "ongoing")

            # Format the date
            if due_datetime:
                if isinstance(due_datetime, datetime):
                    date_display = due_datetime.strftime("%Y-%m-%d")
                    if due_datetime.date() == today:
                        date_display += " (Today)"
                    elif due_datetime.date() < today:
                        date_display += " (Late)"
                else:
                    date_display = str(due_datetime)
            else:
                date_display = "No date"

            html_list += (
                f"<li><strong>{summary}</strong>"
                f"<div class=\"item-meta\">Due: {date_display} (Status: {status})</div></li>"
            )

        return html_list
