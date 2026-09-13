"""
Thin wrapper around tenacity so the rest of the codebase depends on one
local decorator (`with_retry`) rather than importing tenacity everywhere.
If the retry library is ever swapped, only this file changes.
"""
from __future__ import annotations

import logging

from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential_jitter,
)

from utils.errors import RetryableError

logger = logging.getLogger("ram_intel.retry")


def with_retry(max_attempts: int = 3, min_wait: float = 1.0, max_wait: float = 20.0):
    """Retries only on RetryableError, with exponential backoff + jitter.

    FatalError (and anything else) propagates immediately — retrying a
    captcha or a broken parser wastes time and increases block risk.
    """
    return retry(
        retry=retry_if_exception_type(RetryableError),
        stop=stop_after_attempt(max_attempts),
        wait=wait_exponential_jitter(initial=min_wait, max=max_wait),
        reraise=True,
    )
