"""Custom exception hierarchy used to drive retry vs. fatal handling."""


class ScrapingError(Exception):
    """Base class for all scraping-pipeline errors."""

    def __init__(self, message: str, source: str | None = None, job_id: str | None = None):
        super().__init__(message)
        self.source = source
        self.job_id = job_id


class RetryableError(ScrapingError):
    """Transient failure — timeout, 5xx, rate-limited (429), empty render."""


class FatalError(ScrapingError):
    """Non-retryable failure — captcha, bot-block, permanent 4xx, or a
    parser exception on a page that loaded successfully (signals the page
    layout changed and needs a selector/parser update, not a retry)."""


class ParserStructureError(FatalError):
    """Raised by a parser when an expected selector/field is missing from
    an otherwise successfully-loaded page."""


class CaptchaDetectedError(FatalError):
    """Raised by a scraper when a captcha/bot-challenge page is detected."""
