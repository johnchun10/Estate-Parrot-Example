"""
Fill PDF MCP Service

Provides PDF form filling capabilities as MCP tools for the email automation system.
"""

import logging
import os
import base64
import json
import time
from pathlib import Path

from typing import Dict, Any, Optional
from fastmcp import FastMCP

from email_parser import Attachment
from database.database_helpers import get_unfilled_pdf_names_and_summaries, get_saved_templates as db_get_saved_templates, get_unfilled_pdf_by_filename, get_template_by_filename, save_template as db_save_template, get_unfilled_pdf_summary_by_filename
from database.database import SQLDB
from .pdf_processor import AndeanAPI
from services.nlp.nlp_service import NlpService
from services.nlp.gemini_api import GeminiAPI

logger = logging.getLogger(__name__)

mcp: FastMCP = FastMCP("Fill PDF Service")
_andean_api: Optional[AndeanAPI] = None

def get_andean_api() -> Optional[AndeanAPI]:
    """Get or create Andean API instance"""
    global _andean_api
    if _andean_api is None:
        api_url = os.getenv("ANDEAN_API_URL")
        api_key = os.getenv("ANDEAN_API_KEY")
        gemini_api_key = os.getenv("GEMINI_API_KEY")
        if api_url and api_key and gemini_api_key:
            db = SQLDB()
            gemini_api = GeminiAPI("gemini-1.5-flash", gemini_api_key)
            nlp_service = NlpService(gemini_api)
            _andean_api = AndeanAPI(db, nlp_service, api_url, api_key)
        else:
            return None
    return _andean_api

def extract_pdf_fields(
    attachment_file_path: str
) -> Dict[str, Any]:
    """
    Extract form fields from a PDF without filling it.
    
    Args:
        attachment_file_path: Path to the PDF file on disk
        
    Returns:
        Dict containing extracted field information
    """
    import logging
    logger = logging.getLogger(__name__)
    
    logger.info(f"Starting PDF field extraction: {attachment_file_path}")
    
    api = get_andean_api()
    if not api:
        logger.error("Andean API not configured")
        return {
            "success": False,
            "error": "Andean API not configured (missing API_URL or API_KEY)"
        }

    if not os.path.exists(attachment_file_path):
        logger.error(f"File not found: {attachment_file_path}")
        return {
            "success": False,
            "error": f"File not found: {attachment_file_path}"
        }
    
    try:
        with open(attachment_file_path, 'rb') as f:
            file_data = f.read()
    except Exception as e:
        logger.error(f"Failed to read file: {e}")
        return {
            "success": False,
            "error": f"Failed to read file: {str(e)}"
        }
    
    if not file_data.startswith(b'%PDF'):
        logger.error("File does not appear to be a valid PDF")
        return {
            "success": False,
            "error": "File does not appear to be a valid PDF"
        }
    
    attachment_data = base64.b64encode(file_data).decode('utf-8')
    attachment_filename = os.path.basename(attachment_file_path)
    
    attachment = Attachment(
        filename=attachment_filename,
        base64_data=attachment_data,
        decoded_data=file_data
    )
    
    result = api.extract_pdf_info(attachment)
    
    if not result:
        logger.error("PDF field extraction failed - no result returned")
        return {
            "success": False,
            "error": "Failed to extract PDF fields"
        }
    
    logger.info("PDF field extraction completed successfully")
    return {
        "success": True,
        "fields": result.get("fields"),
        "tags": result.get("tags"),
        "summary": result.get("summary"),
        "message": f"Successfully extracted fields from: {attachment_filename}"
    }

def fill_and_name_current_pdfs(
    client_email: str,
    thread_id: str,
    attached_pdf_paths: list[str],
    new_kvs: dict[str, Any]
) -> Dict[str, Any]:
    """
    CRITICAL: This function requires new_kvs to be extracted from the email body with the extract_all() function from the NLP Service. 
    It is okay to use an empty new_kvs, if there is a PDF to fill (this function will use user defaults and previous thread kvs).
    Similarly, the user does not need to have an attached PDF to call this function. 
    CRITICAL: If the user provides data, this function should be called, even if there are no attached PDFs.
    In this case, attached_pdf_paths should be an empty list.
    This function will merge the new_kvs with the rest of the kvs for the thread.
    Fill the current PDFs with the provided data using the Andean API, and names the filled PDFs based on the PDF summary.
    The current PDFs are the most recently set of PDFs sent in the email thread.
    If PDFs are attached to the email, they should be in the attached_pdf_paths.
    If no PDFs are attached, the current PDFs are the most recently set of PDFs sent in the email thread,
    which this function will retrieve from the database and fill.
    The new_kvs are the key-value pairs extracted from the email body.
    This function will merge the new_kvs with the rest of the kvs for the thread.
    The filled PDFs are saved to disk and file paths are returned.
    The failed fills are returned as a list of filenames.
    The ambiguous fields are returned as a list of field names in the PDF that are ambiguous, which should be sent to the user as questions.

    Args:
        client_email: Email of the client
        thread_id: ID of the thread
        attached_pdf_paths: List of file paths to PDF files (not directories)
        new_kvs: Dictionary of new key-value pairs, extracted from the email body

    Returns:
        {
            "success": bool,
            "filled_pdfs_file_paths": list[str] | None,  # Use these paths with DocuSign tools
            "ambiguous_fields": list[str] | None,
            "failed_fills": list[str] | None,
            "error": str | None
        }
    """
    import logging
    logger = logging.getLogger(__name__)
    
    api = get_andean_api()
    if not api:
        return {
            "success": False,
            "filled_pdfs_file_paths": None,
            "failed_fills": None,
            "error": "Andean API not configured"
        }
    
    # Convert file paths to Attachment objects
    attached_pdfs = []
    for pdf_file_path in attached_pdf_paths:
        pdf_file = Path(pdf_file_path)
        if not (pdf_file.exists() and pdf_file.suffix.lower() == '.pdf'):
            logger.warning(f"PDF file not found or not a PDF: {pdf_file_path}")
            continue
        try:
            with open(pdf_file, 'rb') as f:
                file_data = f.read()
            attachment_data = base64.b64encode(file_data).decode('utf-8')
            attachment = Attachment(
                filename=pdf_file.name,
                base64_data=attachment_data,
                decoded_data=file_data
            )
            attached_pdfs.append(attachment)
            logger.info(f"Attached PDF: {pdf_file}")
        except Exception as e:
            logger.error(f"Failed to read PDF {pdf_file}: {e}")
    
    result = api.fill_persist_rename_current_pdfs(client_email, thread_id, attached_pdfs, new_kvs)
    if result is None:
        return {
            "success": False,
            "filled_pdfs_file_paths": None,
            "failed_fills": None,
            "error": "No current PDFs found or processing failed"
        }
    
    filled_pdfs, failed_fills = result
    
    # Save filled PDFs to disk and collect file paths
    attachments_dir = Path("attachments")
    attachments_dir.mkdir(exist_ok=True)
    
    filled_pdf_file_paths = []
    ambiguous_fields = []
    for i, filled_pdf in enumerate(filled_pdfs):
        try:
            filled_pdf_base64 = filled_pdf['filled_pdf_base64_str']
            filled_pdf_bytes = base64.b64decode(filled_pdf_base64)
            ambiguous_fields.extend(filled_pdf['ambiguous_fields'])
            
            # Ensure consistent path construction - always use just the filename
            filename = Path(filled_pdf['filename']).name  # Extract just the filename part
            filled_file_path = attachments_dir / filename
            
            logger.info(f"Saving filled PDF: filename='{filled_pdf['filename']}' -> path='{filled_file_path.as_posix()}'")
            
            with open(filled_file_path, 'wb') as f:
                f.write(filled_pdf_bytes)
            
            filled_pdf_file_paths.append(filled_file_path.as_posix())
        except Exception as e:
            logger.error(f"Failed to save filled PDF {i}: {e}")
            failed_fills.append(f"filled_pdf_{i}")
    
    return {
        "success": True,
        "filled_pdfs_file_paths": filled_pdf_file_paths,
        "failed_fills": failed_fills,
        "ambiguous_fields": ambiguous_fields,
        "error": "None" 
    }


def fill_and_name_current_pdfs_with_scraped_data(
    client_email: str,
    thread_id: str,
    attached_pdf_paths: list[str],
    new_kvs: dict[str, Any],
    scraped_data: dict[str, Any]
) -> Dict[str, Any]:
    """
    CRITICAL: This function requires new_kvs to be extracted from the email body with the extract_all() function from the NLP Service. 
    This function also requires scraped_data to be extracted from the scraping service.
    It is okay to use an empty new_kvs, if there is a PDF to fill (this function will use user defaults and previous thread kvs).
    This function will merge the new_kvs with the rest of the kvs for the thread.
    Fill the current PDFs with the provided data using the Andean API, and names the filled PDFs based on the PDF summary.
    The current PDFs are the most recently set of PDFs sent in the email thread.
    If PDFs are attached to the email, they should be in the attached_pdf_paths.
    If no PDFs are attached, the current PDFs are the most recently set of PDFs sent in the email thread,
    which this function will retrieve from the database and fill.
    The new_kvs are the key-value pairs extracted from the email body.
    This function will merge the new_kvs with the rest of the kvs for the thread.
    The filled PDFs are saved to disk and file paths are returned.
    The failed fills are returned as a list of filenames.
    The ambiguous fields are returned as a list of field names in the PDF that are ambiguous.
    The ambiguous fields should be sent to the user as questions in the final response email.

    Args:
        client_email: Email of the client
        thread_id: ID of the thread
        attached_pdf_paths: List of file paths to PDF files (not directories)
        new_kvs: Dictionary of new key-value pairs, extracted from the email body
        scraped_data: Dictionary of data about the property, scraped from the scraping service

    Returns:
        {
            "success": bool,
            "filled_pdfs_file_paths": list[str] | None,
            "ambiguous_fields": list[str] | None,
            "failed_fills": list[str] | None,
            "error": str | None
        }
    """
    
    api = get_andean_api()
    if not api:
        return {
            "success": False,
            "filled_pdfs_file_paths": None,
            "failed_fills": None,
            "error": "Andean API not configured"
        }
    
    # Convert file paths to Attachment objects
    attached_pdfs = []
    for pdf_file_path in attached_pdf_paths:
        pdf_file = Path(pdf_file_path)
        if not (pdf_file.exists() and pdf_file.suffix.lower() == '.pdf'):
            logger.warning(f"PDF file not found or not a PDF: {pdf_file_path}")
            continue
        try:
            with open(pdf_file, 'rb') as f:
                file_data = f.read()
            attachment_data = base64.b64encode(file_data).decode('utf-8')
            attachment = Attachment(
                filename=pdf_file.name,
                base64_data=attachment_data,
                decoded_data=file_data
            )
            attached_pdfs.append(attachment)
            logger.info(f"Attached PDF: {pdf_file}")
        except Exception as e:
            logger.error(f"Failed to read PDF {pdf_file}: {e}")
    
    result = api.fill_persist_rename_current_pdfs_with_scraped(client_email, thread_id, attached_pdfs, new_kvs, scraped_data)
    if result is None:
        return {
            "success": False,
            "filled_pdfs_file_paths": None,
            "failed_fills": None,
            "error": "No current PDFs found or processing failed"
        }
    
    filled_pdfs, failed_fills = result
    
    # Save filled PDFs to disk and collect file paths
    attachments_dir = Path("attachments")
    attachments_dir.mkdir(exist_ok=True)
    
    filled_pdf_file_paths = []
    ambiguous_fields = []
    for i, filled_pdf in enumerate(filled_pdfs):
        try:
            filled_pdf_base64 = filled_pdf['filled_pdf_base64_str']
            filled_pdf_bytes = base64.b64decode(filled_pdf_base64)
            ambiguous_fields.extend(filled_pdf['ambiguous_fields'])
            
            # Ensure consistent path construction - always use just the filename
            filename = Path(filled_pdf['filename']).name  # Extract just the filename part
            filled_file_path = attachments_dir / filename
            
            logger.info(f"Saving filled PDF: filename='{filled_pdf['filename']}' -> path='{filled_file_path.as_posix()}'")
            
            with open(filled_file_path, 'wb') as f:
                f.write(filled_pdf_bytes)
            
            filled_pdf_file_paths.append(filled_file_path.as_posix())
        except Exception as e:
            logger.error(f"Failed to save filled PDF {i}: {e}")
            failed_fills.append(f"filled_pdf_{i}")
    
    logger.info(f"Ambiguous fields: {ambiguous_fields}")
    
    return {
        "success": True,
        "filled_pdfs_file_paths": filled_pdf_file_paths,
        "failed_fills": failed_fills,
        "ambiguous_fields": ambiguous_fields,
        "error": "None" 
    }

@mcp.tool()
def fill_and_name_pdfs(
    client_email: str,
    thread_id: str,
    pdf_paths: list[str],
    new_kvs: dict[str, Any]
) -> Dict[str, Any]:
    """
    Fill specific PDF files with provided data and name the filled PDFs based on content.
    
    **WHEN TO USE**: 
    - User provides data that could fill forms/contracts
    - You have specific PDF file paths (from email attachments OR from get_template_filepath)
    
    **WORKFLOW FOR MISSING PDFs**: 
    If user provides data but no PDFs are attached:
    1. Call get_saved_templates(client_email) to find available templates
    2. Call get_template_filepath(client_email, template_filename) for each template
    3. Call this function with the retrieved file paths
    
    **WHAT IT DOES**:
    - Fills the PDFs provided in pdf_paths with new_kvs data
    - Merges new_kvs with existing thread data and client defaults
    - Returns filled PDF file paths
    
    Args:
        client_email: Email of the client
        thread_id: ID of the thread
        pdf_paths: List of input file paths to PDF files. Get these from attachments or get_template_filepath.
        new_kvs: Dictionary of new key-value pairs extracted from email body using extract_all()

    Returns:
        {
            "success": boolean
            "filled_pdfs_file_paths": list[str] | None,  # File paths to use with other tools
            "failed_fills": list[str] | None,
            "ambiguous_fields": list[str] | None,  # Questions to ask user
            "error": str | None
        }
    """
    # Save function arguments to JSON file in src directory
    args_data = {
        "timestamp": time.time(),
        "function": "fill_and_name_pdfs", 
        "client_email": client_email,
        "thread_id": thread_id,
        "pdf_paths": pdf_paths,
        "new_kvs": new_kvs
    }
    
    src_dir = Path("src")
    src_dir.mkdir(exist_ok=True)
    args_filename = f"fill_and_name_pdfs_args_{int(time.time())}.json"
    args_filepath = src_dir / args_filename
    
    try:
        with open(args_filepath, 'w') as f:
            json.dump(args_data, f, indent=2, default=str)
        logger.info(f"Saved function arguments to {args_filepath}")
    except Exception as e:
        logger.error(f"Failed to save function arguments: {e}")
    
    logger.info(f"fill_and_name_pdfs called with args: {client_email}, {thread_id}, {pdf_paths}, {new_kvs}")
    logger.info("About to initialize attached_pdfs list")

    api = get_andean_api()
    if not api:
        return {
            "success": False,
            "error": "Andean API not configured"
        }
    
    # Convert file paths to Attachment objects
    attached_pdfs = []
    for pdf_file_path in pdf_paths:
        pdf_file = Path(pdf_file_path)
        if not (pdf_file.exists() and pdf_file.suffix.lower() == '.pdf'):
            logger.warning(f"PDF file not found or not a PDF: {pdf_file_path}")
            continue
        try:
            with open(pdf_file, 'rb') as f:
                file_data = f.read()
            
            # Validate PDF data
            if not file_data.startswith(b'%PDF'):
                logger.error(f"File {pdf_file_path} does not appear to be a valid PDF (missing PDF header)")
                continue
            
            if len(file_data) == 0:
                logger.error(f"File {pdf_file_path} is empty")
                continue
                
            attachment_data = base64.b64encode(file_data).decode('utf-8')
            attachment = Attachment(
                filename=pdf_file.name,
                base64_data=attachment_data,
                decoded_data=file_data
            )
            attached_pdfs.append(attachment)
            logger.info(f"Attached PDF: {pdf_file} (size: {len(file_data)} bytes)")
        except Exception as e:
            logger.error(f"Failed to read PDF {pdf_file}: {e}")
    
    result = api.fill_persist_rename_pdfs(client_email, thread_id, attached_pdfs, new_kvs)
    if result is None:
        return {
            "success": False,
            "error": "No current PDFs found or processing failed"
        }
    
    filled_pdfs, failed_fills = result
    
    # Save filled PDFs to disk and collect file paths
    attachments_dir = Path("attachments")
    attachments_dir.mkdir(exist_ok=True)
    
    filled_pdf_file_paths = []
    ambiguous_fields = []
    for i, filled_pdf in enumerate(filled_pdfs):
        try:
            filled_pdf_base64 = filled_pdf['filled_pdf_base64_str']
            filled_pdf_bytes = base64.b64decode(filled_pdf_base64)
            ambiguous_fields.extend(filled_pdf['ambiguous_fields'])
            
            # Ensure consistent path construction - always use just the filename
            filename = Path(filled_pdf['filename']).name  # Extract just the filename part
            filled_file_path = attachments_dir / filename
            
            logger.info(f"Saving filled PDF: filename='{filled_pdf['filename']}' -> path='{filled_file_path.as_posix()}'")
            
            with open(filled_file_path, 'wb') as f:
                f.write(filled_pdf_bytes)
            
            filled_pdf_file_paths.append(filled_file_path.as_posix())
        except Exception as e:
            logger.error(f"Failed to save filled PDF {i}: {e}")
            failed_fills.append(f"filled_pdf_{i}")
    
    logger.info(f"Ambiguous fields: {ambiguous_fields}")
    
    # Prepare final response
    final_response = {
        "success": True,
        "filled_pdfs_file_paths": filled_pdf_file_paths,
        "failed_fills": failed_fills,
        "ambiguous_fields": ambiguous_fields,
        "error": "None" 
    }
    
    # Update the JSON file with the final response (only for successful returns)
    try:
        if args_filepath.exists():
            with open(args_filepath, 'r') as f:
                args_data = json.load(f)
            args_data["final_response"] = final_response
            args_data["completion_timestamp"] = time.time()
            with open(args_filepath, 'w') as f:
                json.dump(args_data, f, indent=2, default=str)
            logger.info(f"Updated function arguments file with final response: {args_filepath}")
    except Exception as e:
        logger.error(f"Failed to update function arguments file with response: {e}")
    
    return final_response


@mcp.tool()
def get_thread_pdfs(thread_id: str):
    """
    Get the names and summaries of the PDFs in the thread.
    This function can be used to determine which PDF the client is referencing.
    This function does not return filepaths, only names and summaries.
    """
    db = SQLDB()
    pdfs = get_unfilled_pdf_names_and_summaries(db, thread_id)
    if pdfs is None:
        return {
            "success": False,
        }
    return {
        "success": True,
        "pdf_names": [pdf[0] for pdf in pdfs],
        "pdf_summaries": [pdf[1] for pdf in pdfs],
    }

@mcp.tool()
def get_saved_templates(client_email: str):
    """
    Get list of all saved templates for a client (names and summaries only, not file paths).
    
    **WHEN TO USE**:
    - User provides data but has no PDF attachments in their email
    - User asks "what templates do I have?" or "show me my saved forms"  
    - User wants to select a specific template by name
    - As first step to get template names before calling get_template_filepath
    
    **TYPICAL WORKFLOW**:
    When user provides form data but no attachments:
    1. Call this function to get available template names
    2. Call get_template_filepath(client_email, template_filename) for each template
    3. Call fill_and_name_pdfs with the file paths from step 2
    
    Args:
        client_email: Email of the client

    Returns:
        {
            "success": bool,
            "template_names": list[str],     # List of template filenames to use with get_template_filepath
            "template_summaries": list[str], # List of template descriptions
        }
    """
    db = SQLDB()
    templates = db_get_saved_templates(db, client_email)
    if templates is None:
        return {
            "success": False,
        }
    return {
        "success": True,
        "template_names": [template[0] for template in templates],
        "template_summaries": [template[1] for template in templates],
    }

@mcp.tool()
def get_pdf_filepath(thread_id: str, pdf_name: str):
    """
    Get the filepath of the PDF, given an exact filename.
    This function can be used to get the filepath of the PDF.
    If a user wants to fill a PDF in the thread, this function should be used to get the filepath of the PDF.
    This function should not be called on PDFs attached to the current email in the thread,
    as they will already be saved to a filepath, which you are provided with.
    Args:
        thread_id: ID of the thread
        pdf_name: Name of the PDF

    Returns:
        {
            "success": bool,
            "filepath": str,
        }
    """
    
    db = SQLDB()
    pdf = get_unfilled_pdf_by_filename(db, thread_id, pdf_name)
    if pdf is None:
        return {
            "success": False,
        }
    base_dir = Path("attachments")
    dir = base_dir / pdf_name
    with open(dir, 'wb') as f:
        f.write(pdf)
    return {
        "success": True,
        "filepath": dir.as_posix(),
    }

@mcp.tool()
def get_template_filepath(client_email: str, template_filename: str):
    """
    Get the file path of a saved template by retrieving it from database and saving to disk.
    
    **WHEN TO USE**:
    - After calling get_saved_templates to get template names
    - You need actual file paths to use with fill_and_name_pdfs
    - User wants to use a specific template by exact filename
    
    **WORKFLOW STEP**: This is step 2 in the template filling process:
    1. get_saved_templates(client_email) → get template names
    2. get_template_filepath(client_email, template_filename) → get file paths (THIS TOOL)
    3. fill_and_name_pdfs(client_email, thread_id, file_paths, new_kvs) → fill templates
    
    Args:
        client_email: Email of the client
        template_filename: Exact filename from get_saved_templates (e.g., "My Contract.pdf")

    Returns:
        {
            "success": bool,
            "filepath": str,  # File path to use with fill_and_name_pdfs
        }
    """
    db = SQLDB()
    template = get_template_by_filename(db, client_email, template_filename)
    if template is None:
        logger.error(f"Template {template_filename} not found for client {client_email}")
        return {
            "success": False,
        }

    # Validate template data
    if not isinstance(template, bytes) or len(template) == 0:
        logger.error(f"Template {template_filename} has invalid data: type={type(template)}, length={len(template) if hasattr(template, '__len__') else 'N/A'}")
        return {
            "success": False,
        }
    
    if not template.startswith(b'%PDF'):
        logger.error(f"Template {template_filename} does not appear to be a valid PDF (missing PDF header)")
        return {
            "success": False,
        }

    filepath = Path("attachments") / template_filename
    try:
        with open(filepath, 'wb') as f:
            f.write(template)
        logger.info(f"Saved template {template_filename} to filepath {filepath} (size: {len(template)} bytes)")
    except Exception as e:
        logger.error(f"Failed to save template {template_filename} to filepath {filepath}: {e}")
        return {
            "success": False,
        }
    
    logger.info(f"Saved template {template_filename} to filepath {filepath}")
    return {
        "success": True,
        "filepath": filepath.as_posix(),
    }

@mcp.tool()
def save_template(client_email: str, thread_id: str, template_filepath: str) -> bool:
    """
    Save the template to the database.
    This function should be called whenever there is a template to save.
    The template must be an unfilled PDF attached to the email, which the user specifies to save.
    Args:
        client_email: Email of the client
        thread_id: ID of the thread
        template_filepath: Filepath of the template to save

    Returns:
        success: bool (did the operation succeed?)
    """
    db = SQLDB()
    template_name = Path(template_filepath).name
    with open(template_filepath, 'rb') as f:
        template_bytes = f.read()
    summary = get_unfilled_pdf_summary_by_filename(db, thread_id, template_name)
    if summary is None:
        return False
    attachment = Attachment(
        filename=template_name,
        base64_data=base64.b64encode(template_bytes).decode('utf-8'),
        decoded_data=template_bytes
    )
    # TODO dependency
    filename = attachment.filename
    file = attachment.decoded_data
    success = db_save_template(db, client_email, filename, file, summary)
    logger.info(f"Saved template {template_name} to database with success: {success}")
    return success