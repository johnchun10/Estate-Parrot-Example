"""
PDF-DocuSign Pipeline State Machine

Simplified 3-step workflow:
1. Fill PDF (if attachments provided)
2. Send signer mapping email (if filled PDFs exist but no mapping)
3. Send confirmation email (if mapping exists but not confirmed)
4. Send DocuSign envelope (if all conditions met)
"""

import logging
import json
from typing import Dict, Any, List, Optional
from datetime import datetime
from pathlib import Path

from database.database import SQLDB
from services.fill_pdf.pdf_processor import AndeanAPI
from services.docusign.docusign_service import DocuSignService
from gmail_service import GmailService
from services.nlp.llm_client import get_llm_client
from services.docusign.simplified_helpers import (
    get_filled_pdfs, delete_filled_pdfs_for_thread,
    get_signer_mapping, save_signer_mapping, set_confirmation_status,
    get_confirmation_status
)
import config

logger = logging.getLogger(__name__)

class SimpleEmailService:
    """Simple wrapper for email sending"""
    
    def __init__(self):
        try:
            self.gmail_service = GmailService(
                config.CREDENTIALS_PATH, 
                config.TOKEN_PATH, 
                config.GMAIL_SCOPES
            )
        except:
            logger.warning("Gmail service not available - email sending will be disabled")
            self.gmail_service = None
    
    def send_email(self, to_email: str, subject: str, body: str, is_html: bool = False, thread_id: Optional[str] = None):
        """Send email using Gmail service"""
        if not self.gmail_service:
            logger.warning(f"Email sending disabled - would have sent: {subject} to {to_email}")
            return False
            
        # Create a mock parsed email for threading
        mock_parsed_email = {
            'from_addresses': [to_email],
            'cc_addresses': [],
            'subject': subject,
            'message_id': 'mock_message_id_{}'.format(datetime.now().timestamp()), # Unique message ID
            'thread_id': thread_id,  # Use the provided thread_id to keep emails in same thread
            'date': datetime.now().isoformat(),
            'rfc_message_id': 'mock_rfc_message_id',
            'references': ''
        }
        
        try:
            return self.gmail_service.prepare_and_send_response(
                mock_parsed_email,
                body if not is_html else None,
                body if is_html else None
            )
        except Exception as e:
            logger.error(f"Failed to send email: {str(e)}")
            return False

class PDFDocuSignPipeline:
    """
    Core state machine for the PDF-DocuSign workflow.
    
    This class orchestrates a simplified 3-step process to handle PDF filling
    and DocuSign envelope sending based on the current state of a thread
    (as determined by database entries).

    The pipeline dynamically detects the current step required and executes it.
    It relies on database flags (needed_signature_tags, signer_mapping, confirmed)
    to manage the workflow state, ensuring minimal complexity and robust state management.

    Steps:
    1. Fill PDF: If new attachments are provided, clear previous state and fill PDFs.
       The filled PDFs (with extracted signature tags) are saved to the database.
    2. Send Signer Mapping Email: If filled PDFs exist but no signer mapping has
       been saved in the database, an email is sent to the client requesting signer assignments for the detected
       signature tags.
    3. Send Confirmation Email: If a signer mapping has been provided but the client
       has not yet confirmed, a confirmation email is sent summarizing the assignments.
    4. Send DocuSign Envelope: If all conditions met (filled PDFs, signer mappings, and confirmation exist),
       the DocuSign envelope is created and sent. The state is then cleared.
    """
    
    def __init__(self, db: SQLDB, andean_api: AndeanAPI, docusign_service: DocuSignService, 
                 email_service: SimpleEmailService):
        self.db = db
        self.andean_api = andean_api
        self.docusign_service = docusign_service
        self.email_service = email_service
        self.llm_client = get_llm_client()

    def _save_and_get_attachment_paths(self, thread_id: str, filled_pdfs: List[Dict]) -> List[str]:
        """
        Saves PDF bytes to temporary attachment files and returns their absolute paths.
        These files are saved in a thread-specific directory inside 'attachments'.
        """
        attachment_paths = []
        try:
            # V2/attachments/{thread_id}
            attachments_dir = Path("attachments") / thread_id
            attachments_dir.mkdir(parents=True, exist_ok=True)

            for pdf in filled_pdfs:
                filename = pdf.get('filename')
                pdf_bytes = pdf.get('filled_pdf_bytes')

                if not filename or not pdf_bytes:
                    logger.warning(f"Skipping attachment for PDF without filename or bytes in thread {thread_id}")
                    continue

                # Basic sanitization for filename
                safe_filename = "".join(c for c in filename if c.isalnum() or c in ('.', '_', '-')).rstrip()
                if not safe_filename:
                    safe_filename = "attachment.pdf"
                
                file_path = attachments_dir / safe_filename
                
                with open(file_path, 'wb') as f:
                    f.write(pdf_bytes)
                
                # The agent and email processor need an absolute path to find the file
                resolved_path = str(file_path.resolve())
                attachment_paths.append(resolved_path)
                logger.info(f"Saved temporary attachment for confirmation email: {resolved_path}")

        except Exception as e:
            logger.error(f"Failed to save PDF attachments for confirmation: {e}", exc_info=True)

        return attachment_paths

    def run_pipeline(self, thread_id: str, client_email: str, 
                    email_body: Optional[str] = None) -> Dict[str, Any]:
        """
        Main entry point for the PDF-DocuSign pipeline.
        
        This function is designed to be called by the MCP tool `handle_pdf_docusign_workflow`.
        It determines the current state of the workflow for a given email thread
        and executes the appropriate next action.
        
        This pipeline now assumes PDFs are already filled and focuses solely on the DocuSign
        steps (signer mapping, confirmation, envelope sending).

        Args:
            thread_id (str): The ID of the email thread associated with the workflow.
            client_email (str): The email of the client initiating the workflow.
            email_body (Optional[str]): The body of the latest email in the thread.
                                        Used for processing confirmation or signer mapping responses.

        Returns:
            Dict[str, Any]: A dictionary containing the executed step, action, and any
                            relevant details or errors.
        """
        try:
            logger.info(f"Running PDF-DocuSign pipeline for thread {thread_id}")
            
            filled_pdfs = get_filled_pdfs(self.db, thread_id)
            
            if not filled_pdfs:
                # State: No PDFs to process. Waiting for PDFs to be filled by the separate PDF filling tool.
                logger.info("No filled PDFs found for thread - waiting for PDFs to be filled.")
                return {"step": "WAITING_FOR_FILLED_PDFS", "action": "PDFs need to be filled first", "message": "Please use the PDF filling tool to process your documents."}
            
            signer_mapping = get_signer_mapping(self.db, thread_id)
            
            if not signer_mapping:
                logger.info("Filled PDFs exist, but no signer mapping found. Checking for email body.")
                
                if email_body:
                    logger.info("Attempting to process email body for signer mapping.")
                    processing_result = self.process_signer_mapping_response(thread_id, email_body)
                    
                    if not processing_result.get("success"):
                        logger.warning(f"Failed to process signer mapping from email: {processing_result.get('error')}")
                    
                    # Always re-fetch signer mapping after attempting to process email
                    signer_mapping = get_signer_mapping(self.db, thread_id)
                
                # If signer mapping is still not found after potential email processing, send Step 2 email
                if not signer_mapping:
                    logger.info("Signer mapping still not found. Sending Step 2 email to request mapping.")
                    return self._step_2_send_mapping_email(thread_id, client_email, filled_pdfs)
            
            is_confirmed = get_confirmation_status(self.db, thread_id)
            
            if not is_confirmed:
                # State: PDFs filled, signer mapping exists, but not confirmed.
                # FIRST, check for modifications. This is more specific than a general confirmation.
                if email_body and self._has_modification_request(email_body):
                    # If modification request detected, process changes and re-prompt for confirmation
                    logger.info("Modification request detected in email - processing changes")
                    modification_result = self.process_confirmation_modifications(thread_id, email_body)
                    if modification_result.get("success"):
                        # Get updated mapping and re-send confirmation email
                        updated_signer_mapping = get_signer_mapping(self.db, thread_id)
                        logger.info("Modifications applied successfully - re-prompting for confirmation")
                        return self._step_3_send_confirmation_email(thread_id, client_email, filled_pdfs, updated_signer_mapping)
                    else:
                        # If modification failed, send error message
                        logger.warning(f"Failed to process modifications: {modification_result.get('error')}")
                        return {
                            "success": False,
                            "workflow_result": {
                                "step": "MODIFICATION_FAILED",
                                "action": "Failed to process modification request",
                                "message": f"I had trouble processing your modification request: {modification_result.get('error')}. Please try again with clear instructions.",
                                "thread_id": thread_id
                            },
                            "email_content": f"<p>I had trouble processing your modification request: {modification_result.get('error')}. Please try again with clear instructions like 'Change Seller 2 to: John Smith, john@email.com'</p>",
                            "should_send_email": True
                        }
                # THEN, check if the current email body contains a simple confirmation.
                elif email_body and self._is_confirmation_email(email_body):
                    # If confirmed via email, proceed directly to sending envelope.
                    logger.info("Confirmation detected in email - proceeding to Step 4")
                    set_confirmation_status(self.db, thread_id, True)
                    return self._step_4_send_envelope(thread_id, client_email, filled_pdfs, signer_mapping)
                else:
                    # If no confirmation or modification in current email, send confirmation prompt.
                    logger.info("Signer mapping exists, but not confirmed - sending confirmation request")
                    return self._step_3_send_confirmation_email(thread_id, client_email, filled_pdfs, signer_mapping)
            
            # State: All conditions met (PDFs filled, mapping, confirmed).
            # Action: Send DocuSign envelope.
            logger.info("All conditions met (PDFs filled, mapping, confirmed) - proceeding to Step 4")
            return self._step_4_send_envelope(thread_id, client_email, filled_pdfs, signer_mapping)
            
        except Exception as e:
            logger.error(f"Error in PDF-DocuSign pipeline: {str(e)}", exc_info=True)
            return {"step": "ERROR", "action": "Pipeline failed", "error": str(e)}

    def _step_2_send_mapping_email(self, thread_id: str, client_email: str, 
                                  filled_pdfs: List[Dict]) -> Dict[str, Any]:
        """
        Handles Step 2: Preparing signer mapping request.
        
        This is triggered when filled PDFs are present but no signer mapping has
        been saved in the database. Instead of sending an email directly, it returns
        the email content for the agent orchestrator to send.
        
        Args:
            thread_id (str): The ID of the email thread.
            client_email (str): The email of the client.
            filled_pdfs (List[Dict]): A list of dictionaries, each representing a filled PDF
                                       and containing its `needed_signature_tags`.

        Returns:
            Dict[str, Any]: Status and email content for the signer mapping request.
        """
        logger.info("Step 2: Preparing signer mapping request")
        
        try:
            all_tags = []
            pdf_details = []
            
            for pdf in filled_pdfs:
                tags = pdf.get('needed_signature_tags', [])
                if tags:
                    all_tags.extend(tags)
                    pdf_details.append({
                        'filename': pdf['filename'],
                        'tags': tags
                    })
            
            if not all_tags:
                logger.info("No signature tags found across all filled PDFs - skipping signer mapping")
                return {
                    "success": True,
                    "workflow_result": {
                    "step": "STEP_2_SKIPPED",
                    "action": "No signature tags found",
                        "message": "PDFs don't require signatures or tags not extracted.",
                    },
                    "email_content": "<p>Your PDFs have been processed but don't require any signatures.</p>",
                    "should_send_email": True
                }
            
            email_body_content = self._build_mapping_email_body(pdf_details)
            
            return {
                "success": True,
                "workflow_result": {
                "step": "STEP_2_COMPLETE",
                    "action": "AWAITING_SIGNER_MAPPING", 
                    "message": "Signer mapping request prepared. Waiting for user response.",
                    "thread_id": thread_id,
                    "pdf_info": pdf_details # Return only filename and tags
                },
                "email_content": email_body_content,
                "should_send_email": True
            }
            
        except Exception as e:
            logger.error(f"Error in Step 2: {str(e)}", exc_info=True)
            return {"step": "STEP_2_ERROR", "action": "Failed to prepare mapping request", "error": str(e)}

    def _step_3_send_confirmation_email(self, thread_id: str, client_email: str,
                                       filled_pdfs: List[Dict], signer_mapping: Dict) -> Dict[str, Any]:
        """
        Handles Step 3: Preparing confirmation request.
        
        This is triggered after signer mappings have been provided and saved,
        but before the final DocuSign envelope is sent. Instead of sending an email
        directly, it returns the email content for the agent orchestrator to send.
        
        Args:
            thread_id (str): The ID of the email thread.
            client_email (str): The email of the client.
            filled_pdfs (List[Dict]): A list of dictionaries representing filled PDFs.
            signer_mapping (Dict): The extracted signer mapping (tag: {name, email}).

        Returns:
            Dict[str, Any]: Status and email content for the confirmation request.
        """
        logger.info("Step 3: Preparing confirmation request")
        
        try:
            email_body = self._build_confirmation_email_body(filled_pdfs, signer_mapping)
            attachment_paths = self._save_and_get_attachment_paths(thread_id, filled_pdfs)
            
            return {
                "success": True,
                "workflow_result": {
                "step": "STEP_3_COMPLETE",
                    "action": "AWAITING_CONFIRMATION",
                    "message": "Confirmation request prepared. Waiting for user response.",
                    "thread_id": thread_id,
                },
                "email_content": email_body,
                "attachments": attachment_paths,
                "should_send_email": True
            }
            
        except Exception as e:
            logger.error(f"Error in Step 3: {str(e)}", exc_info=True)
            return {"step": "STEP_3_ERROR", "action": "Failed to prepare confirmation request", "error": str(e)}

    def _step_4_send_envelope(self, thread_id: str, client_email: str,
                             filled_pdfs: List[Dict], signer_mapping: Dict) -> Dict[str, Any]:
        """
        Handles Step 4: Sending the DocuSign envelope.
        
        This is the final step, executed when all conditions are met:
        PDFs are filled, signer mappings are provided, and confirmation is received.
        It clears the workflow state in the database upon successful completion.
        
        Args:
            thread_id (str): The ID of the email thread.
            client_email (str): The email of the client.
            filled_pdfs (List[Dict]): A list of dictionaries, each representing a filled PDF
                                       with its bytes and filename.
            signer_mapping (Dict): The final, confirmed signer mapping.

        Returns:
            Dict[str, Any]: Status of the DocuSign envelope sending operation.
        """
        logger.info("Step 4: Sending DocuSign envelope")
        
        try:
            pdf_data_list = []
            
            # This mapping is used by the DocuSign service.
            # It expects a dictionary mapping a (name, email) tuple to a list of DocuSign field names.
            signer_to_fields = {}
            
            for pdf in filled_pdfs:
                # Add PDF to envelope data list. The service expects 'file' and 'filename' keys.
                pdf_data_list.append({
                    'file': pdf['filled_pdf_bytes'],
                    'filename': pdf['filename']
                })
                
                # Map signers for this PDF's tags
                pdf_tags = pdf.get('needed_signature_tags', [])
                for tag in pdf_tags:
                    if tag in signer_mapping:
                        signer_info = signer_mapping[tag]
                        signer_key = (signer_info['name'], signer_info['email'])
                        if signer_key not in signer_to_fields:
                            signer_to_fields[signer_key] = []
                        signer_to_fields[signer_key].append(tag)
            
            # Send envelope using DocuSign service.
            # The service expects a list of PDF dictionaries and the signer-to-field mapping.
                envelope_id = self.docusign_service.send_envelope(
                pdf_data_list, signer_mapping
                )
            
            if envelope_id:
                logger.info(f"DocuSign envelope sent successfully with ID: {envelope_id}")
                # Clear state after successful send to prepare for new workflows
                delete_filled_pdfs_for_thread(self.db, thread_id)
                
                return {
                    "success": True,
                    "workflow_result": {
                    "step": "STEP_4_COMPLETE",
                    "action": "DocuSign envelope sent successfully",
                    "envelope_id": envelope_id,
                    "pdf_count": len(pdf_data_list),
                    "signer_count": len(signer_to_fields),
                    },
                    "email_content": "<p>Great news! Your documents have been successfully sent for signature via DocuSign. All signers will receive an email shortly.</p>",
                    "should_send_email": True
                }
            else:
                logger.error("DocuSign service returned no envelope ID - sending failed")
                return {
                    "step": "STEP_4_FAILED",
                    "action": "Failed to send DocuSign envelope",
                    "error": "DocuSign service returned no envelope ID"
                }
                
        except Exception as e:
            logger.error(f"Error in Step 4: {str(e)}", exc_info=True)
            return {"step": "STEP_4_ERROR", "action": "DocuSign sending failed", "error": str(e)}

    def process_signer_mapping_response(self, thread_id: str, email_body: str) -> Dict[str, Any]:
        """
        Processes an incoming email to extract signer mapping information.
        
        This method uses the NLP service to parse the email body and identify
        signer names and email addresses corresponding to signature tags.
        It then persists this mapping to the database.

        Args:
            thread_id (str): The ID of the email thread.
            email_body (str): The body of the email containing signer mapping details.

        Returns:
            Dict[str, Any]: Status of the signer mapping processing.
        """
        logger.info("Processing signer mapping response from email")
        try:
            # Use NLP to extract signer mappings from the email body
            extraction_results = self.llm_client.nlp_service.extract_all(email_body)
            docusign_data = extraction_results.get("docusign_signers")
            
            if not docusign_data or not docusign_data.get("signers"):
                logger.warning("No signer information found in email body")
                return {"success": False, "error": "No signer information found in email"}
            
            # Retrieve the needed signature tags for the PDFs in this thread
            # This ensures we only process signers for tags that actually exist in the documents.
            all_needed_tags = [] # Changed to list for NLP prompt
            filled_pdfs_in_thread = get_filled_pdfs(self.db, thread_id)
            for pdf in filled_pdfs_in_thread:
                tags = pdf.get('needed_signature_tags', [])
                all_needed_tags.extend(tags)
            
            # Extract user-provided roles from NLP results
            user_provided_signers = docusign_data.get("signers", [])
            user_roles = [signer.get("role") for signer in user_provided_signers if signer.get("role")]

            # Map user-friendly roles back to technical tags using NLP
            role_to_tag_mapping_response = self.llm_client.nlp_service.send_prompt(
                "role_to_tag_conversion", 
                json.dumps({"user_roles": user_roles, "available_tags": all_needed_tags})
            )

            if not role_to_tag_mapping_response or not isinstance(role_to_tag_mapping_response, dict):
                logger.warning("NLP failed to map user roles to technical tags.")
                return {"success": False, "error": "Failed to interpret signer roles."}

            # Retrieve existing mapping and merge
            current_mapping = get_signer_mapping(self.db, thread_id) # Get existing mapping
            final_signer_mapping = current_mapping.copy() if current_mapping else {} # Initialize with existing or empty
            
            # Normalise blank indicators (local helper)
            def _is_blank(v: Optional[str]) -> bool:
                return v is None or (isinstance(v, str) and v.strip().lower() in {"", "blank", "none", "n/a", "na", "null"})

            modifications_made = 0
            for signer in user_provided_signers:
                name = signer.get("name")
                email = signer.get("email")
                user_role = signer.get("role") # This is the user-friendly role
                
                # Get the actual technical tag from the NLP-generated mapping
                technical_tag = role_to_tag_mapping_response.get(user_role)
                
                if technical_tag and technical_tag in all_needed_tags:
                    if _is_blank(name) and _is_blank(email):
                        # User explicitly wants this field left blank -> remove mapping entry if exists
                        if technical_tag in final_signer_mapping:
                            final_signer_mapping.pop(technical_tag, None)
                            modifications_made += 1
                            logger.info(f"Cleared signer for {technical_tag} as requested via signer mapping response")
                    else:
                        # Provide / update signer
                        final_signer_mapping[technical_tag] = {"name": name, "email": email}
                        modifications_made += 1
                        logger.info(f"Modified {technical_tag}: {name} ({email}) via signer mapping response")
            
            if modifications_made > 0: # Check if there are any mappings after potential merge
                save_signer_mapping(self.db, thread_id, final_signer_mapping)
                # After saving a new mapping, we MUST require a new confirmation.
                set_confirmation_status(self.db, thread_id, False)
                logger.info(f"Successfully processed and saved {len(final_signer_mapping)} signer mappings. Confirmation status has been reset.")
                return {"success": True, "mapping_count": len(final_signer_mapping)}
            else:
                logger.warning("Could not parse signer mapping from email body or map roles to tags. No modifications applied.")
                return {"success": False, "error": "Could not parse signer mapping or map roles to tags."}
                
        except Exception as e:
            logger.error(f"Error processing signer mapping: {str(e)}", exc_info=True)
            return {"success": False, "error": str(e)}

    def _build_mapping_email_body(self, pdf_details: List[Dict]) -> str:
        """
        Constructs the email body for requesting signer mapping from the client.
        
        Args:
            pdf_details (List[Dict]): A list of dictionaries containing PDF filenames
                                       and their respective `needed_signature_tags`.

        Returns:
            str: The HTML-formatted email body.
        """
        body = """<p>We have successfully initiated the DocuSign workflow for your filled PDF(s). I need to assign signers to the signature fields found in your documents.</p>

<p>Please provide the name and email address for each signature requirement below:</p>

"""
        
        all_tags_in_pdfs = []
        for pdf in pdf_details:
            all_tags_in_pdfs.extend(pdf['tags'])

        # Convert technical tags to user-friendly roles using NLP
        friendly_roles_response = self.llm_client.nlp_service.send_prompt(
            "tag_to_role_conversion", json.dumps(all_tags_in_pdfs)
        )
        
        # Create a mapping from original tag to friendly role
        tag_to_friendly_role = {}
        if friendly_roles_response and isinstance(friendly_roles_response, list):
            for i, tag in enumerate(all_tags_in_pdfs):
                if i < len(friendly_roles_response):
                    tag_to_friendly_role[tag] = friendly_roles_response[i]

        # Stack multiple PDFs vertically with clear separation
        for i, pdf in enumerate(pdf_details):
            if i > 0:
                body += "<hr style='border: 1px solid #ccc; margin: 20px 0;'>\n\n"  # HTML separator between PDFs
            
            body += f"<h3>📄 {pdf['filename']}</h3>\n<ul>\n"
            for tag in pdf['tags']:
                friendly_role = tag_to_friendly_role.get(tag, tag) # Fallback to original tag if conversion fails
                body += f"  <li><strong>{friendly_role}:</strong> [Please provide Name and Email]</li>\n"
            body += "</ul>\n\n"
        
        body += """<p>Please reply with the signer information in this format:</p>
<ul>
<li><strong>[Role Name]:</strong> John Smith, john.smith@email.com</li>
</ul>

<p>For example:</p>
<ul>
<li><strong>Seller 1:</strong> Alice Brown, alice.b@example.com</li>
<li><strong>Broker:</strong> Bob Johnson, bob.j@example.com</li>
</ul>

<p><em>Note: If a signature field is not needed, you can leave it blank and it will be skipped in the DocuSign envelope.</em></p>

<p>Once I receive this information, I'll send you a confirmation before submitting to DocuSign.</p>"""
        return body

    def _build_confirmation_email_body(self, filled_pdfs: List[Dict], signer_mapping: Dict) -> str:
        """
        Constructs the email body for requesting confirmation of signer assignments.
        
        Args:
            filled_pdfs (List[Dict]): A list of dictionaries representing filled PDFs.
            signer_mapping (Dict): The extracted signer mapping.

        Returns:
            str: The HTML-formatted email body.
        """
        body = """<p>Please confirm the following DocuSign assignments before I send the documents:</p>

<h3>📋 DOCUMENTS TO BE SIGNED:</h3>

"""
        
        all_tags_in_pdfs = []
        for pdf in filled_pdfs:
            all_tags_in_pdfs.extend(pdf.get('needed_signature_tags', []))

        # Convert technical tags to user-friendly roles using NLP for display
        friendly_roles_response = self.llm_client.nlp_service.send_prompt(
            "tag_to_role_conversion", json.dumps(all_tags_in_pdfs)
        )

        tag_to_friendly_role = {}
        if friendly_roles_response and isinstance(friendly_roles_response, list):
            for i, tag in enumerate(all_tags_in_pdfs):
                if i < len(friendly_roles_response):
                    tag_to_friendly_role[tag] = friendly_roles_response[i]

        has_unmapped_fields = False
        for pdf in filled_pdfs:
            body += f"<h4>📄 {pdf['filename']}</h4>\n<ul>\n"
            pdf_tags = pdf.get('needed_signature_tags', [])
            for tag in pdf_tags:
                friendly_role = tag_to_friendly_role.get(tag, tag) # Fallback to original tag
                if tag in signer_mapping:
                    signer = signer_mapping[tag]
                    body += f"  <li>✅ <strong>{friendly_role}</strong> → {signer['name']} ({signer['email']})</li>\n"
                else:
                    body += f"  <li>⚪ <strong>{friendly_role}</strong> → <em>(will be left blank)</em></li>\n"
                    has_unmapped_fields = True
            body += "</ul>\n\n"
        
        if has_unmapped_fields:
            body += """<p><strong>📝 NOTE:</strong> <em>Some signature fields don't have assigned signers and will be left blank in the DocuSign envelope. This is perfectly fine if those signatures aren't required.</em></p>

"""
        
        body += """<p>Please reply with <strong>"CONFIRM"</strong> if this is correct, or provide corrections if needed.</p>"""
        return body

    def _is_confirmation_email(self, email_body: str) -> bool:
        """
        Determines via NLP whether the email body is a confirmation to proceed.
        Uses the 'docusign_confirmation_check' prompt.
        """
        try:
            result = self.llm_client.nlp_service.send_prompt("docusign_confirmation_check", email_body)
            if isinstance(result, dict):
                return bool(result.get("confirmed"))
        except Exception as e:
            logger.warning(f"Confirmation check failed via NLP: {e}")
        return False

    def _has_modification_request(self, email_body: str) -> bool:
        """
        Determines via NLP whether the email body contains a modification request.
        Uses the 'docusign_modification_check' prompt.
        """
        try:
            result = self.llm_client.nlp_service.send_prompt("docusign_modification_check", email_body)
            if isinstance(result, dict):
                return bool(result.get("modification_requested"))
        except Exception as e:
            logger.warning(f"Modification check failed via NLP: {e}")
        return False

    def process_confirmation_modifications(self, thread_id: str, email_body: str) -> Dict[str, Any]:
        """
        Processes modification requests in confirmation emails.
        
        Args:
            thread_id (str): The ID of the email thread.
            email_body (str): The body of the email containing modifications.

        Returns:
            Dict[str, Any]: Status of the modification processing.
        """
        logger.info("Processing confirmation modifications from email")
        try:
            # Use NLP to extract any signer modifications from the email body
            extraction_results = self.llm_client.nlp_service.extract_all(email_body)
            docusign_data = extraction_results.get("docusign_signers")
            
            if not docusign_data or not docusign_data.get("signers"):
                logger.warning("No modification information found in email body")
                return {"success": False, "error": "No modification information found in email"}
            
            # Get current signer mapping
            current_mapping = get_signer_mapping(self.db, thread_id)
            if not current_mapping:
                return {"success": False, "error": "No existing signer mapping found"}
            
            # Get needed signature tags for this thread
            all_needed_tags = []
            filled_pdfs_in_thread = get_filled_pdfs(self.db, thread_id)
            for pdf in filled_pdfs_in_thread:
                tags = pdf.get('needed_signature_tags', [])
                all_needed_tags.extend(tags)
            
            # Extract user-provided modifications
            user_provided_signers = docusign_data.get("signers", [])
            user_roles = [signer.get("role") for signer in user_provided_signers if signer.get("role")]

            # Map user-friendly roles back to technical tags using NLP
            role_to_tag_mapping_response = self.llm_client.nlp_service.send_prompt(
                "role_to_tag_conversion", 
                json.dumps({"user_roles": user_roles, "available_tags": all_needed_tags})
            )

            if not role_to_tag_mapping_response or not isinstance(role_to_tag_mapping_response, dict):
                logger.warning("NLP failed to map user roles to technical tags for modifications.")
                return {"success": False, "error": "Failed to interpret modification roles."}

            # Apply modifications to current mapping
            modifications_made = 0
            def _is_blank(v: Optional[str]) -> bool:
                return v is None or (isinstance(v, str) and v.strip().lower() in {"", "blank", "none", "n/a", "na", "null"})

            for signer in user_provided_signers:
                name = signer.get("name")
                email = signer.get("email")
                user_role = signer.get("role")
                
                technical_tag = role_to_tag_mapping_response.get(user_role)
                
                if technical_tag and technical_tag in all_needed_tags:
                    if _is_blank(name) and _is_blank(email):
                        # User wants this role left blank
                        if technical_tag in current_mapping:
                            current_mapping.pop(technical_tag, None)
                            modifications_made += 1
                            logger.info(f"Cleared signer for {technical_tag} per user request")
                    else:
                        # Update—use provided values where present, keep existing where missing
                        current_mapping[technical_tag] = {"name": name, "email": email}
                        modifications_made += 1
                        logger.info(f"Modified {technical_tag}: {name} ({email})")
            
            if modifications_made > 0:
                # Save updated mapping and reset confirmation status
                save_signer_mapping(self.db, thread_id, current_mapping)
                set_confirmation_status(self.db, thread_id, False)  # Reset confirmation
                logger.info(f"Successfully applied {modifications_made} modifications. Confirmation reset.")
                return {"success": True, "modifications_count": modifications_made}
            else:
                logger.warning("Could not apply any modifications from email body.")
                return {"success": False, "error": "Could not apply any modifications from email body."}
    
        except Exception as e:
            logger.error(f"Error processing confirmation modifications: {str(e)}", exc_info=True)
            return {"success": False, "error": str(e)}