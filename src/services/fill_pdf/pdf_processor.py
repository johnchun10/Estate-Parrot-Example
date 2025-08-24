#!/usr/bin/env python3
"""
Andean API Module

Simple module for handling PDF processing via the Andean API.
"""

import requests
import base64
import json
import logging
import sys
import io
import traceback
import concurrent.futures
from datetime import datetime
from pathlib import Path
from typing import Any
from base64 import b64encode

from email_parser import Attachment
from database.database import SQLDB
from database.database_helpers import save_filled_pdf, get_current_pdfs, get_unfilled_pdf_by_filename, update_current_pdfs, get_thread_kvs, set_all_thread_kvs, get_client_defaults
from services.nlp.nlp_service import NlpService

current_dir = Path(__file__).parent
src_dir = current_dir.parent.parent
base_dir = src_dir.parent  # This is the V2/ directory
sys.path.insert(0, str(base_dir))

# Add _CODEBASE directory to path for imports
current_dir = Path(__file__).parent
src_dir = current_dir.parent.parent
sys.path.insert(0, str(src_dir))

logger = logging.getLogger(__name__)

def _looks_like_pdf_base64(s: str) -> bool:
    """
    Returns True if `s` is a Base64 string that decodes into a PDF header.
    """
    try:
        raw = base64.b64decode(s, validate=True)
        return raw.startswith(b"%PDF-")
    except Exception:
        return False

def strip_pdf_blobs(obj: dict) -> dict:
    """
    Returns a copy of `obj` with:
      • Any "pdf_data" key removed
      • Any string value that decodes to a PDF (via Base64) removed as well
    Works recursively on nested dicts/lists.
    """
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            # 1) if key is exactly "pdf_data", skip:
            if k == "pdf_data":
                continue

            # 2) if v is a Base64 PDF, skip:
            if isinstance(v, str) and _looks_like_pdf_base64(v):
                continue

            # 3) otherwise, recurse into dicts/lists
            if isinstance(v, dict):
                out[k] = strip_pdf_blobs(v)
            elif isinstance(v, list):
                out[k] = [strip_pdf_blobs(item) if isinstance(item, dict) else item
                          for item in v]
            else:
                out[k] = v
        return out

    # If somehow a list is passed at top level:
    elif isinstance(obj, list):
        return [strip_pdf_blobs(item) if isinstance(item, dict) else item for item in obj]

    else:
        return obj

class AndeanAPI():
    """Simple class for interacting with the Andean API"""
    
    def __init__(self, db: SQLDB, nlp_service: NlpService, api_url: str, api_key: str):
        self.db = db
        self.nlp_service = nlp_service
        self.api_url = api_url 
        self.api_key = api_key
        
    # TODO: ensure that it only takes in KV pairs
    # TODO: format output
    def fill_pdf(self, attachment: Attachment, json_data: dict[str, Any]) -> dict[str, Any] | None:
        """
        Process a PDF with the Andean API
        
        Returns:
            dict: Result with success status, PDF data, and tags/questions
        """
        operation_id = f"andean_{datetime.now().strftime('%H%M%S')}"
        logger.info(f"[{operation_id}] Filling PDF: {attachment.filename}")
        logger.info(f"[{operation_id}] JSON data: {json_data}")
         
        # Prepare files for the request
        files = {}
        
        try:
            
            # Strip out any PDF blobs from the JSON data before processing
            cleaned_json_data = strip_pdf_blobs(json_data)
            
            # Convert data types to strings as expected by the API
            formatted_json = {}
            for key, value in cleaned_json_data.items():
                if key != "metadata":  # Skip metadata
                    if value is None:
                        formatted_json[key] = ""
                    elif isinstance(value, bool):
                        formatted_json[key] = 'true' if value else 'false'
                    else:
                        formatted_json[key] = str(value)
            
                
            # Create in-memory JSON file using BytesIO
            json_bytes = json.dumps(formatted_json, indent=2).encode('utf-8')
            json_file = io.BytesIO(json_bytes)
            files['json_file'] = json_file
            files['pdf_file'] = io.BytesIO(attachment.decoded_data)
            
            # Prepare request data
            data = {
                'fill_pdf': 'true'
            }
            
            response = requests.post(
                self.api_url,
                files=files,
                data=data,
                headers={'ANDEAN_API_KEY': self.api_key}
            )
            
            
            if response.status_code != 200:
                error = f"API Error ({response.status_code}): {response.text[:500]}"
                logger.error(f"[{operation_id}] {error} {response.text}")
                return None
            
            response_data = response.json()
            if not response_data:
                logger.error(f"[{operation_id}] Response data is empty")
                return None

            filled_pdf_base64: str = response_data.get('pdf_data')
            summary: str = response_data.get('summary')
            ambiguous_fields: list[str] = response_data.get('tags')
            needed_signature_tags: list[str] = response_data.get('needed_signature_tags')

            if filled_pdf_base64 is None or summary is None or ambiguous_fields is None or needed_signature_tags is None:
                logger.error(f"[{operation_id}] Missing data in response. pdf_data: {filled_pdf_base64 is not None}, summary: {summary is not None}, tags: {ambiguous_fields is not None}, needed_signature_tags: {needed_signature_tags is not None}")
                logger.error(f"[{operation_id}] Full response keys: {list(response_data.keys())}")
                return None
            
            # Decode PDF data after validation
            try:
                filled_pdf_bytes = base64.b64decode(filled_pdf_base64)
            except Exception as e:
                logger.error(f"[{operation_id}] Failed to decode PDF base64 data: {e}")
                return None
            
            logger.info(f"[{operation_id}] Successfully filled PDF: {attachment.filename}")
            return {
                'filled_pdf_base64_str': filled_pdf_base64,
                'filled_pdf_bytes': filled_pdf_bytes,
                'summary': summary,
                'ambiguous_fields': ambiguous_fields,
                'needed_signature_tags': needed_signature_tags
            }
                
        except Exception as e:
            logger.error(f"[{operation_id}] Exception during PDF processing: {str(e)}")
            logger.error(traceback.format_exc())
            return None
        finally:
            # Close any file-like objects that need closing
            for file_handle in files.values():
                if hasattr(file_handle, 'close'):
                    file_handle.close()
            logger.info(f"🧹 [{operation_id}] Cleanup completed")

    def extract_pdf_info(self, attachment: Attachment):
        """
        Extract information from a PDF without filling it (for template operations)
        
        Args:
            pdf_path (str): Path to the PDF file
            
        Returns:
            dict: Result with success status, extracted fields, and summary
        """
        operation_id = f"extract_{datetime.now().strftime('%H%M%S')}"
        logger.info(f"[{operation_id}] Extracting info from PDF: {attachment.filename}")
        
        try:
            files = {}
            files['pdf_file'] = io.BytesIO(attachment.decoded_data)
            
            data = {
                'fill_pdf': 'false'  # This tells the API to extract, not fill
            }
            
            # Make the API request
            response = requests.post(
                self.api_url,
                files=files,
                data=data,
                headers={'ANDEAN_API_KEY': self.api_key}
            )
            
            if response.status_code != 200:
                error_msg = f"API Error ({response.status_code}): {response.text}"
                logger.error(f"[{operation_id}] {error_msg}")
                return None

            result = response.json()
            tags = result.get('tags')
            summary = result.get('summary')
            fields = result.get('fields')

            # Handle missing data
            if tags is None or summary is None or fields is None:
                logger.error(f"[{operation_id}] Missing data in response: {result}")
                return None

            logger.info(f"[{operation_id}] Successfully extracted PDF info")
            return {
                "summary": summary,
                "fields": fields,
                "tags": tags
            }
                
        except Exception as e:
            logger.error(f"[{operation_id}] Exception during PDF extraction: {e}")
            return None
        finally:
            # Clean up files
            for file_obj in files.values():
                if hasattr(file_obj, 'close'):
                    file_obj.close()

    def fill_pdfs_concurrently(self, pdfs: list[Attachment], json_data: dict[str, Any], failed_fills):
        """
        Fill multiple PDFs concurrently using the Andean API
        
        Args:
            pdfs (list[Attachment]): List of PDF attachments
            json_data (dict[str, Any]): Data to fill the PDFs with
        
        Returns:
            List of filled PDF results (in no particular order):
                list[
                    {
                        'filename': str,
                        'filled_pdf_base64_str': str,
                        'filled_pdf_bytes': bytes,
                        'summary': str,
                        'ambiguous_fields': list[str]
                    }
                ]
        """

        operation_id = f"fill_pdfs_concurrently_{datetime.now().strftime('%H%M%S')}"
        logger.info(f"[{operation_id}] Filling PDFs: {[pdf.filename for pdf in pdfs]}")
        filled_pdfs = []

        with concurrent.futures.ThreadPoolExecutor() as executor:
            future_to_pdf = {
                executor.submit(self.fill_pdf, pdf, json_data): pdf
                for pdf in pdfs
            }

            for future in concurrent.futures.as_completed(future_to_pdf):
                pdf = future_to_pdf[future]
                result = future.result()
                if not result:
                    logger.error(f"[{operation_id}] Failed to fill PDF: {pdf.filename}")
                    failed_fills.append(pdf.filename)
                    continue
                result['filename'] = pdf.filename
                filled_pdfs.append(result)

        return filled_pdfs

    def fill_and_persist_pdfs(self, 
                            thread_id: str,
                            client_email: str, 
                            pdfs: list[Attachment], 
                            json_data: dict[str, Any], 
                            failed_fills: list[str]):
        """
        Fill multiple PDFs and persist the results (unfilled and filled) to the database.
        Updates failed_fills accordingly.
        
        Returns:
            List of filled PDF results (in no particular order)
            list[
                {
                    'filename': str,
                    'filled_pdf_base64_str': str,
                    'filled_pdf_bytes': bytes,
                    'summary': str,
                    'ambiguous_fields': list[str]
                }
            ]
        """
        operation_id = f"fill_and_persist_pdfs_{datetime.now().strftime('%H%M%S')}"
        logger.info(f"[{operation_id}] Filling and persisting PDFs: {[pdf.filename for pdf in pdfs]}")

        filled_pdfs = self.fill_pdfs_concurrently(pdfs, json_data, failed_fills)

        # Update database with unfilled and filled pdfs
        for pdf in filled_pdfs:
            if pdf['filename'] in failed_fills:
                continue
            save_filled_pdf(self.db, client_email, thread_id, pdf['filename'], pdf['filled_pdf_bytes'], pdf['summary'], pdf['ambiguous_fields'])
            # unfilled_pdf = next((p for p in pdfs if p.filename == pdf['filename']), None)
            # if unfilled_pdf is None:
            #     logger.error(f"No unfilled pdf found for {pdf['filename']}")
            #     return None
            # save_unfilled_pdf(self.db, client_email, thread_id, unfilled_pdf.filename, unfilled_pdf.decoded_data, pdf['summary'])

        return filled_pdfs

    def merge_kvs_nlp(self, old_kvs, new_kvs) -> dict[str, Any] | None:
        body = 'old_kvs:' + json.dumps(old_kvs) + 'new_kvs' + json.dumps(new_kvs)
        nlp_service = self.nlp_service
        return nlp_service.send_prompt('merge_kvs', body)

    def rename_pdfs_nlp(self, pdfs: list[dict[str, Any]]):
        summaries = [pdf['summary'] for pdf in pdfs]
        body = 'summaries:' + json.dumps(summaries)
        names: list[str] = self.nlp_service.send_prompt('rename_pdfs', body)
        if not isinstance(names, list):
            return False
        if len(names) != len(summaries):
            return False
        for pdf, name in zip(pdfs, names):
            pdf['filename'] = 'filled_' + name + '_' + datetime.now().strftime("%Y-%m-%d") + '.pdf'
        return True

    def fill_persist_rename_current_pdfs(self, client_email: str, thread_id: str, attached_pdfs: list[Attachment], new_kvs: dict[str, Any]):
        # get client defaults
        client_defaults = get_client_defaults(self.db, client_email)
        if client_defaults is None:
            logger.error("No client defaults found")
            return None
        logger.info(f"using client defaults: {client_defaults}")

        # get and merge kvs
        old_kvs = get_thread_kvs(self.db, thread_id)
        if old_kvs is None:
            logger.error("No old kvs found")
            return None
        logger.info(f"old_kvs: {old_kvs}")
        old_kvs_with_defaults = self.merge_kvs_nlp(client_defaults, old_kvs)
        if old_kvs_with_defaults is None:
            logger.error("No old kvs with defaults found")
            return None
        logger.info(f"old_kvs_with_defaults: {old_kvs_with_defaults}")
        logger.info(f"new_kvs: {new_kvs}")
        
        # update kv dates
        kvs = self.merge_kvs_nlp(old_kvs_with_defaults, new_kvs)
        if kvs is None:
            logger.error("No kvs found")
            return None
        logger.info(f"merged kvs: {kvs}")
        true_date = "true_date:" + datetime.now().strftime("%Y-%m-%d")

        kvs = self.nlp_service.send_prompt('convert_dates', true_date + "\n" + json.dumps(kvs))
        if kvs is None:
            logger.error("No kvs found")
            return None
        logger.info(f"date-converted kvs: {kvs}")


        # add thread to database
        set_all_thread_kvs(self.db, thread_id, kvs)

        # get current pdfs
        failed_fills = []
        current_pdfs = []
        if len(attached_pdfs) > 0:
            logger.info(f"Using attached PDFs: {attached_pdfs}")
            current_pdfs = attached_pdfs
        else:
            current_pdf_names = get_current_pdfs(self.db, thread_id)
            if current_pdf_names is None:
                logger.error("No current pdfs found")
                return None
            logger.info(f"Using current database pdfs: {current_pdf_names}")
            for pdf_name in current_pdf_names:
                decoded_pdf = get_unfilled_pdf_by_filename(self.db, thread_id, pdf_name)
                if decoded_pdf is None:
                    logger.error(f"No pdf found for {pdf_name}")
                    failed_fills.append(pdf_name)
                    continue
                attachment = Attachment(pdf_name, b64encode(decoded_pdf).decode('utf-8'), decoded_pdf)
                current_pdfs.append(attachment)
        
        # fill pdfs
        filled_pdfs = []
        filled_pdf_files = self.fill_and_persist_pdfs(thread_id, client_email, current_pdfs, kvs, failed_fills)
        for pdf in filled_pdf_files:
            filled_pdfs.append(pdf)

        # Must do here because of foreign key constraint on current_pdfs
        if len(attached_pdfs) > 0:
            logger.info(f"Updating current pdfs: {attached_pdfs}")
            update_current_pdfs(self.db, thread_id, [pdf.filename for pdf in attached_pdfs if pdf.filename not in failed_fills])
            logger.info(f"Updated current pdfs: {get_current_pdfs(self.db, thread_id)}")

        if not self.rename_pdfs_nlp(filled_pdfs):
            logger.error("Failed to rename pdfs")
            return None

        return filled_pdfs, failed_fills

    def fill_persist_rename_pdfs(self, client_email: str, thread_id: str, pdfs: list[Attachment], new_kvs: dict[str, Any]):
        # get client defaults
        client_defaults = get_client_defaults(self.db, client_email)
        if client_defaults is None:
            logger.error("No client defaults found")
            return None
        logger.info(f"using client defaults: {client_defaults}")

        # get and merge kvs
        old_kvs = get_thread_kvs(self.db, thread_id)
        if old_kvs is None:
            logger.error("No old kvs found")
            return None
        logger.info(f"old_kvs: {old_kvs}")
        old_kvs_with_defaults = self.merge_kvs_nlp(client_defaults, old_kvs)
        if old_kvs_with_defaults is None:
            logger.error("No old kvs with defaults found")
            return None
        logger.info(f"old_kvs_with_defaults: {old_kvs_with_defaults}")
        logger.info(f"new_kvs: {new_kvs}")
        
        # update kv dates
        kvs = self.merge_kvs_nlp(old_kvs_with_defaults, new_kvs)
        if kvs is None:
            logger.error("No kvs found")
            return None
        logger.info(f"merged kvs: {kvs}")
        true_date = "true_date:" + datetime.now().strftime("%Y-%m-%d")

        kvs : dict[str, Any] = self.nlp_service.send_prompt('convert_dates', true_date + "\n" + json.dumps(kvs))
        if kvs is None:
            logger.error("No kvs found")
            return None
        logger.info(f"date-converted kvs: {kvs}")


        # add thread to database
        set_all_thread_kvs(self.db, thread_id, kvs)

        # get current pdfs
        failed_fills = []
        
        # fill pdfs
        filled_pdfs = []
        filled_pdf_files = self.fill_and_persist_pdfs(thread_id, client_email, pdfs, kvs, failed_fills)
        for pdf in filled_pdf_files:
            filled_pdfs.append(pdf)

        if self.rename_pdfs_nlp(filled_pdfs) is None:
            logger.error("Failed to rename pdfs")
            return None

        return filled_pdfs, failed_fills

    def fill_persist_rename_current_pdfs_with_scraped(self, 
                                                    client_email: str, 
                                                    thread_id: str, 
                                                    attached_pdfs: list[Attachment], 
                                                    new_kvs: dict[str, Any], 
                                                    scraped_data: dict[str, Any]):
        kvs = self.merge_kvs_nlp(scraped_data, new_kvs)
        if kvs is None:
            logger.error("Failed to merge kvs")
            return None
        logger.info(f"merged kvs: {kvs}")
        return self.fill_persist_rename_current_pdfs(client_email, thread_id, attached_pdfs, kvs)