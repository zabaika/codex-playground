"""Load platform domains once; keep matching policy with each consumer."""

from pathlib import Path
import re
import tomllib

from common.urls import url_matches_domain
from job_search.config import PACKAGE_ROOT


def load_platform_domains(config_dir: Path = PACKAGE_ROOT / "config") -> dict[str, tuple[str, ...]]:
    local = config_dir / "platform-domains.local.toml"
    path = local if local.exists() else config_dir / "platform-domains.example.toml"
    with path.open("rb") as handle:
        raw = tomllib.load(handle)
    values = raw.get("platform_domains", {})
    if not isinstance(values, dict):
        raise ValueError(f"{path}: platform_domains must be a table")
    required = {"linkedin", "hh_ru", "github", "gitlab", "habr", "medium", "aboutme", "telegram"}
    missing = required - values.keys()
    if missing:
        raise ValueError(f"{path}: Missing platform domains: {', '.join(sorted(missing))}")
    catalog = {}
    for platform, value in values.items():
        domains = [value] if isinstance(value, str) else value
        if not isinstance(domains, list) or not domains:
            raise ValueError(f"{path}: {platform} must be a domain string or nonempty list")
        normalized = []
        for domain in domains:
            if (not isinstance(domain, str) or len(domain) > 253 or "." not in domain
                    or not all(re.fullmatch(r"(?!-)[a-z0-9-]{1,63}(?<!-)", label)
                               for label in domain.lower().split("."))):
                raise ValueError(f"{path}: {platform} contains an invalid hostname")
            normalized.append(domain.lower())
        catalog[platform] = tuple(normalized)
    return catalog


PLATFORM_DOMAINS = load_platform_domains()


def platform_matches_url(url: str, platform: str, *, allow_subdomains: bool = False) -> bool:
    return any(url_matches_domain(url, domain, allow_subdomains=allow_subdomains)
               for domain in PLATFORM_DOMAINS[platform])


def platform_url_prefix(platform: str) -> str:
    """Regex prefix for HTTP(S) links on configured domains and subdomains."""
    domains = "|".join(re.escape(domain) for domain in PLATFORM_DOMAINS[platform])
    return rf"https?://(?:[a-z0-9-]+\.)*(?:{domains})\.?(?::\d+)?/"
