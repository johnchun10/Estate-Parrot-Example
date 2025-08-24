import logging
import os
import json
import base64
import time
import config

from unittest.mock import MagicMock
from googleapiclient.errors import HttpError

from gmail_service import GmailService
from email_parser import EmailParser, Attachment
from orchestrator import Orchestrator
from services.fill_pdf.pdf_processor import AndeanAPI
from services.nlp.nlp_service import NlpService
from services.nlp.gemini_api import GeminiAPI
from config import CREDENTIALS_PATH, TOKEN_PATH, GMAIL_SCOPES, GEMINI_API_KEY, ANDEAN_API_URL, ANDEAN_API_KEY, TEST_EMAILS_DIR
from database.database import SQLDB
from database.database_helpers import get_last_processed_id, update_last_processed_id



logger = logging.getLogger(__name__)

class EmailProcessor:
    # gmail_service is not a GmailService object, it is from get_gmail_service()
    def __init__(self, database: SQLDB, parser: EmailParser, gmail_service: GmailService, orchestrator: Orchestrator):
        self.database = database
        self.gmail_service = gmail_service
        self.database = database
        self.email_orchestrator = orchestrator
        self.last_processed_id = get_last_processed_id(database)
        self.parser = parser

    def process_email_loop(self):
        while True:
            self.process_new_emails()
            time.sleep(config.CHECK_INTERVAL)
            
    def process_new_emails(self):
        # Create a query to find emails for the target email address
        target_email = "testingatpp@gmail.com"
        query = f"to:{target_email}"
        last_processed_id = self.last_processed_id
        service = self.gmail_service
        processed_emails = []
        
        try:
            results = service.api.users().messages().list(userId='me', maxResults=10, q=query).execute()
        except HttpError as error:
            logger.error(f"An error occurred: {error}")
            return None
        
        messages = results.get('messages', [])

        if not messages:
            logger.info(f"No messages found for {target_email}.")
            return None

        # Process only new emails
        new_emails = []
        for message in messages:
            # If this message ID matches the last processed ID, we've reached previously processed emails
            if message['id'] == last_processed_id:
                break
            # the original message is also a Message object, but it only has the id and threadId
            # this is explained in the users.messages list section of the API docs
            message = service.api.users().messages().get(userId='me', id=message['id'], format='full').execute()
            new_emails.append(message)
        
        if len(new_emails) == 0:
            logger.info("No new emails to process.")
            return processed_emails
        
        # Process emails in reverse order (oldest first)
        for message in reversed(new_emails):
            message_id = message['id']
            logger.info(f"Processing email with ID: {message_id}")
            
            parsed_email = self.parser.parse(self.gmail_service, message)
            success = self.email_orchestrator.orchestrate_pdf_email(parsed_email)
            if not success:
                logger.error(f"Failed to process email with ID: {message_id}")
                continue
            processed_emails.append(message)
                                        
        # Update the last processed email ID with the most recent email
        self.last_processed_id = messages[0]['id']
        update_last_processed_id(self.database, self.last_processed_id)

        return processed_emails

def load_test_email_data(dir_name: str):
    main_dir = os.path.join(TEST_EMAILS_DIR, dir_name)
    
    # Load filled PDFs
    filled_dir = os.path.join(main_dir, "filled_pdfs")
    filled_pdfs = []
    for filename in os.listdir(filled_dir):
        if filename.lower().endswith('.pdf'):
            pdf_path = os.path.join(filled_dir, filename)
            with open(pdf_path, 'rb') as f:
                pdf_bytes = f.read()
            filled_pdfs.append((filename, pdf_bytes))
    
    # Load parsed email JSON
    email_json_path = os.path.join(main_dir, "parsed_email.json")
    with open(email_json_path, 'r') as f:
        parsed_email = json.load(f)
    
    # Recreate Attachment objects from unfilled PDF files
    unfilled_dir = os.path.join(main_dir, "unfilled_pdfs")
    attachments = []
    for filename in parsed_email['attachments']:
        file_path = os.path.join(unfilled_dir, filename)
        with open(file_path, 'rb') as f:
            decoded_data = f.read()
        base64_data = base64.b64encode(decoded_data).decode()
        attachment = Attachment(filename, base64_data, decoded_data)
        attachments.append(attachment)
    
    parsed_email['attachments'] = attachments
    
    return filled_pdfs, parsed_email

def get_mock_andean(test_email_dir, pdf_processor):
    filled_pdfs, parsed_email = load_test_email_data(test_email_dir)
    mock_fill_pdf = MagicMock()

    def mock_fill_pdf_side_effect(attachment, json_data):
        filled_pdf_bytes = None
        for filename, pdf_bytes in filled_pdfs:
            if filename == attachment.filename:
                filled_pdf_bytes = pdf_bytes
                break

        if filled_pdf_bytes is None:
            logger.error(f"No filled PDF found for attachment {attachment.filename}")
            return None

        summary = parsed_email.get('pdf_summaries').get(attachment.filename)
        ambiguous_fields = parsed_email.get('pdf_ambiguous_fields').get(attachment.filename)

        return {
            'filled_pdf_base64_str': base64.b64encode(filled_pdf_bytes).decode(),
            'filled_pdf_bytes': filled_pdf_bytes,
            'summary': summary,
            'ambiguous_fields': ambiguous_fields,
        }

    # Assign the mock side effect to the mock_fill_pdf
    mock_fill_pdf.side_effect = mock_fill_pdf_side_effect
    pdf_processor.fill_pdf = mock_fill_pdf
    return pdf_processor

def main():
    gmail_service = GmailService(CREDENTIALS_PATH, TOKEN_PATH, GMAIL_SCOPES)
    parser = EmailParser()
    database = SQLDB()
    pdf_processor = AndeanAPI(database, ANDEAN_API_URL, ANDEAN_API_KEY)
    # pdf_processor = get_mock_andean("test_email_1", pdf_processor)
    gemini_api = GeminiAPI('gemini-2.0-flash', GEMINI_API_KEY)
    nlp_service = NlpService(gemini_api)
    # database.create_tables()

    orchestrator = Orchestrator(parser, gmail_service, pdf_processor, None, None, None, None, None, nlp_service, None, database)
    email_processor = EmailProcessor(database, parser, gmail_service, orchestrator)
    email_processor.process_email_loop()

if __name__ == "__main__":
    main()
