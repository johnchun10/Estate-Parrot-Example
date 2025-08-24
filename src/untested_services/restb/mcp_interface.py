"""
Restb.ai MCP Service Interface

Exposes Restb.ai functionalities as MCP tools, including property description
generation and room feature analysis.
"""

import logging
from typing import Dict, Any, List, Optional

from fastmcp import FastMCP

# Import service functions and enums from the restb service modules
from .propdesc import (
    generate_property_description as propdesc_generate_property_description, # aliased to avoid conflict
    PropertyType as DescPropertyType
)
from .roomfeatures import (
    analyze_room_features,
)

logger = logging.getLogger(__name__)

# Create FastMCP instance for the Restb service
mcp = FastMCP(
    "RestbAIService", 
    description="Provides access to Restb.ai computer vision APIs for property image analysis, including property description generation and room feature analysis."
)

# @mcp.tool()
def generate_property_description(
    property_type: DescPropertyType = DescPropertyType.RESIDENTIAL,
    location_data: Dict[str, Any] = {},
    image_urls: Optional[List[str]] = None,
    property_details: Optional[Dict[str, Any]] = None
) -> Dict[str, Any]:
    """
    Generates a property description similar to one that would be used on a real estate website.
    There are optional fields that can be provided which can be used to improve the description. If possible, use other tools like internet scraper to possibly get optional data about the property before calling this tool.

    Args:
        property_type: The type of the property. (Required)
        location_data: A dictionary for the 'location' object. (Required)
                       Must contain "address", "city", "state", and "country".
        image_urls: An optional list of URLs for images. This forms the 'image' array for the API. If the user provided a dropbox or google drive link, this could be a link to a folder of images in which you can use the filesharing tools to get the image urls.
        property_details: An optional dictionary for other attributes of the 'property' object. Note, if you can only fill out some of the keys, leave the rest as null. Double check the types of the keys and what you are putting in.
            Keys:
                "sale_type": Choose from: "residential", "residential_income", "residential_lease" (if you can't find this, leave it as null)
                "square_meters": int
                "square_feet": int
                "lot_square_meters": int
                "lot_square_feet": int
                "new_construction": bool (built within the last 5-10 years)
                "year_built": int
                "bedroom_amount": int
                "bathroom_amount": float
                "bathroom_full_amount": int
                "bathroom_half_amount": int
                "elevator": bool
                "floor": int
                "stories": float
                "garage_spaces": int

    Returns:
        A dictionary containing the API response, or an error dictionary if failed.
    """
    try:
        # Prepare the property_data dictionary for the underlying service
        property_data_for_service = property_details.copy() if property_details else {}
        property_data_for_service['property_type'] = property_type

        # Call the underlying service function from propdesc module
        response = propdesc_generate_property_description(
            property_data=property_data_for_service,
            location_data=location_data,
            image_urls=image_urls
        )
        return response
    except Exception as e:
        logger.error(f"Exception in generate_property_description tool: {e}", exc_info=True)
        return {
            "success": False, 
            "error": f"Error generating property description: {str(e)}",
            "details": "An exception occurred while calling the generate_property_description service."
        }

# @mcp.tool()
def analyze_room_features(
    image_urls: List[str],
    property_details: Optional[Dict[str, Any]] = None,
    location_details: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Analyzes room features from a list of image URLs using the Restb.ai multianalyze API.
    Provide property and location details to improve the accuracy of the analysis.

    Args:
        image_urls: A list of internet-accessible image URLs (required).
        property_details: An optional dictionary containing property information.
            Keys:
                "property_type": str, Enum: "single_family", "condo_apartment", "townhome", "multi_family".
                "bedroom_count": int (>= 0)
                "bathroom_count": float (>= 0)
                "square_feet": int (>= 0)
                "square_meters": int (>= 0) - Note: if both specified, square_feet is ignored.
                "year_built": int
                "age": int (>= 0) - Age of property in years at the time the photos were taken.
                "new_construction": bool (Default: false)
        location_details: An optional dictionary containing location information for the property.
            Keys (example):
                "street_address": "123 Main St"
                "city": "Springfield"
                "postal_code": "12345"
                "state": "IL"
                "country": "USA"
    
    Returns:
        A dictionary containing the API response, or an error dictionary if failed.
    """
    try:
        # Call the underlying service function from roomfeatures module
        response = analyze_room_features(
            image_urls=image_urls,
            property=property_details,
            location=location_details,
        )
        return response
    except Exception as e:
        logger.error(f"Exception in analyze_room_features tool: {e}", exc_info=True)
        return {
            "success": False, 
            "error": f"Error analyzing room features: {str(e)}",
            "details": "An exception occurred while calling the analyze_room_features service."
        }

# To make the mcp instance easily importable for potential server setup or direct use:
# (though typically, the __init__.py in the parent service package would expose this)
# For example, in src/services/restb/__init__.py:
# from .mcp_interface import mcp
# __all__ = ['mcp', 'generate_property_description', ...] 
