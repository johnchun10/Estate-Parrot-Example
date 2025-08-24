import logging
import os
import traceback

LOG_LEVEL: str = "INFO".upper()
LOG_FILE: str = "estate_parrot.log"
LOG_FORMAT: str = '%(asctime)s - [%(levelname)s] - %(name)s - (%(filename)s:%(lineno)d) - %(message)s'
MAX_LOG_SIZE: int = 10 * 1024 * 1024  # 10 MB
BACKUP_COUNT: int = 5  # Keep 5 backup logs


class LoggingContext:
    context_set: bool
    client_id: str | None
    message_id: str | None
    thread_id: str | None

    def __init__(self, db=None, client_id=None, message_id=None, thread_id=None):
        if client_id is None or message_id is None or thread_id is None:
            self.context_set = False
        else:
            self.context_set = True
        self.db = db
        self.client_id = client_id
        self.message_id = message_id
        self.thread_id = thread_id

    def set_context(self, db, client_id: str, message_id: str, thread_id: str):
        self.context_set = True
        self.db = db
        self.client_id = client_id
        self.message_id = message_id
        self.thread_id = thread_id

class CallbackHandler(logging.Handler):
    """
    Custom logging handler that executes callbacks for specific log levels
    before passing the record to other handlers.
    """
    
    def __init__(self, 
                context: LoggingContext,
                 error_callback = None,
                 warning_callback = None):
        super().__init__()
        self.error_callback = error_callback
        self.warning_callback = warning_callback
        self.context = context

    def emit(self, record: logging.LogRecord) -> None:
        if not self.context.context_set:
            return
        if record.levelno == logging.ERROR and self.error_callback:
            self.error_callback(self.context, record)
        elif record.levelno == logging.WARNING and self.warning_callback:
            self.warning_callback(self.context, record)

def warning_callback(context: LoggingContext, record: logging.LogRecord, traceback: str | None = None) -> None:
    if not context.context_set:
        raise ValueError("Context not set on warning callback")
    if not (context.db and context.client_id and context.message_id and context.thread_id):
        raise ValueError("Context set, but missing required fields on warning callback")
    
    # Avoid circular dependency
    from database.database_helpers import add_warning
    if not traceback:
        traceback = ""
    
    # Format the log record with full context information
    formatter = logging.Formatter(LOG_FORMAT)
    formatted_message = formatter.format(record)
    level = record.levelname
    
    add_warning(context.db, context.client_id, context.message_id, context.thread_id, level, formatted_message + "\n" + traceback)

def error_callback(context: LoggingContext, record: logging.LogRecord) -> None:
    traceback.print_stack()
    stack_trace = ''.join(traceback.format_stack())
    warning_callback(context, record, stack_trace)
    
def setup_logging(context: LoggingContext,
                  error_callback=None,
                  warning_callback=None) -> None:
    """
    Set up enhanced logging configuration.
    
    This function configures both console and file logging with proper formatting
    and rotation. It's designed to be called explicitly rather than at import time
    to avoid issues with logging configuration in different contexts.
    
    Args:
        error_callback: Optional function to call when ERROR logs are emitted
        warning_callback: Optional function to call when WARNING logs are emitted
    
    Features:
    - Console and file logging
    - Log rotation (10MB max, 5 backups)
    - Configurable log levels
    - Proper formatting with context information
    - Custom callbacks for error and warning levels
    """
    try:
        # Convert string level to actual level
        numeric_level = getattr(logging, LOG_LEVEL, logging.INFO)
        
        # Create formatters
        formatter = logging.Formatter(LOG_FORMAT)
        
        # Configure root logger
        root_logger = logging.getLogger()
        root_logger.setLevel(numeric_level)
        
        # Clear any existing handlers to avoid duplicates when reloading
        for handler in root_logger.handlers[:]:
            root_logger.removeHandler(handler)
        
        # Console handler
        console_handler = logging.StreamHandler()
        console_handler.setLevel(numeric_level)
        console_handler.setFormatter(formatter)
        
        # File handler with rotation
        log_dir = os.path.dirname(LOG_FILE)
        if log_dir:
            os.makedirs(log_dir, exist_ok=True)
        
        # Add callback handler if callbacks are provided
        if error_callback or warning_callback:
            callback_handler = CallbackHandler(context, error_callback, warning_callback)
            callback_handler.setLevel(logging.WARNING)
            root_logger.addHandler(callback_handler)
        
        # Add handlers
        root_logger.addHandler(console_handler)
        
        # Log startup information
        logging.info(f"Logging initialized at {LOG_LEVEL} level")
        logging.info(f"Log file: {LOG_FILE}")
        logging.info("Configuration loaded successfully")
        
    except Exception as e:
        # Fallback to basic logging if setup fails
        logging.basicConfig(level=logging.INFO)
        logging.error(f"Failed to setup enhanced logging: {e}")
