import os
from pathlib import Path
from dotenv import load_dotenv
from datetime import timedelta

from logging_config import setup_logging, LoggingContext, warning_callback, error_callback

# Load environment variables from .env file
load_dotenv()

DEVELOPMENT_SETTINGS = os.getenv("DEVELOPMENT_SETTINGS", "TESTING")

# Set Flask environment based on development settings
os.environ['FLASK_ENV'] = 'production' if DEVELOPMENT_SETTINGS == 'PRODUCTION' else 'development'


def resolve_credentials_path(path_str):
    """
    Resolve a credentials path to absolute path.
    Converts relative paths like './file.json' to absolute paths.
    """
    path = Path(path_str)
    if path.is_absolute():
        return str(path)
    
    # Check if we're in Docker (working directory is /app)
    if Path.cwd() == Path('/app'):
        # In Docker, resolve relative to /app
        return str(Path('/app') / path)
    else:
        # Local development, resolve relative to current working directory
        return str(path.resolve())

GMAIL_CREDENTIALS_DIR = "GmailCredentials"
TEST_EMAIL = "johntestingep@gmail.com"
PROD_EMAIL = "daniel@estateparrot.com"
if DEVELOPMENT_SETTINGS == "TESTING":
    TARGET_EMAIL = TEST_EMAIL
else:
    TARGET_EMAIL = PROD_EMAIL

def get_credentials_for_email(email_address):
    """
    Get the appropriate credentials and token file paths for a given email address.
    Returns (credentials_path, token_path) tuple.
    """
    # Email to credential file mapping
    email_id = ''.join(['_' if c in '@.' else c for c in email_address])
    creds_file = f"{email_id}_credentials.json"
    token_file = f"{email_id}_token.json"
    
    credentials_path = f"{GMAIL_CREDENTIALS_DIR}/{creds_file}"
    token_path = f"{GMAIL_CREDENTIALS_DIR}/{token_file}"
    
    return credentials_path, token_path

CREDENTIALS_PATH, TOKEN_PATH = get_credentials_for_email(TARGET_EMAIL)
CREDENTIALS_PATH = resolve_credentials_path(CREDENTIALS_PATH)
TOKEN_PATH = resolve_credentials_path(TOKEN_PATH)

TEMPLATES_DIR = "EmailTemplates"
RESPONSE_TEMPLATE_PATH = TEMPLATES_DIR + "/filled_pdf_questions.html"
TEST_EMAILS_DIR = "TestEmails"

GMAIL_SCOPES = [
    'https://www.googleapis.com/auth/gmail.readonly',
    'https://www.googleapis.com/auth/gmail.send',
    'https://www.googleapis.com/auth/gmail.modify',
    'https://www.googleapis.com/auth/calendar',
    'https://www.googleapis.com/auth/drive'
]

CHECK_INTERVAL = 5

# URLs
ANDEAN_API_URL = os.getenv("ANDEAN_API_URL")
if ANDEAN_API_URL is None:
    raise ValueError("ANDEAN_API_URL is not set")

# API Keys
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")
if GEMINI_API_KEY is None:
    raise ValueError("GEMINI_API_KEY is not set")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
if OPENAI_API_KEY is None:
    raise ValueError("OPENAI_API_KEY is not set")
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY")
if ANTHROPIC_API_KEY is None:
    raise ValueError("ANTHROPIC_API_KEY is not set")
SERPAPI_KEY = os.getenv("SERPAPI_KEY")
if SERPAPI_KEY is None:
    raise ValueError("SERPAPI_KEY is not set")
ANDEAN_API_KEY = os.getenv("ANDEAN_API_KEY")
if ANDEAN_API_KEY is None:
    raise ValueError("ANDEAN_API_KEY is not set")
PERPLEXITY_API_KEY = os.getenv("PERPLEXITY_API_KEY")
if PERPLEXITY_API_KEY is None:
    raise ValueError("PERPLEXITY_API_KEY is not set")
STRIPE_API_KEY = os.getenv("STRIPE_API_KEY")
if STRIPE_API_KEY is None:
    raise ValueError("STRIPE_API_KEY is not set (though, it's possible to run without it)")
STRIPE_CHECKOUT_LINK = os.getenv("STRIPE_CHECKOUT_LINK")

# Payment Configuration 
FREE_TRIAL_LENGTH = timedelta(minutes = 1)
FREE_TRIAL_REMINDER_LENGTH = timedelta(minutes = 2)
PAYMENT_DURATION = timedelta(minutes = 1)

# Payment Configuration
FREE_TRIAL_LENGTH = timedelta(minutes = 1)
FREE_TRIAL_REMINDER_LENGTH = timedelta(minutes = 2)
PAYMENT_DURATION = timedelta(minutes = 1)

# Database
DB_TYPE = "postgresql+pg8000"
DB_USER = "postgres"
DB_PASS = "Parrot2025!"
DB_PORT = "5432"
DB_HOST = "34.59.4.60"
if DEVELOPMENT_SETTINGS == "PRODUCTION":
    DB_NAME = "postgres"
else:
    DB_NAME = "test_postgres"
INSTANCE_CONNECTION_NAME = "striking-lane-458100-j4:us-central1:v1-database"

# Perplexity API Configuration
PERPLEXITY_API_CONFIG = {
    "base_url": "https://api.perplexity.ai/chat/completions",
    "model": "llama-3.1-sonar-large-128k-online",
    "max_tokens": 4096,
    "temperature": 0.2,
    "timeout": 60,
    "search_iterations": 2,
    "search_delay_seconds": 2
}

# Field Processing Configuration
FIELD_PROCESSING = {
    "skip_patterns": ["not available", "n/a", "unknown", "none", ""],
    "invalid_filename_chars": ["<", ">", ":", '"', "/", "\\", "|", "?", "*", " "]
}

# Zillow Scraper Settings
ZILLOW_CONFIG = {
    "request_timeout": 30.0,
    "delay_range": (2, 5),  # Random delay between requests
    "user_agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
    "headers": {
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8,application/signed-exchange;v=b3;q=0.7",
        "Accept-Language": "en-US,en;q=0.9",
        "Accept-Encoding": "gzip, deflate, br",
        "Connection": "keep-alive",
        "Upgrade-Insecure-Requests": "1",
        "Sec-Fetch-Dest": "document",
        "Sec-Fetch-Mode": "navigate",
        "Sec-Fetch-Site": "none",
        "Sec-Fetch-User": "?1",
        "Cache-Control": "max-age=0",
        "sec-ch-ua": '"Chromium";v="122", "Not(A:Brand";v="24", "Google Chrome";v="122"',
        "sec-ch-ua-mobile": "?0",
        "sec-ch-ua-platform": '"Windows"',
    }
}

# SerpAPI Settings
SERPAPI_CONFIG = {
    "search_results_limit": 1,
    "search_query_template": 'site:zillow.com "{address}"'
}

# Dropbox
DROPBOX_APP_KEY = os.getenv("DROPBOX_APP_KEY")
if DROPBOX_APP_KEY is None:
    raise ValueError("DROPBOX_APP_KEY is not set")
DROPBOX_APP_SECRET = os.getenv("DROPBOX_APP_SECRET")
if DROPBOX_APP_SECRET is None:
    raise ValueError("DROPBOX_APP_SECRET is not set")
DROPBOX_REFRESH_TOKEN = os.getenv("DROPBOX_REFRESH_TOKEN")
if DROPBOX_REFRESH_TOKEN is None:
    raise ValueError("DROPBOX_REFRESH_TOKEN is not set")

# DocuSign Configuration
DOCUSIGN_INTEGRATION_KEY = os.getenv("DOCUSIGN_INTEGRATION_KEY")
DOCUSIGN_USER_ID = os.getenv("DOCUSIGN_USER_ID")

if DEVELOPMENT_SETTINGS == "PRODUCTION":
    DOCUSIGN_API_ACCOUNT_BASE_URI = os.getenv("DOCUSIGN_API_ACCOUNT_BASE_URI_PRO")
    DOCUSIGN_AUTH_HOSTNAME = os.getenv("DOCUSIGN_AUTH_HOSTNAME_PRO")
else:
    DOCUSIGN_API_ACCOUNT_BASE_URI = os.getenv("DOCUSIGN_API_ACCOUNT_BASE_URI_TEST") 
    DOCUSIGN_AUTH_HOSTNAME = os.getenv("DOCUSIGN_AUTH_HOSTNAME_TEST")

DOCUSIGN_API_ACCOUNT_ID = os.getenv("DOCUSIGN_API_ACCOUNT_ID")
DOCUSIGN_PRIVATE_KEY = os.getenv("DOCUSIGN_PRIVATE_KEY")

# Deadline Reminder Configuration
# Set to None to disable automatic execution on server startup
# Set to an email address to enable test mode (sends only to that email)
DEADLINE_REMINDER_TEST_EMAIL = None  # os.getenv("DEADLINE_REMINDER_TEST_EMAIL")

# Logging Configuration
LOG_LEVEL: str = "INFO".upper()
LOG_FILE: str = "estate_parrot.log"
LOG_FORMAT: str = '%(asctime)s - [%(levelname)s] - %(name)s - (%(filename)s:%(lineno)d) - %(message)s'
MAX_LOG_SIZE: int = 10 * 1024 * 1024  # 10 MB
BACKUP_COUNT: int = 5  # Keep 5 backup logs

# Import and setup logging after all config variables are defined
logging_context = LoggingContext()
setup_logging(logging_context, warning_callback=warning_callback, error_callback=error_callback)
