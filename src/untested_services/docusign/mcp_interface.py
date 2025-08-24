"""
DocuSign MCP Service

Provides DocuSign integration as MCP tools for document signing workflows.
Integrates with existing DocuSign service classes while exposing MCP interface.
"""

from typing import Dict, Any, Optional
import logging
import traceback

from fastmcp import FastMCP

# Import configuration from config.py
import sys
from pathlib import Path
sys.path.append(str(Path(__file__).parent.parent.parent))
import config

# Import the simplified pipeline functions
from services.docusign.pdf_docusign_pipeline import PDFDocuSignPipeline, SimpleEmailService
from database.database import SQLDB # Import SQLDB for the new fill_pdfs_workflow MCP tool
from services.docusign.docusign_service import DocuSignService

# Create FastMCP instance
mcp = FastMCP("DocuSign Service")

logger = logging.getLogger(__name__)

# Check DocuSign configuration
def _check_docusign_config() -> Dict[str, Any]:
    """
    Check if DocuSign is properly configured.
    """
    required_config_vars = [
        ('DOCUSIGN_INTEGRATION_KEY', config.DOCUSIGN_INTEGRATION_KEY),
        ('DOCUSIGN_USER_ID', config.DOCUSIGN_USER_ID),
        ('DOCUSIGN_API_ACCOUNT_BASE_URI', config.DOCUSIGN_API_ACCOUNT_BASE_URI),
        ('DOCUSIGN_API_ACCOUNT_ID', config.DOCUSIGN_API_ACCOUNT_ID),
        ('DOCUSIGN_AUTH_HOSTNAME', config.DOCUSIGN_AUTH_HOSTNAME),
        ('DOCUSIGN_PRIVATE_KEY', config.DOCUSIGN_PRIVATE_KEY)
    ]

    missing_vars = []
    for var_name, var_value in required_config_vars:
        if not var_value:
            missing_vars.append(var_name)

    if missing_vars:
        return {
            "configured": False,
            "missing_vars": missing_vars,
            "error": f"DocuSign not configured. Missing environment variables: {', '.join(missing_vars)}"
        }

    return {"configured": True}

# Lazily-initialized pipeline instance (singleton for this module)
_pipeline: Optional[PDFDocuSignPipeline] = None

def get_pipeline() -> PDFDocuSignPipeline:
    """Return the shared PDF-DocuSign pipeline instance, creating it on first use."""
    global _pipeline
    if _pipeline is None:
        db = SQLDB()
        docusign_service = DocuSignService()
        email_service = SimpleEmailService()

        _pipeline = PDFDocuSignPipeline(
            db=db,
            andean_api=None,  # PDF filling handled by separate service
            docusign_service=docusign_service,
            email_service=email_service,
        )
    return _pipeline

@mcp.tool()
def handle_pdf_docusign_workflow(
    thread_id: str,
    client_email: str,
    email_body: Optional[str] = None
) -> Dict[str, Any]:
    """
    Initiates or progresses the DocuSign workflow for a given email thread.

    This tool assumes that PDFs have already been filled and saved to the database
    via the `fill_pdfs_and_notify` tool. It then automatically determines the current
    state and executes the next step in the DocuSign process:
    - Step 2: Prepare signer mapping request if PDFs filled but no mapping
    - Step 3: Prepare confirmation request if mapping exists but not confirmed
    - Step 4: Send DocuSign envelope if all conditions met

    **Key Capabilities:**
    - Automatically progresses the workflow based on the current state (DB flags).
    - Can extract initial signer mappings directly from the `email_body` if provided at Step 1 (no mapping in DB).
    - Can process modifications to existing signer mappings from `email_body` (e.g., "change Buyer 2 to blank", "assign John Doe to Seller 1").
    - Can detect confirmation (`"CONFIRM"`) from `email_body` to proceed to envelope sending.
    - Designed to avoid misinterpreting DocuSign-related instructions as general data for other tools (like `client_defaults`).

    Args:
        thread_id: Email thread identifier
        client_email: Client's email address
        email_body: Content of incoming email (optional), used for processing
                    signer mapping, modifications, or confirmations.

    Returns:
        Dict containing workflow status, next steps, and email content to send
    """
    logger.info(f"🔄 DocuSign Workflow: Processing thread {thread_id}")
    
    try:
        # Check DocuSign configuration
        config_check = _check_docusign_config()
        if not config_check["configured"]:
            logger.error(f"❌ DocuSign: Configuration check failed: {config_check['error']}")
            return {
                "success": False,
                "error": config_check["error"],
                "configuration_required": True,
                "missing_variables": config_check.get("missing_vars", []),
                "email_content": f"<p>I apologize, but DocuSign is not properly configured. Missing: {', '.join(config_check.get('missing_vars', []))}</p>",
                "email_format": "html"
            }
    
        # Get (or create) the shared pipeline instance
        pipeline = get_pipeline()

        # Run the pipeline for this thread
        result = pipeline.run_pipeline(
            thread_id=thread_id,
            client_email=client_email,
            email_body=email_body  # Pass email_body to allow for confirmation processing
        )
        
        logger.info(f"✅ DocuSign Workflow: {result.get('step', 'UNKNOWN')} - {result.get('action', 'No action')}")
        
        # Extract email content from the result if present
        email_content = result.get('email_content')
        pdf_attachments = result.get('attachments', []) # Changed from pdf_attachments to attachments

        if email_content:
            response = {
                "success": True,
                "workflow_result": result,
                "email_content": email_content,
                "email_format": "html",  # Indicate this is HTML content
                "should_send_email": True  # Signal to agent orchestrator to use this as the email reply
            }
            
            # Add PDF attachments (which are now file paths) directly if present
            if pdf_attachments:
                response["pdf_attachments"] = pdf_attachments
                
            return response
        else:
            # For steps that don't need email responses (like successful envelope sending)
            step = result.get('step', 'UNKNOWN')
            if step == 'STEP_4_COMPLETE':
                email_content = f"<p>Great! Your DocuSign envelope has been sent successfully (ID: {result.get('envelope_id', 'N/A')}). All signers will receive an email with instructions to sign the document(s).</p>"
            elif step == 'STEP_4_FAILED':
                email_content = f"<p>I apologize, but there was an issue sending your DocuSign envelope: {result.get('error', 'Unknown error')}. Please try again or contact support.</p>"
            elif step == 'WAITING_FOR_FILLED_PDFS':
                email_content = "<p>Please fill your PDFs first before proceeding with DocuSign. Attach your PDFs to an email and I'll process them for you.</p>"
            else:
                email_content = f"<p>DocuSign workflow progressed to: {result.get('action', 'Unknown action')}</p>"
            
            return {
                "success": True,
                "workflow_result": result,
                "email_content": email_content,
                "email_format": "html",
                "should_send_email": True
            }

    except Exception as e:
        logger.error(f"❌ DocuSign Workflow: Unexpected error: {str(e)}")
        logger.error(f"❌ DocuSign Workflow: Traceback: {traceback.format_exc()}")
        return {
            "success": False,
            "error": f"Workflow error: {str(e)}",
            "debug_info": f"Unexpected error: {type(e).__name__} - {str(e)}",
            "email_content": f"<p>I apologize, but there was an error processing your DocuSign request: {str(e)}</p>",
            "email_format": "html",
            "should_send_email": True
        }

@mcp.tool()
def check_docusign_configuration() -> Dict[str, Any]:
    """
    This diagnostic tool verifies that all required DocuSign environment variables
    and credentials are properly set up before attempting to send documents.
    
    Args:
        None - This tool takes no parameters
        
    Returns:
        Dict containing:
        - success: Always True (this check never fails, only reports status)
        - configured: True if DocuSign is ready to use, False if missing configuration
        - status: "ready" or "needs_configuration"
        - missing_variables: List of environment variables that need to be set
        - message: Human-readable status description
    """
    config_check = _check_docusign_config()
    return {
        "success": True,
        "configured": config_check["configured"],
        "status": "ready" if config_check["configured"] else "needs_configuration",
        "missing_variables": config_check.get("missing_vars", []),
        "message": config_check.get("error", "DocuSign is properly configured")
    } 
