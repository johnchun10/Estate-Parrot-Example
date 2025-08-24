"""
Image Ordering Service

This module contains the business logic for the image ordering service.
"""

import json
import logging
from typing import List

from src.config import GEMINI_API_KEY
from src.services.nlp.gemini_api import GeminiAPI
from src.services.nlp.nlp_service import NlpService
from src.services.restb.roomfeatures import analyze_room_features

logger = logging.getLogger(__name__)

# As per documentation, these solutions are needed for the ordering task.
ORDERING_SOLUTIONS = ["roomtype", "features", "image_quality", "inspection_damage"]


def order_images_for_listing(image_urls: List[str]) -> List[int]:
    """
    Analyzes images and then uses an NLP model to determine the optimal display order.

    This function first calls the `analyze_room_features` service to get data
    for sorting images. It then passes this analysis to an NLP service
    which returns the best order for the images as a list of indices.

    Args:
        image_urls: A list of URLs for the images to be ordered.

    Returns:
        A list of indices representing the optimal image order, or an empty list on failure.
    """
    logger.info("Starting image ordering for %d images.", len(image_urls))

    analysis_result = analyze_room_features(
        image_urls=image_urls, solutions=ORDERING_SOLUTIONS
    )

    if analysis_result.get("error"):
        logger.error("Image analysis failed: %s", analysis_result.get("message"))
        return []

    try:
        gemini_api = GeminiAPI(model_name="gemini-1.5-flash", api_key=GEMINI_API_KEY)
        nlp_service = NlpService(gemini_api)
        analysis_json = json.dumps(analysis_result)

        ordered_indices = nlp_service.send_prompt(
            prompt_name="order_images", body=analysis_json
        )

        if not isinstance(ordered_indices, list) or not all(
            isinstance(i, int) for i in ordered_indices
        ):
            logger.error(
                "NLP service did not return a valid list of indices. Received: %s",
                ordered_indices,
            )
            return []

        if sorted(ordered_indices) != list(range(len(image_urls))):
            logger.error(
                "NLP service returned invalid indices. Expected permutation of %s, got %s.",
                list(range(len(image_urls))),
                ordered_indices,
            )
            return []

        logger.info("Successfully ordered images: %s", ordered_indices)
        return ordered_indices

    except Exception as e:
        logger.error("An unexpected error occurred during image ordering: %s", e, exc_info=True)
        return [] 