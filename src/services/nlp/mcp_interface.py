from fastmcp import FastMCP
from typing import List, Dict, Any
import logging

from config import GEMINI_API_KEY
from services.nlp.gemini_api import GeminiAPI
from services.nlp.nlp_service import NlpService

logger = logging.getLogger(__name__)

mcp: FastMCP = FastMCP("NLP Service")
_gemini_api = None
_nlp_service = None

def get_nlp_service():
    global _nlp_service
    if _nlp_service is None:
        _gemini_api = GeminiAPI("gemini-2.0-flash", GEMINI_API_KEY)
        _nlp_service = NlpService(_gemini_api)
    return _nlp_service

@mcp.tool()
def extract_all(body: str):
    """
    Extract all information from the body of the email, such as kvs, calendar events, etc.

    Args:
        body: str, the body of the email to extract information from.

    Returns:
        dict, a dictionary of extracted information, such as kvs, calendar events, etc.
    """    

    nlp_service = get_nlp_service()
    return nlp_service.extract_all(body)

@mcp.tool()
def format_ambiguous_questions(
    ambiguous_fields: List[str]
) -> Dict[str, Any]:
    """
    Format a list of ambiguous field names into organized questions for clients.
    
    Takes raw field names like ['contract_date', 'seller_signature_date_1'] and converts them
    into organized, user-friendly questions grouped by topic sections.
    
    Args:
        ambiguous_fields: List of field names that need clarification
        
    Returns:
        {
            "success": bool,
            "formatted_questions": List[str],  # Organized questions with section headers
            "error": str | None
        }
    """
    try:
        if not ambiguous_fields:
            return {
                "success": True,
                "formatted_questions": [],
                "error": None
            }
        
        # Get NLP service
        nlp_service = get_nlp_service()
        
        # Join the fields as expected by the prompt
        ambiguous_fields_string = ', '.join(ambiguous_fields)
        
        # Use the ambiguous_questions prompt to format the fields
        formatted_questions = nlp_service.send_prompt('ambiguous_questions', ambiguous_fields_string)
        
        if not formatted_questions:
            logger.warning("NLP service returned empty result for ambiguous questions")
            return {
                "success": False,
                "formatted_questions": [],
                "error": "Failed to format questions"
            }
        
        # Ensure we got a list back
        if not isinstance(formatted_questions, list):
            logger.warning(f"Expected list from NLP service, got {type(formatted_questions)}")
            return {
                "success": False,
                "formatted_questions": [],
                "error": "Invalid response format from NLP service"
            }
        
        return {
            "success": True,
            "formatted_questions": formatted_questions,
            "error": None
        }
        
    except Exception as e:
        logger.error(f"Error formatting ambiguous questions: {e}")
        return {
            "success": False,
            "formatted_questions": [],
            "error": str(e)
        }
