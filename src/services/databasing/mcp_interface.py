from fastmcp import FastMCP
from typing import Any

from database.database import SQLDB
from database.database_helpers import set_client_defaults, get_property_data, set_property_data

mcp: FastMCP = FastMCP("Databasing Service")
_db = None

def get_db():
    global _db
    if _db is None:
        _db = SQLDB()
    return _db

@mcp.tool()
def update_client_defaults(client_email: str, client_defaults: dict[str, Any]) -> dict[str, bool]:
    """
    Update the client defaults for a client.
    If the client provides defaults, this function should be called before any other function that may use the defaults.
    CRITICAL: The client defaults should be obtained from extract_all() before calling this function.

    Args:
        client_email: The ID of the client to update
        client_defaults: The new client defaults, obtained from extract_all()

    Returns:
        {
            "success": bool,
        }
    """
    db = get_db()
    success = set_client_defaults(db, client_email, client_defaults)
    return {
        "success": success,
    }

# @mcp.tool()
def get_property_data(address: str) -> dict[str, Any] | None:
    '''
    Get the property data for a given address, and whether it has been scraped.
    If the property has not been scraped, the data will be an empty dictionary.
    CRITICAL: The address should be standardized by the standardize_address() function.


    Args:
        address: The address of the property to get data for
    Returns:
        {
            "success": bool,
            "data": dict[str, Any] | None,
            "been_scraped": bool | None
        }
    '''
    db = get_db()
    return get_property_data(db, address)

# @mcp.tool()
def set_property_data(address: str, data: dict[str, Any], scraped_now: bool) -> bool:
    '''
    Set the property data for a given address in the database.
    CRITICAL: The address should be standardized by the standardize_address() function.
    
    Args:
        address: The address of the property to set data for
        data: The data to set for the property
        scraped_now: Whether the input data comes from scraping the property
    Returns:
        success: bool
    '''

    db = get_db()
    return set_property_data(db, address, data, scraped_now)
    