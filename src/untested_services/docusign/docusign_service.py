"""
DocuSign API Service

Provides core DocuSign API integration for sending PDFs for electronic signature.
Handles JWT authentication and envelope creation only.
"""

import base64
import logging
import sys
from datetime import datetime, timedelta, timezone
from enum import Enum, auto
from pathlib import Path
from typing import Optional, List, Dict, Any

import requests
import docusign_esign
from docusign_esign.client.api_exception import ApiException

# Add the src directory to the path to import from root config
current_dir = Path(__file__).parent
src_dir = current_dir.parent.parent
sys.path.insert(0, str(src_dir))

from config import (
    DOCUSIGN_INTEGRATION_KEY,
    DOCUSIGN_USER_ID,
    DOCUSIGN_API_ACCOUNT_BASE_URI,
    DOCUSIGN_API_ACCOUNT_ID,
    DOCUSIGN_AUTH_HOSTNAME,
    DOCUSIGN_PRIVATE_KEY,
)
from .jwt_auth import (
    construct_jwt_payload,
    sign_jwt_payload,
    request_docusign_access_token
)

# Import the get_field_position function
from .get_field_position import get_field_position

# Configure logger
logger = logging.getLogger(__name__)

# Token expiration buffer (5 minutes)
TOKEN_EXPIRATION_BUFFER_SECONDS = 300

class EnvelopeStatus(Enum):
    """Status enum for DocuSign envelope operations"""
    SUCCESS = auto()
    ERROR = auto()
    NEED_PDF = auto()
    NEED_SIGNERS = auto()
    NEED_TAG_ASSIGNMENTS = auto()  # New status for prompting tag ↔ signer mapping
    FREE_FORM = auto()             # New status when falling back to free-form signing


class DocuSignService:
    """
    Core DocuSign service for sending PDFs for electronic signature.
    
    This service handles only the essential DocuSign API operations:
    - JWT authentication and token management
    - PDF envelope creation and sending
    
    All workflow logic, email generation, and PDF analysis should be
    handled by external orchestration systems.
    """
    
    def __init__(self):
        """Initialize the DocuSign service with configuration validation."""
        self.access_token: Optional[str] = None
        self.token_expiration_time: Optional[datetime] = None
        self.api_client = docusign_esign.ApiClient()
        
        # Store configuration values
        self.integration_key = DOCUSIGN_INTEGRATION_KEY
        self.user_id = DOCUSIGN_USER_ID
        self.api_account_base_uri = DOCUSIGN_API_ACCOUNT_BASE_URI
        self.account_id = DOCUSIGN_API_ACCOUNT_ID
        self.auth_hostname = DOCUSIGN_AUTH_HOSTNAME
        self.private_key_content = DOCUSIGN_PRIVATE_KEY
        
        # Validate configuration
        self._validate_configuration()
    
    def _validate_configuration(self) -> None:
        """Validate that all required configuration is present."""
        missing_configs = []
        
        if not self.integration_key:
            missing_configs.append("Integration Key")
        if not self.user_id:
            missing_configs.append("User ID")
        if not self.api_account_base_uri:
            missing_configs.append("API Account Base URI")
        if not self.account_id:
            missing_configs.append("API Account ID")
        if not self.auth_hostname:
            missing_configs.append("Auth Hostname")
        if not self.private_key_content:
            missing_configs.append("Private Key")
        
        if missing_configs:
            error_msg = f"DocuSign service is not fully configured. Missing: {', '.join(missing_configs)}"
            logger.error(error_msg)
            raise ValueError(error_msg)
    
    def _authenticate(self) -> bool:
        """
        Authenticate with DocuSign using JWT Grant flow.
        
        Returns:
            True if authentication successful, False otherwise
        """
        logger.debug("Attempting DocuSign authentication")
        current_time_utc = datetime.now(timezone.utc)
        
        # Check if we have a valid cached token
        if self.access_token and self.token_expiration_time:
            if current_time_utc < (self.token_expiration_time - timedelta(seconds=TOKEN_EXPIRATION_BUFFER_SECONDS)):
                logger.info("Using cached DocuSign access token")
                self._configure_api_client()
                return True
            else:
                logger.info("Cached DocuSign access token has expired")
                self.access_token = None
                self.token_expiration_time = None
        
        logger.info("Obtaining new DocuSign access token")
        
        try:
            # Validate required values before JWT construction
            if not self.integration_key or not self.user_id or not self.auth_hostname:
                logger.error("Missing required configuration for JWT payload")
                return False
            
            # Construct JWT payload with auth_hostname (not api_account_base_uri)
            payload = construct_jwt_payload(
                integration_key=self.integration_key,
                user_id=self.user_id,
                api_account_base_uri=self.auth_hostname
            )
            
            logger.debug(f"🔍 DocuSign Service: About to sign JWT with private key length: {len(self.private_key_content)}")
            logger.debug(f"🔍 DocuSign Service: Private key first 100 chars: {repr(self.private_key_content[:100])}")
            logger.debug(f"🔍 DocuSign Service: Private key last 100 chars: {repr(self.private_key_content[-100:])}")
            
            signed_assertion = sign_jwt_payload(payload)
            if not signed_assertion:
                logger.error("Failed to sign JWT payload")
                return False
            
            # Exchange JWT for access token using auth_hostname
            token_response = request_docusign_access_token(signed_assertion, self.auth_hostname)
            if not token_response or "access_token" not in token_response:
                logger.error("Failed to obtain access token")
                return False
            
            # Store token and expiration
            self.access_token = token_response["access_token"]
            expires_in = token_response.get("expires_in", 3600)
            self.token_expiration_time = current_time_utc + timedelta(seconds=int(expires_in))
            
            logger.info(f"New access token obtained, expires in {expires_in} seconds")
            
            # Discover correct API endpoint
            self._discover_api_endpoint()
            
            # Configure API client
            self._configure_api_client()
            
            return True
            
        except Exception as e:
            logger.error(f"Authentication failed: {e}")
            return False
    
    def _discover_api_endpoint(self) -> None:
        """Discover the correct API endpoint using /oauth/userinfo."""
        try:
            userinfo_url = f"https://{self.auth_hostname}/oauth/userinfo"
            headers = {"Authorization": f"Bearer {self.access_token}"}
            
            response = requests.get(userinfo_url, headers=headers)
            response.raise_for_status()
            userinfo = response.json()
            
            if userinfo and userinfo.get("accounts"):
                # Find matching account
                target_account = None
                for acc in userinfo["accounts"]:
                    if acc.get("account_id") == self.account_id:
                        if acc.get("is_default") in ["true", True]:
                            target_account = acc
                            break
                        elif not target_account:
                            target_account = acc
                
                if target_account and target_account.get("base_uri"):
                    correct_base_uri = target_account["base_uri"].rstrip("/") + "/restapi"
                    self.api_account_base_uri = correct_base_uri
                    logger.info(f"Discovered API endpoint: {self.api_account_base_uri}")
                else:
                    logger.warning(f"Could not find account {self.account_id} in userinfo")
            
        except Exception as e:
            logger.warning(f"Failed to discover API endpoint: {e}")
    
    def _configure_api_client(self) -> None:
        """Configure the DocuSign API client with authentication."""
        self.api_client.host = self.api_account_base_uri
        self.api_client.set_default_header("Authorization", f"Bearer {self.access_token}")
        logger.debug(f"API client configured with host: {self.api_client.host}")
    
    def send_envelope(
        self,
        all_filled_pdfs: List[Dict[str, Any]],
        signer_mapping: Dict[str, Dict[str, str]]
    ) -> Optional[str]:
        """
        Sends a DocuSign envelope with a single PDF document for signing.
        Fixed-position tabs are added based on field names in the PDF and their coordinates.

        Args:
            all_filled_pdfs (List[Dict[str, Any]]): A list of dictionaries, each containing
                                                     'filename' and 'file' (binary PDF data).
            signer_mapping (Dict[str, Dict[str, str]]): A dictionary mapping DocuSign tag names
                                                         (from PDF fields) to signer details
                                                         ({'name': str, 'email': str}).

        Returns:
            Optional[str]: The envelope ID if successful, None otherwise.
        """
        if not self._authenticate():
            logger.error("Authentication failed, cannot send envelope.")
            return None

        if not all_filled_pdfs:
            logger.error("No PDF data provided for sending envelope.")
            return None

        try:
            # --- Envelope Definition ---
            envelope_definition = docusign_esign.EnvelopeDefinition(
                email_subject=f"Please Sign: {', '.join([p['filename'] for p in all_filled_pdfs])}",
                status="sent"  # requests that the envelope be sent immediately
            )

            # --- Document Creation ---
            documents = []
            
            for i, pdf_info in enumerate(all_filled_pdfs):
                pdf_data = pdf_info['file']
                pdf_filename = pdf_info['filename']
                document_id = str(i + 1)

                base64_pdf = base64.b64encode(pdf_data).decode('ascii')
                documents.append(docusign_esign.Document(
                    document_base64=base64_pdf,
                    name=pdf_filename,
                    file_extension="pdf",
                    document_id=document_id
                ))

            envelope_definition.documents = documents

            # --- Signer & Tab Creation ---
            # Create a unique list of signers from the mapping
            unique_signers = {}
            for tag, signer_details in signer_mapping.items():
                signer_key = (signer_details['email'], signer_details['name'])
                if signer_key not in unique_signers:
                    unique_signers[signer_key] = {
                        "name": signer_details['name'],
                        "email": signer_details['email'],
                        "recipient_id": str(len(unique_signers) + 1),
                        "tabs": docusign_esign.Tabs(sign_here_tabs=[], initial_here_tabs=[], date_signed_tabs=[])
                    }

            # Assign tabs to the correct signers for each document
            for i, pdf_info in enumerate(all_filled_pdfs):
                pdf_data = pdf_info['file']
                pdf_filename = pdf_info['filename']
                document_id = str(i + 1)
                
                logger.info(f"Processing document '{pdf_filename}' (ID: {document_id}) for signature fields.")

                for tag, signer_details in signer_mapping.items():
                    signer_key = (signer_details['email'], signer_details['name'])
                    signer_info = unique_signers[signer_key]

                    # Find the position of the signature field in the current PDF
                    position = get_field_position(pdf_data, tag)

                    if position:
                        logger.info(f"Found field '{tag}' in '{pdf_filename}' at (x:{position['x']}, y:{position['y']}) for {signer_info['name']}.")
                        y_offset = -20
                        x = int(round(position['x']))
                        y = int(round(position['y'] + y_offset))
                        width = int(round(position['width']))
                        tag_lc = tag.lower()
                        # If the tag contains both 'signature' or 'sig' and 'date', add both signature and date fields
                        if (('signature' in tag_lc or 'sig' in tag_lc) and 'date' in tag_lc):
                            # Signature field at (x, y)
                            sign_tab = docusign_esign.SignHere(
                                x_position=str(x),
                                y_position=str(y),
                                document_id=document_id,
                                page_number=str(position['page'])
                            )
                            signer_info["tabs"].sign_here_tabs.append(sign_tab)
                            # Date field aligned inside signature box to the right (approx 60px wide)
                            date_tab_width = 60  # approximate width of DocuSign date field
                            date_tab = docusign_esign.DateSigned(
                                x_position=str(max(x, x + width - date_tab_width)),
                                y_position=str(y),
                                document_id=document_id,
                                page_number=str(position['page'])
                            )
                            signer_info["tabs"].date_signed_tabs.append(date_tab)
                        # If the tag contains 'signature' or 'sig' (but not 'date'), add only a signature field
                        elif ('signature' in tag_lc or 'sig' in tag_lc):
                            tab = docusign_esign.SignHere(
                                x_position=str(x),
                                y_position=str(y),
                                document_id=document_id,
                                page_number=str(position['page'])
                            )
                            signer_info["tabs"].sign_here_tabs.append(tab)
                        # If the tag contains 'initial' or 'init', add only an initial field
                        elif ('initial' in tag_lc or 'init' in tag_lc):
                            tab = docusign_esign.InitialHere(
                                x_position=str(x),
                                y_position=str(y),
                                document_id=document_id,
                                page_number=str(position['page'])
                            )
                            signer_info["tabs"].initial_here_tabs.append(tab)
                        # If the tag contains 'date' (but not 'signature' or 'sig'), add only a date field
                        elif 'date' in tag_lc:
                            tab = docusign_esign.DateSigned(
                                x_position=str(x),
                                y_position=str(y),
                                document_id=document_id,
                                page_number=str(position['page'])
                            )
                            signer_info["tabs"].date_signed_tabs.append(tab)
                        else: # Default to SignHere
                            tab = docusign_esign.SignHere(
                                x_position=str(x),
                                y_position=str(y),
                                document_id=document_id,
                                page_number=str(position['page'])
                            )
                            signer_info["tabs"].sign_here_tabs.append(tab)
                    else:
                        logger.warning(f"Could not find position for field '{tag}' in '{pdf_filename}' - it will be skipped for this document.")

            # --- Recipient Creation ---
            recipients_list = []
            for signer_key, signer_info in unique_signers.items():
                signer = docusign_esign.Signer(
                    email=signer_info['email'],
                    name=signer_info['name'],
                    recipient_id=signer_info['recipient_id'],
                    routing_order="1",
                    tabs=signer_info['tabs']
                )
                recipients_list.append(signer)

            envelope_definition.recipients = docusign_esign.Recipients(signers=recipients_list)

            # --- API Call ---
            envelopes_api = docusign_esign.EnvelopesApi(self.api_client)
            results = envelopes_api.create_envelope(account_id=self.account_id, envelope_definition=envelope_definition)
            
            logger.info(f"Successfully sent envelope with ID: {results.envelope_id}")
            return results.envelope_id

        except ApiException as ex:
            logger.error(f"DocuSign API Exception: {ex.reason} (Status: {ex.status})")
            logger.error(f"Response Body: {ex.body}")
            return None
        except Exception as e:
            logger.error(f"An unexpected error occurred during envelope sending: {e}", exc_info=True)
            return None
