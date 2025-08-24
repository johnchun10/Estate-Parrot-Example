"""
Image Ordering MCP Service Interface

Exposes image ordering functionalities as an MCP tool.
"""

import logging
from typing import List, Dict, Any

from fastmcp import FastMCP

from .ordering import order_images_for_listing

logger = logging.getLogger(__name__)

# Create FastMCP instance for the Image Ordering service
mcp = FastMCP(
    "ImageOrderingService",
    description="Provides access to tools for ordering property images for real estate listings."
)

@mcp.tool()
def order_images(image_urls: List[str]) -> Dict[str, Any]:
    """
    Analyzes and orders a list of property images in the optimal sequence for a real estate listing.

    Args:
        image_urls: A list of internet-accessible image URLs. If the user provided a dropbox or google drive link, this could be a link to a folder of images in which you can use the filesharing tools to get the image urls.

    Returns:
        A dictionary containing the API response, including the ordered URLs,
        or an error dictionary if it failed.
    """
    try:
        # Call the underlying service function
        ordered_indices = order_images_for_listing(image_urls=image_urls)
        
        if not ordered_indices:
            return {
                "success": False,
                "error": "Failed to order images",
                "details": "The image ordering service returned an empty result."
            }
        
        return {
            "success": True,
            "ordered_indices": ordered_indices,
            "message": f"Successfully ordered {len(image_urls)} images"
        }
    except Exception as e:
        logger.error(f"Exception in order_images tool: {e}", exc_info=True)
        return {
            "success": False,
            "error": f"Error ordering images: {str(e)}",
            "details": "An exception occurred while calling the order_images service."
        } 