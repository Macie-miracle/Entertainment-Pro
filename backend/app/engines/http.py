import httpx

from ..config import get_settings
from .base import EngineError


def request(provider: str, method: str, url: str, *, missing_ok: bool = False, **kwargs) -> httpx.Response:
    """Call a provider and turn every failure into a message the user can act on."""
    timeout = kwargs.pop("timeout", get_settings().provider_timeout_seconds)
    try:
        r = httpx.request(method, url, timeout=timeout, **kwargs)
    except httpx.TransportError as e:
        raise EngineError(f"Could not reach {provider}. Try again in a moment.", retryable=True) from e
    if r.is_success or (missing_ok and r.status_code == 404):
        return r
    if r.status_code in (401, 403):
        raise EngineError(f"{provider} rejected the saved key. Check it in the Model center.")
    if r.status_code == 402:
        raise EngineError(f"Your {provider} account is out of credit.")
    if r.status_code == 429:
        raise EngineError(f"{provider} is limiting requests on your account. Try again shortly.", retryable=True)
    if r.status_code >= 500:
        raise EngineError(f"{provider} is having problems right now.", retryable=True)
    raise EngineError(f"{provider} did not accept this request (code {r.status_code}).")
