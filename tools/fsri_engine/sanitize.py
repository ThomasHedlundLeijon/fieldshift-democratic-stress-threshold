"""Output safety: HTML escaping and URL policy for everything the engine writes (section 24).

All registry text, external metadata and language data is treated as untrusted and escaped. URLs must pass
`check_url`: only https, mailto and site-relative URLs; no traversal out of the site; only allowlisted external
hosts; blocked hosts (K-1: fieldshift.streamlit.app is not an FSRI resource) are refused.
"""
import html
import posixpath
import re
from urllib.parse import urlsplit

from .util import REGISTRY, read_json

_SITE = None


def site_config():
    global _SITE
    if _SITE is None:
        _SITE = read_json(REGISTRY / "site.json")
    return _SITE


def esc(text):
    """Escape text for HTML element content and quoted attribute values."""
    return html.escape("" if text is None else str(text), quote=True)


class UnsafeURL(ValueError):
    pass


CONTROL = re.compile(r"[\x00-\x20\x7f]")


def host_allowed(host, path, cfg=None):
    cfg = cfg or site_config()
    host = (host or "").lower()
    for blocked in cfg["blocked_hosts"]:
        if host == blocked or host.endswith("." + blocked):
            return False, f"blocked host {host}"
    for rule in cfg["external_allowlist"]:
        if host == rule["host"] and path.startswith(rule.get("path_prefix", "/")):
            return True, "allowlisted"
    return False, f"host not on the external allowlist: {host}{path}"


def check_url(url, page_dir="", cfg=None):
    """Return the URL unchanged if it is safe for a generated page, else raise UnsafeURL."""
    if url is None or not isinstance(url, str) or not url.strip():
        raise UnsafeURL("empty URL")
    if CONTROL.search(url.strip()) or "\\" in url:
        raise UnsafeURL(f"control or backslash characters in URL: {url!r}")
    parts = urlsplit(url)
    scheme = parts.scheme.lower()
    if url.startswith("//"):
        raise UnsafeURL(f"protocol-relative URL: {url}")
    if scheme == "mailto":
        return url
    if scheme == "https":
        ok, why = host_allowed(parts.hostname, parts.path or "/", cfg)
        if not ok:
            raise UnsafeURL(why)
        return url
    if scheme:
        raise UnsafeURL(f"scheme not allowed: {scheme}")
    if url.startswith("#") or url.startswith("?"):
        return url
    joined = posixpath.normpath(posixpath.join(page_dir or ".", parts.path))
    if joined.startswith("..") or parts.path.startswith("/"):
        raise UnsafeURL(f"path leaves the site or is absolute: {url}")
    return url


def safe_href(url, page_dir="", cfg=None):
    return esc(check_url(url, page_dir, cfg))
