import logging
import time
import os
import traceback
from datetime import datetime
import base64
import socket
from http.client import RemoteDisconnected
import httplib2
from google.oauth2.credentials import Credentials
from google.auth.transport.requests import Request
from google_auth_oauthlib.flow import InstalledAppFlow
from google_auth_httplib2 import AuthorizedHttp
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.mime.base import MIMEBase
from email import encoders
import ssl
import requests

logger = logging.getLogger(__name__)

class GmailService:
    def _get_gmail_service(self, credentials_path, token_path, gmail_scopes):
        """
        Authenticate and get Gmail API service with retry logic for DNS failures
        Returns:
            service: Authenticated Gmail API service
        """
        operation_id = f"gmail_auth_{datetime.now().strftime('%H%M%S')}"
        start_time = time.time()
        logger.info(f"[{operation_id}] Authenticating with Gmail API")
        
        if not os.path.exists(credentials_path):
            logger.error(f"[{operation_id}] Credentials file not found at {credentials_path}")
            raise FileNotFoundError(f"Gmail credentials file not found. Please place your credentials.json file at {credentials_path}")
        
        # Retry logic for DNS and network failures
        max_retries = 3
        for attempt in range(max_retries):
            try:
                return self._attempt_gmail_auth(operation_id, credentials_path, token_path, gmail_scopes, start_time)
            except (socket.gaierror, httplib2.ServerNotFoundError, requests.exceptions.ConnectionError) as e:
                logger.warning(f"[{operation_id}] DNS/Network error on attempt {attempt + 1}/{max_retries}: {str(e)}")
                if attempt < max_retries - 1:
                    wait_time = 2 ** attempt  # Exponential backoff: 1s, 2s, 4s
                    logger.info(f"[{operation_id}] Retrying Gmail authentication in {wait_time} seconds...")
                    time.sleep(wait_time)
                else:
                    logger.error(f"[{operation_id}] Failed to authenticate with Gmail API after {max_retries} attempts due to DNS/network errors")
                    raise
            except Exception as e:
                logger.error(f"[{operation_id}] Non-retryable error during Gmail authentication: {str(e)}")
                raise
    
    def _attempt_gmail_auth(self, operation_id, credentials_path, token_path, gmail_scopes, start_time):
        """Single attempt at Gmail authentication"""
        creds = None
        auth_method = "none"
        
        try:
            if os.path.exists(token_path):
                logger.debug(f"[{operation_id}] Token file found, attempting to use saved credentials")
                try:
                    creds = Credentials.from_authorized_user_file(token_path, gmail_scopes)
                    auth_method = "saved_token"
                except Exception as e:
                    logger.warning(f"[{operation_id}] Error loading saved credentials: {str(e)}")
            
            if not creds or not creds.valid:
                if creds and creds.expired and creds.refresh_token:
                    logger.info(f"[{operation_id}] Refreshing expired credentials")
                    creds.refresh(Request())
                    auth_method = "token_refresh"
                else:
                    logger.info(f"[{operation_id}] No valid credentials found, initiating OAuth flow")
                    flow = InstalledAppFlow.from_client_secrets_file(credentials_path, gmail_scopes)
                    # For now, reverting to run_local_server, but adding explicit print
                    creds = flow.run_local_server(port=0)
                    auth_method = "oauth_flow"
                
                logger.debug(f"[{operation_id}] Saving updated credentials to {token_path}")
                os.makedirs(os.path.dirname(token_path), exist_ok=True)
                with open(token_path, 'w') as token:
                    token.write(creds.to_json())
            
            logger.info(f"[{operation_id}] Building Gmail service with authenticated credentials (method: {auth_method})")
            
            # Use httplib2-compatible transport instead of requests-based transport
            # Make an httplib2.Http instance with a reasonable timeout
            http = httplib2.Http(timeout=30)
            # Wrap it so it's AuthorizedHttp, not a requests.Session
            authed_http = AuthorizedHttp(creds, http=http)
            service = build('gmail', 'v1', http=authed_http)
            
            # Verify service by making a simple API call
            logger.debug(f"[{operation_id}] Verifying Gmail API connection with test call")
            profile = service.users().getProfile(userId='me').execute()
            email_address = profile.get('emailAddress', 'unknown')
            logger.info(f"[{operation_id}] Successfully authenticated as: {email_address}")
            
            duration = time.time() - start_time
            logger.info(f"[{operation_id}] Gmail authentication completed in {duration:.2f}s")
            return service
            
        except HttpError as e:
            logger.error(f"[{operation_id}] HTTP error during Gmail authentication: {str(e)}")
            error_details = getattr(e, 'error_details', 'No details available')
            logger.error(f"[{operation_id}] Error details: {error_details}")
            raise
        except Exception as e:
            logger.error(f"[{operation_id}] Failed to authenticate with Gmail API: {str(e)}")
            logger.error(f"[{operation_id}] Traceback: {traceback.format_exc()}")
            raise

    def __init__(self, credentials_path: str, token_path: str, gmail_scopes: list[str]):
        self.credentials_path = credentials_path
        self.token_path = token_path
        self.gmail_scopes = gmail_scopes
        self.api = None
        
        # Try to initialize Gmail service, but don't crash if it fails
        try:
            self.api = self._get_gmail_service(credentials_path, token_path, gmail_scopes)
        except Exception as e:
            logger.error(f"Failed to initialize Gmail service: {e}")
            # Don't raise - let the service start without Gmail functionality
            # Individual methods will check if self.api is None
    
    def _ensure_gmail_service(self):
        """Ensure Gmail service is available, try to reinitialize if needed"""
        if self.api is None:
            logger.info("Gmail service not initialized, attempting to initialize...")
            try:
                self.api = self._get_gmail_service(self.credentials_path, self.token_path, self.gmail_scopes)
                return True
            except Exception as e:
                logger.error(f"Failed to reinitialize Gmail service: {e}")
                return False
        return True

    def prepare_and_send_response(self, parsed_email, plain_text, html, files=None, file_paths=None):
        """
        Helper function to prepare a reply email message with proper threading.
        If both plain_text and html are provided, the email will be sent as an alternative part
        (both will be sent, but the client will choose which to display).
        Args:
            email_data (dict): Data about the original email that we are replying to
            plain_text (str): plain text content of email
            html (str): html content of email
            files: list[bytes], raw file bytes (deprecated - use file_paths instead)
            file_paths: list[str], file paths to attach
        Returns:
            bool: True if email sent successfully, False otherwise
        """
        operation_id = f"msg_prep_{datetime.now().strftime('%H%M%S')}"
        logger.debug(f"[{operation_id}] Preparing email reply message")
        
        # Ensure Gmail service is available
        if not self._ensure_gmail_service():
            logger.error(f"[{operation_id}] Gmail service not available, cannot send email")
            return False
        
        to_addresses = parsed_email['from_addresses']
        cc_addresses = parsed_email['cc_addresses']
        subject = parsed_email['subject']
        message_id = parsed_email['message_id']
        thread_id = parsed_email['thread_id']
        message_date = parsed_email['date']
        message_subject = parsed_email['subject']
        
        message = MIMEMultipart('mixed')
        message['To'] = ', '.join(to_addresses)
        message['Subject'] = 'Re: '+ subject
        message['Cc'] = ', '.join(cc_addresses)
        # Using the gmail message id does not work, we must use the rfc message id (in the MIME header)
        message['In-Reply-To'] = parsed_email['rfc_message_id']
        message['References'] = parsed_email['references']
        
        # Set reply subject with Re: prefix if not already there
        subject = parsed_email['subject']
        if not subject.startswith('Re:'):
            subject = f"Re: {subject}"
        logger.debug(f"[{operation_id}] Subject: {subject}")
        
        # Attach plain text, or html, or both
        if plain_text and html:
            alt_part = MIMEMultipart('alternative')
            alt_part.attach(MIMEText(plain_text, 'plain'))
            alt_part.attach(MIMEText(html, 'html'))
            message.attach(alt_part)
        elif plain_text:
            message.attach(MIMEText(plain_text, 'plain'))
        elif html:
            message.attach(MIMEText(html, 'html'))
        else:
            logger.error(f"[{operation_id}] No plain text or html provided")
            return False
        
        # Handle attachments from file paths
        if file_paths:
            for file_path in file_paths:
                if not os.path.exists(file_path):
                    logger.warning(f"[{operation_id}] Attachment file not found: {file_path}")
                    continue
                
                try:
                    with open(file_path, 'rb') as f:
                        file_content = f.read()
                except Exception as e:
                    logger.error(f"[{operation_id}] Failed to attach file {file_path}: {e}")
                    continue
                
                filename = os.path.basename(file_path)
                if not file_path.lower().endswith('.pdf'):
                    logger.warning(f"[{operation_id}] Attachment file is not a PDF: {file_path}")
                    continue
                
                mime_attachment = MIMEBase('application', 'pdf')
                mime_attachment.set_payload(file_content)
                encoders.encode_base64(mime_attachment)
                mime_attachment.add_header(
                    'Content-Disposition',
                    f'attachment; filename="{filename}"'
                )
                message.attach(mime_attachment)
                logger.debug(f"[{operation_id}] Attached file: {filename} ({len(file_content)} bytes)")
        
        # Handle byte attachments
        elif files:
            for i, file in enumerate(files):
                mime_attachment = MIMEBase('application', 'pdf')
                mime_attachment.set_payload(file)
                encoders.encode_base64(mime_attachment)
                # TODO: add specific NLP-generated filenames
                mime_attachment.add_header('Content-Disposition', f'attachment; filename="attachment_{i}.pdf"')
                message.attach(mime_attachment)
                logger.debug(f"[{operation_id}] Attached file: attachment_{i}.pdf")
        
        encoded_message = base64.urlsafe_b64encode(message.as_bytes()).decode()
        body = {'raw': encoded_message, 'threadId': parsed_email['thread_id']}
        
        # Send with retry logic for SSL errors and EOF/connection errors
        max_retries = 3
        for attempt in range(max_retries):
            try:
                self.api.users().messages().send(userId='me', body=body).execute()
                logger.info(f"[{operation_id}] Response email sent successfully")
                return True
            # Catch both high-level SSL errors and the lower-level EOF/connection drop
            except (
                ssl.SSLError,
                ssl.SSLEOFError,
                EOFError,
                socket.error,
                RemoteDisconnected,
                requests.exceptions.SSLError
            ) as e:
                logger.warning(f"[{operation_id}] SSL/connect error on attempt {attempt + 1}/{max_retries}: {str(e)}")
                if attempt < max_retries - 1:
                    wait_time = 2 ** attempt  # Exponential backoff: 1s, 2s, 4s
                    logger.info(f"[{operation_id}] Retrying in {wait_time} seconds...")
                    time.sleep(wait_time)
                else:
                    logger.error(f"[{operation_id}] Failed to send email after {max_retries} attempts due to SSL/connection errors")
                    return False
            except HttpError as e:
                logger.error(f"[{operation_id}] Failed to send email: {str(e)}")
                return False
            except Exception as e:
                logger.error(f"[{operation_id}] Unexpected error sending email: {str(e)}")
                return False
        
        return False
