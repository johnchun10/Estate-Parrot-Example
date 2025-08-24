import os
import tempfile
import zipfile
from typing import Dict

from dropbox import Dropbox, files
from dropbox.exceptions import ApiError


def copy_shared_folder(shared_link: str, folder_name: str) -> Dict[str, str]:
    """Copy a shared folder into our Dropbox and return share links.

    Args:
        shared_link: Public Dropbox folder link.
        folder_name: Name for the new folder in our Dropbox account.

    Returns:
        Mapping of item paths to share URLs. The key ``"folder"`` contains the
        shared link for the newly created folder.
    """

    app_key = os.getenv("DROPBOX_APP_KEY")
    app_secret = os.getenv("DROPBOX_APP_SECRET")
    refresh_token = os.getenv("DROPBOX_REFRESH_TOKEN")
    if not all([app_key, app_secret, refresh_token]):
        raise ValueError("Missing Dropbox OAuth credentials")

    dbx = Dropbox(app_key=app_key, app_secret=app_secret, oauth2_refresh_token=refresh_token)

    folder_path = f"/{folder_name}"
    try:
        dbx.files_create_folder_v2(folder_path)
    except ApiError as e:  # folder may already exist
        if not (e.error.is_path() and e.error.get_path().reason.is_conflict()):
            raise

    result_links: Dict[str, str] = {}

    with tempfile.TemporaryDirectory() as tmpdir:
        # Force download as zip by using raw=1
        from urllib import request, parse

        parsed = parse.urlparse(shared_link)
        q = parse.parse_qs(parsed.query)
        if 'dl' in q:
            del q['dl']
        q["raw"] = ["1"]
        download_url = parse.urlunparse(parsed._replace(query=parse.urlencode(q, doseq=True)))

        zip_path = os.path.join(tmpdir, "dl.zip")
        request.urlretrieve(download_url, zip_path)

        with zipfile.ZipFile(zip_path, "r") as zip_ref:
            zip_ref.extractall(tmpdir)

        for root_dir, _, files_list in os.walk(tmpdir):
            for filename in files_list:
                if filename == "dl.zip":
                    continue
                local_path = os.path.join(root_dir, filename)
                rel_path = os.path.relpath(local_path, tmpdir)
                dropbox_path = f"{folder_path}/{rel_path}".replace("\\", "/")
                with open(local_path, "rb") as fh:
                    dbx.files_upload(fh.read(), dropbox_path, mode=files.WriteMode.overwrite)
                try:
                    link = dbx.sharing_create_shared_link_with_settings(dropbox_path).url
                except ApiError:
                    link = dbx.sharing_list_shared_links(path=dropbox_path, direct_only=True).links[0].url
                result_links[rel_path] = link

    try:
        folder_link = dbx.sharing_create_shared_link_with_settings(folder_path).url
    except ApiError:
        folder_link = dbx.sharing_list_shared_links(path=folder_path, direct_only=True).links[0].url

    result_links = {"folder": folder_link, **result_links}
    return result_links
