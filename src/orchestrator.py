# TODO: remove, list templates/calendar events
# TODO: docusign
import logging
import json
from base64 import b64encode

from email_parser import Attachment, EmailParser
from gmail_service import GmailService
# from template_manager import TemplateManager
# from calendar_service import CalendarService
# from dropbox_service import DropboxService
# from drive_service import DriveService
# from stager import Stager
# from nlp_service import NlpService
# from docusign_service import DocusignService
from database.database import SQLDB
from email_constructor import construct_response_body
from database.database_helpers import get_thread_kvs, set_all_thread_kvs, get_current_pdfs, update_current_pdfs, get_unfilled_pdf_by_filename, add_client

logger = logging.getLogger(__name__)

def merge_kvs(old_kvs, new_kvs):
    return None

class Orchestrator:
    def __init__(self, parser: EmailParser, 
                        gmail_service: GmailService, 
                        pdf_processor, 
                        template_manager, 
                        calendar_service, 
                        dropbox_service, 
                        drive_service, 
                        stager, 
                        nlp_service, 
                        docusign_service, 
                        db: SQLDB):
        self.parser = parser
        self.gmail_service = gmail_service
        self.pdf_processor = pdf_processor
        self.template_manager = template_manager
        self.calendar_service = calendar_service
        self.dropbox_service = dropbox_service
        self.drive_service = drive_service
        self.stager = stager
        self.nlp_service = nlp_service
        self.docusign_service = docusign_service
        self.db = db

    def merge_kvs_nlp(self, old_kvs, new_kvs):
        body = 'old_kvs:' + json.dumps(old_kvs) + 'new_kvs' + json.dumps(new_kvs)
        nlp_service = self.nlp_service
        return nlp_service.send_prompt('merge_kvs', body)

    # simplified version of orchestrate_email for temporary testing
    def orchestrate_pdf_email (self, parsed_email):
        # If it does not return None, then thread_id, sender, body, and attachments are all set
        # parsed_email = self.parser.parse(self.gmail_service.api, message)
        self.parser.log_parsed_email(parsed_email)
        if not parsed_email:
            logger.error("Failed to parse email")
            return False
        # just extracts the parts from the JSON, not strictly necessary (saves space here)
        body, subject, client_name, client_email, thread_id, attachments = self.parser.get_parts(parsed_email)
        # attachments and pdfs are stored in-mem (no files)
        attached_pdfs: list[Attachment] = self.parser.get_pdfs(attachments)

        db = self.db
        if not db:
            return False
        
        add_client(db, client_email)

        # ensures all of these have the correct format
        nlp_info = self.nlp_service.extract_all(body)
        new_kvs = nlp_info['new_kvs']
        old_kvs = get_thread_kvs(db, thread_id)
        if old_kvs is None:
            old_kvs = {}
        print(f"old_kvs: {old_kvs}")
        print(f"new_kvs: {new_kvs}")
        kvs = self.merge_kvs_nlp(old_kvs, new_kvs)
        print(f"kvs: {kvs}")
        set_all_thread_kvs(db, thread_id, kvs)
        
        ambiguous_fields: list[str] = []

        failed_fills = []
        filled_pdfs = []

        # Get current pdfs
        # TODO: remove appending to filled_pdfs, do it here
        current_pdfs = []
        if len(attached_pdfs) > 0:
            current_pdfs = attached_pdfs
        else:
            current_pdf_names = get_current_pdfs(db, thread_id)
            if current_pdf_names is None:
                logger.error("No current pdfs found")
                return False
            for pdf_name in current_pdf_names:
                decoded_pdf = get_unfilled_pdf_by_filename(db, thread_id, pdf_name)
                if decoded_pdf is None:
                    logger.error(f"No pdf found for {pdf_name}")
                    failed_fills.append(pdf_name)
                    continue
                attachment: Attachment = Attachment(pdf_name, b64encode(decoded_pdf).decode('utf-8'), decoded_pdf)
                current_pdfs.append(attachment)
        
        # fill pdfs
        filled_pdfs = []
        filled_pdf_files = self.pdf_processor.fill_and_persist_pdfs(thread_id, client_email, current_pdfs, kvs, failed_fills)
        for pdf in filled_pdf_files:
            filled_pdfs.append(pdf['filled_pdf_bytes'])
            ambiguous_fields.extend(pdf['ambiguous_fields'])

        # Must do here because of foreign key constraint on current_pdfs
        if len(attached_pdfs) > 0:
            update_current_pdfs(db, thread_id, [pdf.filename for pdf in attached_pdfs if pdf.filename not in failed_fills])
        print("asserting current_pdfs: ", get_current_pdfs(db, thread_id))

        ambiguous_fields_string = ', '.join(ambiguous_fields)
        ambiguous_questions = self.nlp_service.send_prompt('ambiguous_questions', ambiguous_fields_string)

        # construct email
        email_body = construct_response_body(client_name, 
                                                    ambiguous_questions, 
                                                    failed_fills, 
                                                    filled_pdfs)

        # send email
        success = self.gmail_service.prepare_and_send_response(parsed_email, '', email_body, filled_pdfs)
        if not success:
            logger.error("Failed to send email")
            return False

        return True
        
    # earlier, keys property keys  extracted from pdf
    # # for now, don't add keys functionality
    # def update_property_db_from_body(self, db, body, property_name, keys):
    #     property_kvs = nlp.get_property_info(body, property_name)
    #     if len(property_kvs) > 0:
    #         db.update_kvs(property_info)
    #     # if additional_fields_blob does not contain all keys in PDF, add them
    #     db.add_keys(keys)

    # # data sources: scraping, body, database
    # # keys are so if property is already scraped, we don't have to grab all kvs
    # def get_property_info(self, db, body, property_name, keys):
    #     if db.is_scraped(property_name):
    #         # TODO: scrape null fields in additional_fields_blob
    #         return db.get_property_info(property_name, keys)
    #     else:
    #         # includes additional kvs
    #         unfilled = db.get_cols(property_name, keys)
    #         unfilled = [col for col in unfilled if col is None]
    #         scraped = scrape(unfilled)
    #         db.update_kvs(scraped)


    def orchestrate_email(self, message):
        # If it does not return None, then thread_id, sender, body, and attachments are all set
        parsed_email = self.parser.parse(self.gmail_service, message)
        self.parser.log_parsed_email(parsed_email)
        if not parsed_email:
            logger.error("Failed to parse email")
            return False
        # just extracts the parts from the JSON, not strictly necessary (saves space here)
        body, subject, client_name, client_email, thread_id, attachments = self.parser.get_parts(parsed_email)
        dropbox_links, drive_links = self.parser.get_links(body)
        # attachments and pdfs are stored in-mem (no files)
        pdfs: list[Attachment] = self.parser.get_pdfs(attachments)
        db = self.db
        if not db:
            return False
        # extract all pulls all name: request pairs from a file, and sends requests concurrently 
        # ensures all of these have the correct format
        nlp_info = self.nlp_service.extract_all(body)
        new_kvs = nlp_info['new_kvs']
        tasks = nlp_info['tasks']
        templates_to_save = nlp_info['templates_to_save']
        templates_to_use = nlp_info['templates_to_use']
        staging_style = self.nlp_service['staging_style']
        docusign_consent: bool = self.nlp_service['docusign_consent']
        logger.info(f"New KVs: {new_kvs}")
        
        # TODO: replace with actual db call
        old_kvs = db.get_kvs(thread_id)
        kvs = merge_kvs(old_kvs, new_kvs)
        # TODO: update db with new kvs
        
        ambiguous_questions = []
        needed_signatures = []

        # TODO: add unfilled pdfs to db
        failed_fills = []
        failed_template_saves = []
        failed_template_finds = []
        failed_template_fills = []
        failed_calendar = False
        failed_tasks = []
        failed_image_links = []
        failed_images = []
        filled_pdfs = []

        # LLM parse docusign signatures
        # TODO: ensure PDFS are filled:
        # TODO: replace with actual db call
        pdf_names, pdfs = db.get_current_pdfs(thread_id)
        docusign_consents, docusign_cosigners = self.docusign_service.parse_signatures(body, pdf_names)
        for docusign_consent, docusign_cosigner, pdf_name, pdf in zip(docusign_consents, docusign_cosigners, pdf_names, pdfs):
            if docusign_consent:
                docusign_success = self.docusign_service.send_docusign_requests(zip(docusign_cosigners, pdfs))

        # TODO: add filled pdfs to db
        # fill pdfs
        for pdf_name, pdf in pdfs:
            # filled is None if there was an error, ambiguos is always a list, if filled is not None, summary is not None
            filled, ambiguous, summary, new_needed_signatures = self.pdf_processor.fill_pdf(pdf, kvs)
            if not filled:
                failed_fills.append(pdf_name)
                continue
            filled_pdfs.append(filled)
            needed_signatures.extend(new_needed_signatures)
            if self.template_manager.should_save(templates_to_save, summary):
                # TODO: Should NLP be injected into class or function here? Probably class
                name = self.template_manager.name_from_summary(self.nlp_service, summary)
                if not self.template_manager.save_template(db, client_email, name, pdf):
                    failed_template_saves.append(name)
                    continue
            ambiguous_questions.extend(ambiguous)

        # fill templates
        for name in templates_to_use:
            template = self.template_manager.get_template(db, client_email, name)
            if not template:
                failed_template_finds.append(name)
                continue
            filled, ambiguous, _ = self.pdf_processor.fill_pdf(template, kvs)
            if filled:
                filled_pdfs.append(filled)
            else:
                failed_template_fills.append(name)
            ambiguous_questions.extend(ambiguous)

        # add tasks to calendar
        user_calservice = self.calendar_service.get_or_create_calendar(db, client_email)
        if user_calservice:
            for task in tasks:
                if not user_calservice.add_event(task):
                    failed_tasks.append(task)
        else:
            failed_calendar = True

        # TODO: simplify logic using return, continue
        # stage links
        def stage_links(service, links):
            for link in links:
                images = service.get_images(link) # (image_name, image) list
                if not images:
                    failed_image_links.append(link)
                    continue
                new_link = service.create_folder()
                if not new_link:
                    failed_image_links.append(link)
                    continue
                for image_name, image in images:
                    # TODO: Should this responsiblitiy be owned by nlp service?
                    room_type = self.nlp_service.get_room_type(image)
                    if not room_type:
                        failed_images.append(image_name)
                        continue
                    staged_image = self.stager.stage_image(image, room_type)
                    if not staged_image:
                        failed_images.append(image_name)
                        continue
                    added_images = service.add_images(new_link, staged_image)
                    if not added_images:
                        failed_images.extend(staged_image)
                        continue
                    added_images.append(image_name) # TODO: add image_name to db

        stage_links(self.dropbox_service, dropbox_links)
        stage_links(self.drive_service, drive_links)

        # construct email
        email_body = self.email_constructor.construct_email(body, 
                                                            ambiguous_questions, 
                                                            staging_style, 
                                                            docusign_success,
                                                            failed_fills, 
                                                            failed_template_saves, 
                                                            failed_template_finds, 
                                                            failed_template_fills, 
                                                            failed_calendar, 
                                                            failed_tasks, 
                                                            failed_image_links, 
                                                            failed_images, 
                                                            filled_pdfs)

        # send email
        self.email_service.send_email(thread_id, email_body)


        return True
