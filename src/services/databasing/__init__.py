"""
Databasing Service
Provides database operations for the email automation system.
If an email provides information that can be updated by a functions in this service, that function should be called here.
"""

from .mcp_interface import mcp
__all__ = ['mcp'] 
