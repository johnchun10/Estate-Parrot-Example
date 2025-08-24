#!/usr/bin/env python3
"""
SQL Database Module

Handles PostgreSQL database helper functions.
Designed to connect to Google Cloud SQL PostgreSQL instances.
"""

import logging
from enum import Enum

import sqlalchemy
from sqlalchemy import Column, Integer, String, Text, DateTime, JSON, ForeignKey, func, text, LargeBinary, Boolean, ForeignKeyConstraint, Index
from sqlalchemy.orm import declarative_base, sessionmaker
from sqlalchemy.exc import SQLAlchemyError
from google.cloud.sql.connector import Connector, IPTypes

from config import DB_TYPE, DB_USER, DB_PASS, DB_NAME, INSTANCE_CONNECTION_NAME, TARGET_EMAIL

logger = logging.getLogger(__name__)

# Base class for all ORM models
Base = declarative_base()

class Client(Base):
    __tablename__ = 'clients'
    client_email = Column(String(255), primary_key=True)
    name = Column(String(255))
    client_blob = Column(JSON)
    client_defaults = Column(JSON)
    registered_at = Column(DateTime(timezone=True), nullable=False)
    paying = Column(Boolean, nullable=False, default=False)
    stripe_customer_id = Column(String(255), nullable=True)
    last_trial_reminder_at = Column(DateTime(timezone=True))
    last_trial_expiration_reminder_at = Column(DateTime(timezone=True))
    last_paid_at = Column(DateTime(timezone=True))

class Property(Base):
    __tablename__ = 'properties'
    address = Column(String(511), primary_key=True)
    data_blob = Column(JSON) # Using JSON instead of JSONB for wider compatibility, can be JSONB if PG specific
    been_scraped = Column(Boolean, default=False, nullable=False)

class EmailThread(Base):
    __tablename__ = 'email_threads'
    thread_id = Column(String(255), primary_key=True)
    client_email = Column(String(255), ForeignKey('clients.client_email'), nullable=False, index=True)
    thread_blob = Column(JSON)

class LastProcessedId(Base):
    __tablename__ = 'last_processed_id'
    email = Column(String(255), primary_key=True)
    last_processed_id = Column(String(255), nullable=False)

# Primary key should be (thread_id, filename)
# Filename is indexed so that it can be searched independently of the thread_id
class UnfilledPdfs(Base):
    __tablename__ = 'unfilled_pdfs'
    client_email = Column(String(255), ForeignKey('clients.client_email'), index=True)
    thread_id = Column(String(127), ForeignKey('email_threads.thread_id'), primary_key=True)
    filename = Column(String(255), primary_key=True, index=True)
    file = Column(LargeBinary, nullable=False)
    summary = Column(Text)

# Primary key should be (thread_id, filename)
# Filename is indexed so that it can be searched independently of the thread_id
class FilledPdfs(Base):
    __tablename__ = 'filled_pdfs'
    client_email = Column(String(255), ForeignKey('clients.client_email'), index=True)
    thread_id = Column(String(127), ForeignKey('email_threads.thread_id'), primary_key=True)
    filename = Column(String(255), primary_key=True, index=True)
    file = Column(LargeBinary, nullable=False)
    summary = Column(Text)
    ambiguous_fields = Column(JSON)
    needed_signature_tags = Column(JSON)
    signer_mapping = Column(JSON)
    confirmed = Column(Boolean, default=False, nullable=False)

class CurrentPdfs(Base):
    __tablename__ = 'current_pdfs'
    id = Column(Integer, primary_key=True, autoincrement=True)
    thread_id = Column(String(127))
    filename = Column(String(255))
    __table_args__ = (
        ForeignKeyConstraint(['thread_id', 'filename'], ['unfilled_pdfs.thread_id', 'unfilled_pdfs.filename']),
        ForeignKeyConstraint(['thread_id'], ['email_threads.thread_id']),
    )

class Templates(Base):
    __tablename__ = 'templates'
    client_email = Column(String(255), ForeignKey('clients.client_email'), nullable=False, primary_key=True)
    summary = Column(Text)
    filename = Column(String(255),primary_key=True)
    file = Column(LargeBinary, nullable=False)

class ActionTypes(Enum):
    STAGED_PHOTOS = 0
    FILLED_PDF = 1
    SENT_DOCUSIGN = 2
    RESTB_DESCRIPTION = 3
    EMAIL_SENT = 4
    PROPERTY_SCRAPED = 5
    TASK_CREATED = 6

class Actions(Base):
    __tablename__ = 'logs'
    id = Column(Integer, primary_key=True, autoincrement=True)
    timestamp = Column(DateTime(timezone=True), nullable=False, index=True)
    client_email = Column(String(255), ForeignKey('clients.client_email'), nullable=False)
    message_id = Column(String(127), nullable=False)
    thread_id = Column(String(127), ForeignKey('email_threads.thread_id'), nullable=False)
    action = Column(String(127), nullable=False)
    action_count = Column(Integer, nullable=False, default=1)
    __table_args__ = (
        Index('idx_actions_client_timestamp', 'client_email', 'timestamp'),
    )

class ActionCounts(Base):
    __tablename__ = 'action_counts'
    client_email = Column(String(255), nullable=False, primary_key=True)
    action = Column(String(128), nullable=False, primary_key=True)
    count = Column(Integer, nullable=False)

class Warnings(Base):
    __tablename__ = 'warnings'
    id = Column(Integer, primary_key=True, autoincrement=True)
    client_email = Column(String(255), ForeignKey('clients.client_email'), nullable=False)
    message_id = Column(String(127), nullable=False, index=True)
    thread_id = Column(String(127), ForeignKey('email_threads.thread_id'), nullable=False)
    level = Column(String(127), nullable=False)
    warning = Column(Text, nullable=False)
    timestamp = Column(DateTime(timezone=True), nullable=False, index=True)
    __table_args__ = (
        Index('idx_warnings_client_timestamp', 'client_email', 'timestamp'),
    )

class CalendarEvent(Base):
    """Calendar events table to store event data and metadata."""
    __tablename__ = 'calendar_events'
    
    id = Column(Integer, primary_key=True, autoincrement=True)
    client_email = Column(String(255), ForeignKey('clients.client_email'), nullable=False)
    google_calendar_id = Column(String(255), nullable=False)
    google_event_id = Column(String(255), nullable=False)
    summary = Column(String(255), nullable=False)
    description = Column(Text)
    location = Column(String(255))
    start_time = Column(DateTime(timezone=True))
    end_time = Column(DateTime(timezone=True))
    start_date = Column(DateTime(timezone=True))
    end_date = Column(DateTime(timezone=True))
    is_all_day = Column(Boolean, nullable=False, default=False)
    recurrence = Column(String(255))
    notifications = Column(JSON)  # Store notifications as JSON
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at = Column(DateTime(timezone=True), onupdate=func.now())
    source_email_id = Column(String(127))
    source_thread_id = Column(String(127), ForeignKey('email_threads.thread_id'))
    event_type = Column(String(127), nullable=False, default='meeting')
    __table_args__ = (
        Index('idx_calendar_events_client_email', 'client_email'),
        Index('idx_calendar_events_thread_id', 'source_thread_id'),
        Index('idx_calendar_events_google_event_id', 'google_event_id'),
        Index('idx_calendar_events_start_time', 'start_time'),
        Index('idx_calendar_events_end_time', 'end_time'),
        Index('idx_calendar_events_start_date', 'start_date'),
        Index('idx_calendar_events_end_date', 'end_date')
    )

class SQLDB:
    @staticmethod
    def get_engine():
        """
        Creates a SQLAlchemy engine instance using the Cloud SQL Python Connector.
        The connector will automatically use the credentials found via Application Default Credentials
        (which includes the GOOGLE_APPLICATION_CREDENTIALS env var).
        """

        def getconn():
            connector = Connector()

            conn = connector.connect(
                INSTANCE_CONNECTION_NAME,
                "pg8000",
                user=DB_USER,
                password=DB_PASS,
                db=DB_NAME,
                ip_type=IPTypes.PUBLIC
            )
            return conn

        engine = sqlalchemy.create_engine(
            sqlalchemy.URL.create(
                drivername=DB_TYPE,
                username=DB_USER,
                password=DB_PASS,
                host=INSTANCE_CONNECTION_NAME,
                database=DB_NAME
            ),
            creator=getconn,
            pool_size=5,
            max_overflow=2,
            pool_pre_ping=True
        )
        return engine
    
    def __init__(self):
        self.engine = SQLDB.get_engine()
        self.Session = sessionmaker(bind=self.engine)

    def create_tables(self):
        """
        Creates all database tables defined by the ORM models.
        
        Returns:
            bool: True if tables were created successfully, False otherwise.
        """
        try:
            expected_tables = [table.name for table in Base.metadata.tables.values()]
            logger.info(f"About to create tables: {', '.join(expected_tables)}")
            Base.metadata.create_all(self.engine)
            logger.info("Database tables created successfully")
            return True
        except SQLAlchemyError as e:
            logger.error(f"Failed to create database tables: {e}")
            return False
        except Exception as e:
            logger.error(f"Unexpected error while creating tables: {e}")
            return False

    def drop_tables(self):
        """
        Drops all database tables defined by the ORM models.
        Uses CASCADE to handle foreign key dependencies.
        """
        if TARGET_EMAIL == 'daniel@estateparrot.com':
            logger.error("Don't drop tables for main account")
            return False
            
        try:
            expected_tables = [table.name for table in Base.metadata.tables.values()]
            logger.info(f"About to drop tables: {', '.join(expected_tables)}")
            
            # Drop tables with CASCADE to handle foreign key dependencies
            # that might exist from tables not defined in current ORM models
            with self.engine.connect() as conn:
                for table_name in expected_tables:
                    try:
                        conn.execute(text(f"DROP TABLE IF EXISTS {table_name} CASCADE"))
                        logger.info(f"Dropped table: {table_name}")
                    except Exception as e:
                        logger.warning(f"Failed to drop table {table_name}: {e}")
                conn.commit()
            
            logger.info("Database tables dropped successfully")
            return True
        except SQLAlchemyError as e:
            logger.error(f"Failed to drop database tables: {e}")
            return False
        except Exception as e:
            logger.error(f"Unexpected error while dropping tables: {e}")
            return False


