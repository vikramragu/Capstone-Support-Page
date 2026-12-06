import io
import logging

from desk.guard.logging_filter import PIIRedactingFilter

PAN = "ABCPE1234F"


def _capture() -> tuple[logging.Logger, io.StringIO]:
    buf = io.StringIO()
    handler = logging.StreamHandler(buf)
    handler.addFilter(PIIRedactingFilter())
    logger = logging.getLogger(f"test.{id(buf)}")
    logger.handlers = [handler]
    logger.setLevel(logging.INFO)
    logger.propagate = False
    return logger, buf


def test_log_message_args_are_redacted():
    logger, buf = _capture()
    logger.info("user said: %s", f"my PAN is {PAN} and OTP 482913")
    out = buf.getvalue()
    assert PAN not in out and "482913" not in out
    assert "[PAN]" in out and "[OTP]" in out


def test_plain_message_is_redacted():
    logger, buf = _capture()
    logger.warning("aadhaar 2345 6789 0123 phone 9876543210")
    out = buf.getvalue()
    assert "6789" not in out and "9876543210" not in out


def test_exception_text_is_redacted():
    logger, buf = _capture()
    try:
        raise ValueError(f"bad input {PAN}")
    except ValueError:
        logger.exception("failed")
    out = buf.getvalue()
    assert PAN not in out
