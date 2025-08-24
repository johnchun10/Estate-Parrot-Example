"""
Image Ordering Service Package

This service is responsible for analyzing and ordering property images
in the optimal sequence for a real estate listing.
"""
# Import the MCP instance
from .mcp_interface import mcp

__all__ = [
    "mcp"  # Add mcp instance to __all__
] 