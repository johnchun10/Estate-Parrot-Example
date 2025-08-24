"""
Manages client subscription and free trial status verification.
"""

import logging
from datetime import datetime, timedelta, timezone
from typing import Tuple, Optional
import os

from src.database.database import SQLDB
from src.services.stripe.stripe_service import StripeService
from src.database.database_helpers import add_client, get_client_by_email, update_client_stripe_id
from src.config import STRIPE_CHECKOUT_LINK, TEMPLATES_DIR

logger = logging.getLogger(__name__)

def verify_client_status(database: SQLDB, stripe_service: StripeService, client_email: str) -> Tuple[bool, Optional[str]]:
    """
    Verifies if a client is authorized to use the service (either in trial or subscribed).

    This function encapsulates the logic for:
    1. Ensuring a client record exists.
    2. Checking if the client is within their 14-day free trial.
    3. If the trial is over, checking for an active Stripe subscription.
    4. Using a fallback to look up the customer in Stripe by email if no local Stripe ID is found.

    Args:
        database: The database service instance.
        stripe_service: The Stripe service instance.
        client_email: The email of the client to verify.

    Returns:
        A tuple containing:
        - bool: True if the client is authorized, False otherwise.
        - Optional[str]: The HTML body of a rejection email if not authorized, otherwise None.
    """
    # Ensure client exists in the database to track registration date for trials
    add_client(database, client_email)
    client = get_client_by_email(database, client_email)
    
    # Check for active free trial
    is_in_trial = False
    if client and client.registered_at:
        registered_at = client.registered_at.astimezone(timezone.utc) if client.registered_at.tzinfo is None else client.registered_at
        if datetime.now(timezone.utc) - registered_at < timedelta(days=14):
            is_in_trial = True

    if is_in_trial:
        logger.info(f"Client {client_email} is authorized (in trial).")
        return True, None

    # Trial is over or N/A. Must check for subscription.
    is_subscribed = False
    stripe_customer_id = client.stripe_customer_id if client else None

    # If we don't have a Stripe ID locally, try to fetch it from Stripe as a fallback
    if not stripe_customer_id:
        logger.info(f"No Stripe ID for {client_email} in DB. Checking Stripe directly.")
        stripe_customer = stripe_service.get_customer_by_email(client_email)
        if stripe_customer:
            stripe_customer_id = stripe_customer.id
            logger.info(f"Found Stripe customer ID for {client_email}: {stripe_customer_id}. Updating local DB.")
            update_client_stripe_id(database, client_email, stripe_customer_id)
    
    # With a potential stripe_customer_id, check for an active subscription
    if stripe_customer_id:
        is_subscribed = stripe_service.is_subscription_active(stripe_customer_id)

    if is_subscribed:
        logger.info(f"Client {client_email} is authorized (subscribed).")
        return True, None

    # Client is not authorized
    logger.warning(f"Blocking email from unauthorized client {client_email}.")
    
    template_path = os.path.join(TEMPLATES_DIR, "trial_expired_email.html")
    with open(template_path, 'r') as f:
        reply_body = f.read()
    
    reply_body = reply_body.format(stripe_checkout_link=STRIPE_CHECKOUT_LINK)
    
    return False, reply_body 