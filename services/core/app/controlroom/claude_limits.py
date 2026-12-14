"""Claude quota polling removed at the owner's request (2026-10-20).

Execution helpers still import this module's redirect-safe opener to renew
credentials for actual work. Keep that compatibility without quota requests.
"""
from urllib.request import HTTPRedirectHandler, build_opener


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, msg, headers, newurl):
        return None


_opener = build_opener(_NoRedirect)


def snapshot():
    """No credential reads, token refreshes, or provider calls for quota checks."""
    return []
