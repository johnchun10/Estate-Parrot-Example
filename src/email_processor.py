import config
from pathlib import Path
import shutil
import logging
import os
import asyncio
from typing import List, Dict, Any

from googleapiclient.errors import HttpError 

from gmail_service import GmailService
from email_parser import EmailParser, Attachment
from agent_orchestrator import EmailResponse, EmailInput, EmailContext, EmailSummary, AgentOrchestrator
from services.nlp.nlp_service import NlpService 
from database.database import SQLDB
from database.database_helpers import get_last_processed_id, update_last_processed_id, add_client, add_thread, save_unfilled_pdf
from src.config import TARGET_EMAIL

logger = logging.getLogger(__name__)

class EmailProcessor:
    """
    Email processor that uses the new agentic orchestrator for email automation.
    
    Monitors Gmail for new emails and processes them using the AI agent.
    Includes spam filtering as a preprocessing step.
    """
    
    def __init__(self, database: SQLDB, gmail_service: GmailService, agent_orchestrator: AgentOrchestrator, email_parser: EmailParser, nlp_service: NlpService):
        self.database = database
        self.gmail_service = gmail_service
        # self.email_orchestrator = orchestrator
        self.agent_orchestrator = agent_orchestrator
        self.email_parser = email_parser
        self.last_processed_id = get_last_processed_id(database, TARGET_EMAIL)
        self.nlp_service = nlp_service
        
        # Track threads that have been processed to skip filtering on follow-ups
        self.processed_threads = set()
        
        # Create base attachments directory
        self.attachments_base_dir = Path("attachments")
        self.attachments_base_dir.mkdir(exist_ok=True)
        
        logger.info("EmailProcessor initialized with agent orchestrator")
    
    async def process_email_loop(self):
        """Main processing loop that checks for and processes new emails continuously."""
        logger.info("Starting continuous email processing loop")
        while True:
            try:
                await self.process_new_emails()
                await asyncio.sleep(config.CHECK_INTERVAL)
            except Exception as e:
                logger.error(f"Error in email processing loop: {e}", exc_info=True)
                await asyncio.sleep(config.CHECK_INTERVAL)

    def add_unfilled_pdfs(self, client_email: str, thread_id: str, attachments: List[Attachment]):
        ''' Generates summaries for each pdf and saves them to the database with summaries. '''

        summaries = self.nlp_service.summarize_pdfs([attachment.decoded_data for attachment in attachments])
        if summaries is None:
            logger.error("Failed to summarize pdfs")
            return False
        for attachment, summary in zip(attachments, summaries):
            logger.info(f"Adding unfilled pdf {attachment.filename} with summary {summary}")
            success = save_unfilled_pdf(self.database, client_email, thread_id, attachment.filename, attachment.decoded_data, summary)
            if not success:
                logger.error(f"Failed to save unfilled pdf {attachment.filename}")
                return False
        return True

    async def process_new_emails(self):
        """Process new emails once - can be called individually or from loop."""
        # Create a query to find emails for the target email address
        target_email = TARGET_EMAIL
        query = f"to:{target_email}"
        
        try:
            results = self.gmail_service.api.users().messages().list(userId='me', maxResults=10, q=query).execute()
        except HttpError as error:
            logger.error(f"An error occurred: {error}")
            return None
        
        messages = results.get('messages', [])

        if not messages:
            logger.info(f"No messages found for {target_email}.")
            return

        # Process only new emails
        new_emails = []
        for message in messages:
            if message['id'] == self.last_processed_id:
                break
            message = self.gmail_service.api.users().messages().get(userId='me', id=message['id'], format='full').execute()
            self.processed_threads.add(message['threadId'])
            # the original message is also a Message object, but it only has the id and threadId
            # this is explained in the users.messages list section of the API docs
            new_emails.append(message)
        
        if len(new_emails) == 0:
            logger.info("No new emails to process.")
            return
        
        # Process emails in reverse order (oldest first)
        for message in reversed(new_emails):
            message_id = message['id']
            logger.info(f"Processing email with ID: {message_id}")
            parsed_email = self.email_parser.parse(self.gmail_service, message)
            if parsed_email is None:
                logger.error(f"Failed to parse email {message['id']}")
                continue
            if not self._should_process_email(parsed_email):
                logger.info(f"Skipping email {parsed_email['subject']} because it should not be processed")
                continue
            if not parsed_email:
                logger.error(f"Failed to parse email {message['id']}")
                continue
            _client_email, _thread_id, _subject, _body = parsed_email['recipient_email'], parsed_email['thread_id'], parsed_email['subject'], parsed_email['body']
            await self.process_email(parsed_email)
            
        # Update the last processed email ID with the most recent email
        self.last_processed_id = messages[0]['id']
        update_last_processed_id(self.database, target_email, self.last_processed_id)

    async def process_email(self, parsed_email: Dict[str, Any]):
        client_email = parsed_email['recipient_email']
        subject = parsed_email['subject']
        body = parsed_email['body'] 
        thread_id = parsed_email['thread_id']
        message_id = parsed_email['message_id']

        add_client(self.database, client_email)
        add_thread(self.database, thread_id, client_email)
        success = self.add_unfilled_pdfs(client_email, thread_id, parsed_email['attachments'])
        if not success:
            logger.error(f"Failed to add unfilled pdfs for {message_id}")
            return None
        attachment_paths = self._save_attachments_to_files(parsed_email, thread_id)
        email_context = self.get_email_context(parsed_email, attachment_paths)
        
        response: EmailResponse = await self.agent_orchestrator.process_email(email_context)
        
        logger.info(f"Agent response - Analysis: {response.analysis}")
        logger.info(f"Agent response - Actions taken: {response.actions_taken}")
        logger.info(f"Agent response - Reply length: {len(response.email_reply)} chars")
        logger.info(f"Agent response - Attachments: {response.attachments}")
        logger.info("Agent response - Complete email reply:")
        logger.info("-" * 40)
        logger.info(response.email_reply)
        logger.info("-" * 40)
        
        if response.success:
            reply_sent = self.send_reply_email(parsed_email, response.email_reply, response.attachments)
            if reply_sent:
                logger.info(f"Reply email sent successfully for {message_id}")
            else:
                logger.error(f"Failed to send reply email for {message_id}")
        else:
            logger.error(f"Agent processing failed for email {message_id}: {response.error_message}")

        self._cleanup_attachments(thread_id)
        return response
                        
    def _should_process_email(self, parsed_email: dict[str, Any]) -> bool:
        """
        Simple email filter to determine if email should be processed.
        Returns True if should process, False if should filter out.
        """
        client_email = parsed_email['recipient_email']
        thread_id = parsed_email['thread_id']
        subject = parsed_email['subject']
        body = parsed_email['body']

        if client_email.lower().endswith('@estateparrot.com'):
            logger.info(f"Skipping internal email from {client_email} with body {body[:50]}...")
            return False

        if thread_id in self.processed_threads:
            return True

        
        # Filter out emails where the sender's mail server contains "docusign"Add commentMore actions
        # Using client_email as per user's instruction, assuming it represents the relevant sender for filtering purposes.
        sender_domain = client_email.split("@")[-1].lower()
        if "docusign" in sender_domain:
            logger.info(f"Skipping email from DocuSign related sender: {client_email}")
            return False
 

        # is_authorized, reply_body = verify_client_status(self.database, self.stripe_service, client_email)
        # if not is_authorized:
        #     self.send_reply_email(parsed_email, reply_body, [])
        #     return False
        
        email_content = f"From: {client_email}\nSubject: {subject}\nBody: {body}"
        
        response: dict[str, Any] = self.nlp_service.send_prompt('nlp_service', email_content)
        if not response:
            logger.error(f"Failed to process email {subject[:50]}... - no response from NLP service")
            return False
        should_process = response.get('should_process')
        reason = response.get('reason')
        if should_process is None or reason is None:
            logger.error(f"Failed to process email {subject[:50]}... {reason}")
            return False
        
        if should_process:
            logger.info(f"Email {subject[:50]}... will be processed - {reason}")
        else:
            logger.info(f"Email {subject[:50]}... will be filtered - {reason}")
        
        return should_process
    
    def get_thread_context(self, thread_id: str) -> list[EmailSummary]:
        thread = self.gmail_service.api.users().threads().get(userId='me', id=thread_id).execute()
        msgs = thread.get('messages', [])
        thread_context = []
        for msg in msgs:
            # print("before", msg)
            msg = self.gmail_service.api.users().messages().get(userId='me', id=msg['id'], format='full').execute()
            parsed_email = self.email_parser.parse(self.gmail_service, msg)
            email_summary = EmailSummary(
                subject=parsed_email['subject'], 
                body=parsed_email['body'], 
                attachments=[attachment.filename for attachment in parsed_email['attachments']],
                is_you=(parsed_email['recipient_email'] == TARGET_EMAIL)
            )
            thread_context.append(email_summary)

        return thread_context

    def get_email_context(self, parsed_email: Dict[str, Any], attachment_paths: List[str]) -> EmailContext:
        thread_id = parsed_email['thread_id']
        greeting = f"Hello {parsed_email['recipient_name']},"
        signature = "Best regards,\n The Estate Parrot Team"
        email_input = EmailInput(
            subject=parsed_email['subject'],
            body=parsed_email['body'],
            attachment_paths=attachment_paths,
        )
        return EmailContext(
            email = email_input,
            thread_context=self.get_thread_context(thread_id),
            greeting=greeting,
            signature=signature,
            thread_id=thread_id,
            client_email=parsed_email['recipient_email']
        )
    
    def _sanitize_filename(self, filename: str) -> str:
        """
        Sanitize filename to be safe for filesystem
        
        Args:
            filename: Original filename
            
        Returns:
            Sanitized filename safe for filesystem
        """
        # Remove or replace unsafe characters
        unsafe_chars = '<>:"/\\|?*'
        safe_filename = filename
        for char in unsafe_chars:
            safe_filename = safe_filename.replace(char, '_')
        
        # Limit length and ensure it's not empty
        safe_filename = safe_filename[:255]  # Most filesystems have 255 char limit
        if not safe_filename.strip():
            safe_filename = "attachment"
        
        return safe_filename

    def _save_attachments_to_files(self, parsed_email: Dict[str, Any], thread_id: str) -> List[str]:
        """
        Save email attachments to local files organized by thread_id
        
        Args:
            parsed_email: The parsed email dict containing attachments
            thread_id: Thread ID to organize attachments
            
        Returns:
            List of file paths where attachments were saved
        """
        attachment_paths: List[str] = []

        logger.info(f"Saving attachments for thread {thread_id}")
        
        # Create thread-specific directory
        thread_dir = self.attachments_base_dir / thread_id
        thread_dir.mkdir(exist_ok=True)
        
        for i, attachment in enumerate(parsed_email['attachments']):
            # Handle both Attachment objects and dictionaries
            filename = attachment.filename
            file_data = attachment.decoded_data
            logger.info(f"Processing attachment object: {filename} ({len(file_data)} bytes)")
                            
            # Ensure file_data is bytes
            if isinstance(file_data, str):
                logger.error(f"File data is a string: {file_data}")
                continue
            
            # Ensure filename is safe
            safe_filename = self._sanitize_filename(filename)
            file_path = thread_dir / safe_filename
            
            # Write file to disk
            try:
                with open(file_path, 'wb') as f:
                    f.write(file_data)
            except Exception as e:
                logger.error(f"Failed to save attachment {i}: {e}")
                continue
            
            attachment_paths.append(str(file_path))
            logger.info(f"Saved attachment: {file_path} ({len(file_data)} bytes)")
        
        logger.info(f"Saved {len(attachment_paths)} attachments for thread {thread_id}")
        return attachment_paths
    
    
    def _cleanup_attachments(self, thread_id: str):
        """
        Clean up attachment files for a specific thread
        
        Args:
            thread_id: Thread ID whose attachments should be cleaned up
        """
        thread_dir = self.attachments_base_dir / thread_id
        if thread_dir.exists():
            # Fix permissions on Windows before attempting cleanup
            if os.name == 'nt':  # Windows
                import stat
                for root, dirs, files in os.walk(thread_dir):
                    for file in files:
                        file_path = os.path.join(root, file)
                        try:
                            os.chmod(file_path, stat.S_IWRITE)
                        except OSError:
                            pass # If we can't change permissions, try cleanup anyway
            
            shutil.rmtree(thread_dir)
            logger.info(f"Cleaned up attachments for thread {thread_id}")
        else:
            logger.debug(f"No attachment directory to clean for thread {thread_id}")
    
    def send_reply_email(self, parsed_email: Dict[str, Any], reply_body: str, attachments: List[str]) -> bool:
        """
        Send a reply email using the Gmail service
        
        Args:
            parsed_email: The parsed original email dict containing threading info
            reply_body: The reply body text  
            attachments: List of attachment file paths
            
        Returns:
            bool: True if email was sent successfully, False otherwise
        """
        # Get sender email from the from_addresses list
        sender_email = parsed_email.get('from_addresses', ['Unknown'])[0]
        logger.info(f"Sending reply email to {sender_email}")
        
        # Filter out non-string attachment paths and validate file existence
        valid_attachment_paths: List[str] = []
        for attachment_path in attachments:
            if not isinstance(attachment_path, str):
                logger.warning(f"Invalid attachment path type: {type(attachment_path)} - {attachment_path}")
                continue
            if not os.path.exists(attachment_path):
                logger.warning(f"Attachment file not found: {attachment_path}")
                continue
            valid_attachment_paths.append(attachment_path)
        
        # Use the Gmail service to send the reply with file paths
        success = self.gmail_service.prepare_and_send_response(
            parsed_email=parsed_email,
            plain_text=None,
            html=reply_body,  # Using empty string instead of None for plain text emails
            file_paths=valid_attachment_paths  # Use new file_paths parameter
        )
        
        if not success:
            logger.error(f"Failed to send reply to {sender_email}")
            return False
        logger.info(f"Reply sent successfully to {sender_email} with {len(valid_attachment_paths)} attachments")
        return True