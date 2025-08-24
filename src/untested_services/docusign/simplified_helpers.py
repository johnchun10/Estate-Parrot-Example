"""
Simplified Database Helpers for PDF-DocuSign Pipeline (moved to services.docusign package)

Only contains the essential functions needed for the 3-step workflow.
"""

import logging
from typing import List, Dict, Any, Optional

from database.database import SQLDB, FilledPdfs
from sqlalchemy.exc import SQLAlchemyError

logger = logging.getLogger(__name__)


def get_filled_pdfs(db: SQLDB, thread_id: str) -> List[Dict[str, Any]]:
    """Get all filled PDFs for a thread"""
    session = db.Session()
    try:
        pdfs = session.query(FilledPdfs).filter_by(thread_id=thread_id).all()
        result = []
        for pdf in pdfs:
            result.append({
                'filename': pdf.filename,
                'filled_pdf_bytes': pdf.file,
                'summary': pdf.summary,
                'ambiguous_fields': pdf.ambiguous_fields or [],
                'needed_signature_tags': pdf.needed_signature_tags or [],
                'signer_mapping': pdf.signer_mapping,
                'confirmed': pdf.confirmed
            })
        return result
    except SQLAlchemyError as e:
        logger.error(f"Error getting filled PDFs: {e}")
        return []
    finally:
        session.close()


def save_filled_pdf(db: SQLDB, client_email: str, thread_id: str, filename: str,
                   pdf_bytes: bytes, summary: str, ambiguous_fields: List[str],
                   needed_signature_tags: List[str] | None = None) -> bool:
    """Save a filled PDF with signature tags"""
    session = db.Session()
    try:
        pdf = FilledPdfs(
            client_email=client_email,
            thread_id=thread_id,
            filename=filename,
            file=pdf_bytes,
            summary=summary,
            ambiguous_fields=ambiguous_fields,
            needed_signature_tags=needed_signature_tags or [],
            signer_mapping=None,
            confirmed=False
        )
        session.merge(pdf)  # Use merge to handle duplicates
        session.commit()
        return True
    except SQLAlchemyError as e:
        logger.error(f"Error saving filled PDF: {e}")
        session.rollback()
        return False
    finally:
        session.close()


def delete_filled_pdfs_for_thread(db: SQLDB, thread_id: str) -> bool:
    """Delete all filled PDFs for a thread (clears state)"""
    session = db.Session()
    try:
        session.query(FilledPdfs).filter_by(thread_id=thread_id).delete()
        session.commit()
        logger.info(f"Cleared filled PDFs for thread {thread_id}")
        return True
    except SQLAlchemyError as e:
        logger.error(f"Error deleting filled PDFs: {e}")
        session.rollback()
        return False
    finally:
        session.close()


def get_signer_mapping(db: SQLDB, thread_id: str) -> Optional[Dict[str, Any]]:
    """Get signer mapping for a thread"""
    session = db.Session()
    try:
        pdf = session.query(FilledPdfs).filter_by(thread_id=thread_id).filter(
            FilledPdfs.signer_mapping.isnot(None)
        ).first()
        if pdf and pdf.signer_mapping:
            return pdf.signer_mapping
        return None
    except SQLAlchemyError as e:
        logger.error(f"Error getting signer mapping: {e}")
        return None
    finally:
        session.close()


def save_signer_mapping(db: SQLDB, thread_id: str, signer_mapping: Dict[str, Any]) -> bool:
    """Save signer mapping for all PDFs in a thread"""
    session = db.Session()
    try:
        pdfs = session.query(FilledPdfs).filter_by(thread_id=thread_id).all()
        for pdf in pdfs:
            pdf.signer_mapping = signer_mapping
        session.commit()
        logger.info(f"Saved signer mapping for thread {thread_id}")
        return True
    except SQLAlchemyError as e:
        logger.error(f"Error saving signer mapping: {e}")
        session.rollback()
        return False
    finally:
        session.close()


def get_confirmation_status(db: SQLDB, thread_id: str) -> bool:
    """Check if PDFs are confirmed for DocuSign"""
    session = db.Session()
    try:
        pdf = session.query(FilledPdfs).filter_by(thread_id=thread_id).first()
        if pdf:
            return pdf.confirmed
        return False
    except SQLAlchemyError as e:
        logger.error(f"Error getting confirmation status: {e}")
        return False
    finally:
        session.close()


def set_confirmation_status(db: SQLDB, thread_id: str, confirmed: bool) -> bool:
    """Set confirmation status for all PDFs in a thread"""
    session = db.Session()
    try:
        pdfs = session.query(FilledPdfs).filter_by(thread_id=thread_id).all()
        for pdf in pdfs:
            pdf.confirmed = confirmed
        session.commit()
        logger.info(f"Set confirmation status to {confirmed} for thread {thread_id}")
        return True
    except SQLAlchemyError as e:
        logger.error(f"Error setting confirmation status: {e}")
        session.rollback()
        return False
    finally:
        session.close() 