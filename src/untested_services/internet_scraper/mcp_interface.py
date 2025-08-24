"""
Property Scraper MCP Service

Provides property data scraping functionality as MCP tools.
Integrates with PropertyDataOrchestrator for comprehensive multi-source scraping.
"""

from typing import Dict, Any, Optional
from fastmcp import FastMCP
from .property_data_orchestrator import PropertyDataOrchestrator, create_orchestrator
import os
import traceback

# Create FastMCP instance
mcp = FastMCP("Property Scraper Service")

# Initialize orchestrator (lazy loading)
_orchestrator: Optional[PropertyDataOrchestrator] = None

def get_orchestrator() -> Optional[PropertyDataOrchestrator]:
    """Get or create orchestrator instance"""
    global _orchestrator
    if _orchestrator is None:
        perplexity_api_key = os.getenv("PERPLEXITY_API_KEY")
        serpapi_key = os.getenv("SERPAPI_KEY")
        
        if perplexity_api_key:
            _orchestrator = create_orchestrator(perplexity_api_key, serpapi_key)
        else:
            print("❌ PERPLEXITY_API_KEY not found in environment variables")
            print("❌ PERPLEXITY_API_KEY not found in environment variables")
            return None
    return _orchestrator


@mcp.tool()
def scrape_property(property_address: str) -> Dict[str, Any]:
    """
    Scrape comprehensive property data for a given address using multi-source orchestration.
    Uses Zillow-first approach with Perplexity gap filling for maximum data quality.
    
    Args:
        None - This tool takes no parameters
        
    Returns:
        Flattened dict containing comprehensive property data
    """
    orchestrator = get_orchestrator()
    if not orchestrator:
        return {
            "success": False,
            "error": "API keys not configured (need PERPLEXITY_API_KEY)",
            "property_address": property_address
        }
    
    try:
        # Simple synchronous call - no async complexity needed!
        response = orchestrator.scrape_property_complete(property_address)
        
        if not response.get("success"):
            return {
                "success": False,
                "error": response.get("error", "Unknown orchestration error"),
                "property_address": property_address
            }
        
        # Extract the comprehensive data
        complete_data = response["data"]
        final_data = complete_data.get("final_data", {})
        
        # Create simple result with just the essentials
        result = {
            "success": True,
            "property_address": property_address
        }
        
        # Flatten and add the actual property data
        if final_data:
            flattened_property_data = orchestrator._flatten_dict(final_data)
            result.update(flattened_property_data)
        
        return result
        
    except Exception as e:
        error_msg = f"Summary generation error: {str(e)}"
        traceback_str = traceback.format_exc()
        
        print(f"❌ MCP Tool: Summary exception - {error_msg}")
        print(f"🔍 MCP Tool: Full traceback: {traceback_str}")
        
        return {
            "success": False,
            "error": f"Property scraping error: {str(e)}",
            "property_address": property_address
        } 