from gmail_service import GmailService
from email_parser import EmailParser
from services.fill_pdf.pdf_processor import AndeanAPI
from services.nlp.nlp_service import NlpService, GeminiAPI
from orchestrator import Orchestrator
from agent_orchestrator import EmailOrchestrator
from email_processor import EmailProcessor
from database.database import SQLDB

from config import CREDENTIALS_PATH, TOKEN_PATH, GMAIL_SCOPES, ANDEAN_API_URL, ANDEAN_API_KEY, GEMINI_API_KEY

gmail_service = GmailService(CREDENTIALS_PATH, TOKEN_PATH, GMAIL_SCOPES)
parser = EmailParser()
database = SQLDB()
gemini_api = GeminiAPI('gemini-2.0-flash', GEMINI_API_KEY)
nlp_service = NlpService(gemini_api)
pdf_processor = AndeanAPI(database, nlp_service, ANDEAN_API_URL, ANDEAN_API_KEY)
orchestrator = Orchestrator(parser, gmail_service, pdf_processor, None, None, None, None, None, nlp_service, None, database)
agent_orchestrator = EmailOrchestrator()
email_processor = EmailProcessor(database, gmail_service, agent_orchestrator, parser, nlp_service)

def get_gmail_service() -> GmailService:
    return gmail_service

def get_parser() -> EmailParser:
    return parser

def get_database() -> SQLDB:
    return database

def get_orchestrator() -> Orchestrator:
    return orchestrator

def get_agent_orchestrator() -> EmailOrchestrator:
    return agent_orchestrator

def get_email_processor() -> EmailProcessor:
    return email_processor

def get_pdf_processor() -> AndeanAPI:
    return pdf_processor

def get_nlp_service() -> NlpService:
    return nlp_service

def get_gemini_api() -> GeminiAPI:
    return gemini_api
