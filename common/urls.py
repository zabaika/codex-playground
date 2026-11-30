"""Hostname comparison only; callers own scheme and network-access policy."""

from urllib.parse import urlsplit


def url_matches_domain(
    url: str, domain: str, *, allow_subdomains: bool = False
) -> bool:
    """Match a domain at a DNS label boundary; malformed URLs raise ValueError."""
    host = (urlsplit(url).hostname or "").removesuffix(".")
    domain = domain.lower().removesuffix(".")
    return bool(host and domain) and (host == domain or (
        allow_subdomains and host.endswith("." + domain)
    ))
