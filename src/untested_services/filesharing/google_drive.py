import os
import re
from typing import Dict

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

import config

SCOPES = ["https://www.googleapis.com/auth/drive"]


def _extract_folder_id(url: str) -> str:
    patterns = [r"/folders/([a-zA-Z0-9_-]+)", r"id=([a-zA-Z0-9_-]+)"]
    for pattern in patterns:
        match = re.search(pattern, url)
        if match:
            return match.group(1)
    raise ValueError(f"Could not parse folder id from url: {url}")


def copy_shared_folder(shared_link: str, folder_name: str) -> Dict[str, str]:
    """Copy a shared folder into our Drive and return share links."""

    creds = None
    if os.path.exists(config.TOKEN_PATH):
        creds = Credentials.from_authorized_user_file(config.TOKEN_PATH, SCOPES)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file(
                config.CREDENTIALS_PATH, SCOPES
            )
            creds = flow.run_local_server(port=0)
        with open(config.TOKEN_PATH, "w") as token:
            token.write(creds.to_json())

    service = build("drive", "v3", credentials=creds)

    src_folder_id = _extract_folder_id(shared_link)

    new_folder = service.files().create(
        body={"name": folder_name, "mimeType": "application/vnd.google-apps.folder"},
        fields="id",
    ).execute()
    dest_folder_id = new_folder["id"]

    links: Dict[str, str] = {}

    def _copy(src_id: str, dest_id: str, path: str = "") -> None:
        page_token = None
        while True:
            resp = service.files().list(
                q=f"'{src_id}' in parents and trashed=false",
                fields="nextPageToken, files(id,name,mimeType)",
                pageToken=page_token,
            ).execute()
            for itm in resp.get("files", []):
                if itm["mimeType"] == "application/vnd.google-apps.folder":
                    subfolder = service.files().create(
                        body={"name": itm["name"], "mimeType": "application/vnd.google-apps.folder", "parents": [dest_id]},
                        fields="id",
                    ).execute()
                    _copy(itm["id"], subfolder["id"], f"{path}{itm['name']}/")
                else:
                    copied = service.files().copy(
                        fileId=itm["id"], body={"name": itm["name"], "parents": [dest_id]}, fields="id"
                    ).execute()
                    service.permissions().create(
                        fileId=copied["id"], body={"type": "anyone", "role": "reader"}
                    ).execute()
                    links[f"{path}{itm['name']}"] = f"https://drive.usercontent.google.com/download?id={copied['id']}"
            page_token = resp.get("nextPageToken")
            if not page_token:
                break

    _copy(src_folder_id, dest_folder_id)
    service.permissions().create(fileId=dest_folder_id, body={"type": "anyone", "role": "reader"}).execute()
    folder_link = f"https://drive.google.com/drive/folders/{dest_folder_id}"
    return {"folder": folder_link, **links}
