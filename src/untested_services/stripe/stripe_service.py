import stripe
import logging
from typing import Optional

logger = logging.getLogger(__name__)

class StripeService:
    """
    Service to interact with the Stripe API for subscription management.
    """
    def __init__(self, api_key: str):
        """
        Initialize the Stripe service.
        
        Args:
            api_key: The Stripe API key.
        """
        if not api_key or api_key == "your_stripe_api_key":
            logger.warning("Stripe API key is not configured. StripeService will be disabled.")
            self.api_key = None
        else:
            self.api_key = api_key
            stripe.api_key = self.api_key
        
    def is_subscription_active(self, customer_id: str) -> bool:
        """
        Check if a customer has an active subscription.
        
        Args:
            customer_id: The Stripe customer ID.
            
        Returns:
            True if the customer has an active subscription, False otherwise.
        """
        if not self.api_key:
            logger.warning("Stripe service is disabled. Assuming customer is active.")
            # In a real scenario, you might want to return False here
            # but for development, we can default to True to not block processing.
            return True

        if not customer_id:
            return False
            
        try:
            # List all subscriptions for the customer
            subscriptions = stripe.Subscription.list(customer=customer_id, status='active', limit=1)
            
            # If there's at least one active subscription, return True
            if subscriptions and subscriptions.data:
                logger.info(f"Customer {customer_id} has an active subscription.")
                return True
            else:
                logger.warning(f"Customer {customer_id} has no active subscriptions.")
                return False
                
        except stripe.error.StripeError as e:
            logger.error(f"Stripe API error while checking subscription for {customer_id}: {e}")
            return False
        except Exception as e:
            logger.error(f"An unexpected error occurred while checking subscription for {customer_id}: {e}")
            return False

    def get_customer_by_email(self, email: str) -> Optional[stripe.Customer]:
        """
        Find a Stripe customer by their email address.
        
        Args:
            email: The email address to search for.
            
        Returns:
            The Stripe Customer object if found, otherwise None.
        """
        if not self.api_key:
            logger.warning("Stripe service is disabled. Cannot get customer by email.")
            return None
            
        try:
            customers = stripe.Customer.list(email=email, limit=1)
            if customers and customers.data:
                customer = customers.data[0]
                logger.info(f"Found customer in Stripe for email {email}: {customer.id}")
                return customer
            else:
                logger.info(f"No customer found in Stripe for email {email}")
                return None
        except stripe.error.StripeError as e:
            logger.error(f"Stripe API error while getting customer by email {email}: {e}")
            return None
        except Exception as e:
            logger.error(f"An unexpected error occurred while getting customer by email {email}: {e}")
            return None 