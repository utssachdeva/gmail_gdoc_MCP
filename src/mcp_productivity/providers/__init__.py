from mcp_productivity.providers.docs import DocsClient
from mcp_productivity.providers.email_base import EmailProvider, EmailSendRequest, EmailSendResult
from mcp_productivity.providers.gmail import GmailProvider

__all__ = [
    "DocsClient",
    "EmailProvider",
    "EmailSendRequest",
    "EmailSendResult",
    "GmailProvider",
]
