#!/usr/bin/env python3
"""
Email Handler Module

Handles parsing and saving of email content and attachments.
"""

import base64
import re
import datetime
import logging
import html2text
import traceback
import json
from typing import Dict, Any, Optional


logger = logging.getLogger(__name__)

class Attachment:
    filename: str
    base64_data: str
    decoded_data: bytes

    def __init__(self, filename, base64_data, decoded_data):
        self.filename = filename
        self.base64_data = base64_data
        self.decoded_data = decoded_data

class EmailParser:
    def __init__(self):
        pass
    
    def get_email_from_sender(self, sender):
        """
        Extract email address from sender field.
        
        Args:
            sender (str): Email address (can be "Name <email@example.com>" or just "email@example.com")
            
        Returns:
            str: Email address (unsanitized)
        """
        # Extract email from format like "Name <email@example.com>"
        email_match = re.search(r'<([^>]+)>', sender)
        if email_match:
            email_addr = email_match.group(1)
        else:
            # No angle brackets, assume the whole sender is the email
            email_addr = sender
        
        # Remove any whitespace and convert to lowercase
        email_addr = email_addr.strip().lower()
        
        return email_addr  # Return actual email address, no sanitization!
        
    def extract_text(self, content: str, is_html=False):
        """
        Extract readable text content from email body
        
        Args:
            content (str): Email content
            is_html (bool): Whether the content is HTML
            
        Returns:
            str: Extracted text
        """
        if is_html:
            # Convert HTML to plain text
            h = html2text.HTML2Text()
            h.ignore_links = False
            h.ignore_images = True
            return h.handle(content).strip()
        return content.strip()

    def get_cc_addresses(self, headers):
        """
        Extract CC addresses from email headers
        
        Args:
            headers (list): Email headers
            
        Returns:
            list: CC email addresses
        """
        for header in headers:
            if header['name'].lower() == 'cc':
                return [email.strip() for email in header['value'].split(',')]
        return []

    def get_links(self, body: str):
        return [], []
    
    def log_parsed_email(self, parsed_email):
        attachments = parsed_email.pop('attachments')
        log = "Parsed email:\n" + json.dumps(parsed_email, indent=2) + "\n"
        for attachment in attachments:
            log += "Attachment: " + attachment.filename
        logger.info(log)
        parsed_email['attachments'] = attachments

    # TODO: comb through by hand, remove unneeded parts
    def _extract_content_and_attachments(self, payload, service, message_id):
        """
        Recursively extract content and attachments from email payload
        
        Args:
            payload: Email payload part
            service: Gmail API service
            message_id: Message ID for attachment retrieval
            email_dir: Directory to save attachments (None if use_memory=True)
            use_memory: Whether to store attachments in memory or save to disk
            
        Returns:
            tuple: (plain_text_body, html_body, attachments)
        """
        plain_text_body = ""
        html_body = ""
        attachments = []
        
        mime_type = payload.get('mimeType', '')
        
        # Handle text content
        if mime_type == 'text/plain' and payload.get('body', {}).get('data'):
            body_data = payload['body']['data']
            plain_text_body = base64.urlsafe_b64decode(body_data).decode()
        elif mime_type == 'text/html' and payload.get('body', {}).get('data'):
            body_data = payload['body']['data']
            html_body = base64.urlsafe_b64decode(body_data).decode()
        
        # Handle attachments
        elif payload.get('filename'):
            if payload.get('body', {}).get('data'):
                attachment_data = payload['body']['data']
            else:
                # Attachment data is separate
                attachment_id = payload['body']['attachmentId']
                attachment = service.api.users().messages().attachments().get(
                    userId='me', messageId=message_id, id=attachment_id
                ).execute()
                attachment_data = attachment['data']
            filename = payload['filename']
            attachment = Attachment(
                filename=filename,
                base64_data=attachment_data,
                decoded_data=base64.urlsafe_b64decode(attachment_data)
            )
            attachments.append(attachment)
        
        # Recursively process nested parts
        if 'parts' in payload:
            for part in payload['parts']:
                part_plain, part_html, part_attachments = self._extract_content_and_attachments(
                    part, service, message_id)
                
                # Merge results (prefer first found text content)
                if not plain_text_body and part_plain:
                    plain_text_body = part_plain
                if not html_body and part_html:
                    html_body = part_html
                attachments.extend(part_attachments)
        
        return plain_text_body, html_body, attachments

    # TODO: better error handling
    def parse(self, service, msg) -> Optional[Dict[str, Any]]:
        """
        Process a single email by ID and optionally save its content to disk
        
        Args:
            service: Gmail API service
            message_id (str): ID of the message to process
            target_email (str): Email address being monitored
            emails_base_dir (str): Base directory for saving emails
            use_memory (bool): If True, store attachments in memory; if False, save to disk
            
        Returns:
            dict: Data about the processed email, or None if processing failed
        """
        try:
            # Get the email content
            message_id: str = msg.get('id')
            thread_id: str = msg.get('threadId')
            # Use internalDate directly - it's always available and more reliable than parsing date headers
            date_obj = datetime.datetime.fromtimestamp(int(msg['internalDate'])/1000)

            # Extract headers
            headers = msg['payload']['headers']
            if not headers:
                logger.error(f"No headers found in email {message_id}")
                return None
            subject = next((h['value'] for h in headers if h['name'].lower() == 'subject'))
            if not subject:
                subject = ""
            sender = next((h['value'] for h in headers if h['name'].lower() == 'from'))
            # This is in the MIME header, not the Gmail API
            rfc_message_id = next((h['value'] for h in headers if h['name'].lower() == 'message-id'), '')
            # References other messages in the thread, through RFC IDs (I think)
            references = next((h['value'] for h in headers if h['name'].lower() == 'references'), '')
            cc_addresses = self.get_cc_addresses(headers)

            # Verify all email content is present (subject is optional)
            if not (message_id and date_obj and sender):
                logger.info(f"Message ID: {message_id}")
                logger.info(f"Date: {date_obj}")
                logger.info(f"Sender: {sender}")
                logger.info(f"Subject: {subject}")
                logger.error(f"Missing required email content in email: {json.dumps(msg, indent=2)}")
                return None

            # Process body and attachments
            plain_text_body, html_body, attachments = self._extract_content_and_attachments(
                msg['payload'], service, message_id)
            
            body = plain_text_body
            if not body:
                if not html_body:
                    logger.warning(f"No plain text or html body found in email {message_id}")
                    return None
                body = self.extract_text(html_body)
            
            # Extract name and email from sender
            if '<' in sender:
                # Format: "Name <email@domain.com>"
                recipient_name = sender.split('<')[0].strip()
                recipient_email = self.get_email_from_sender(sender)
            else:
                # Format: "email@domain.com" (no name provided)
                recipient_name = sender.strip()
                recipient_email = self.get_email_from_sender(sender)
           
            # Return email data as a dictionary
            return {
                'thread_id': thread_id,
                'body': body,
                'attachments': attachments,
                'plain_text_content': plain_text_body,
                'from_addresses': [sender],  # Gmail service expects this as a list
                'recipient_name': recipient_name,
                'recipient_email': recipient_email,
                'subject': subject,
                'date': date_obj.isoformat(),
                'cc_addresses': cc_addresses,
                'message_id': message_id,
                'rfc_message_id': rfc_message_id,
                'references': references
            }
        
        except Exception as e:
            logger.error(f"Error processing email: {e}")
            traceback.print_exc()
            return None

    def get_parts(self, email_data):
        return email_data['body'], email_data['subject'], email_data['recipient_name'], email_data['recipient_email'], email_data['thread_id'], email_data['attachments']

    def get_pdfs(self, attachments):
        return [attachment for attachment in attachments if attachment.filename.lower().endswith('.pdf')]
