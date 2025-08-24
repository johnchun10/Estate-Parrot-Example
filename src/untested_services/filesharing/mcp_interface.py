"""Filesharing Service MCP Interface

Exposes utilities for copying public Dropbox or Google Drive folders into
our own accounts as MCP tools.
"""

from typing import Dict

from fastmcp import FastMCP

from .dropbox import copy_shared_folder as _copy_dropbox_folder
from .google_drive import copy_shared_folder as _copy_drive_folder

mcp = FastMCP("Filesharing Service")


@mcp.tool()
def copy_dropbox_folder(shared_link: str, folder_name: str) -> Dict[str, str]:
    """Copy a shared Dropbox folder into our Dropbox account.

    Args:
        shared_link: Public Dropbox link to the source folder.
        folder_name: Name for the new folder in our Dropbox. Folder name should be in format of "[thread_id]_[use_case]"

    Returns:
        Mapping of relative item paths to shareable URLs. The key ``"folder"``
        contains the share link for the copied folder itself.
    """
    return _copy_dropbox_folder(shared_link, folder_name)


@mcp.tool()
def copy_drive_folder(shared_link: str, folder_name: str) -> Dict[str, str]:
    """Copy a shared Google Drive folder into our Drive account.

    Args:
        shared_link: Public Google Drive folder link.
        folder_name: Name for the new folder in our Drive. Folder name should be in format of "[thread_id]_[use_case]"

    Returns:
        Mapping of relative item paths to shareable URLs. The key ``"folder"``
        contains the share link for the copied folder itself.
    """
    return _copy_drive_folder(shared_link, folder_name)


__all__ = ["mcp", "copy_dropbox_folder", "copy_drive_folder"]
