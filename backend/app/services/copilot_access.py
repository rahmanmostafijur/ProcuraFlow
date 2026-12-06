"""Who may read which Copilot document.

A document is readable by everyone who has the Copilot (``required_permission`` empty) or only by holders of one named
permission. The rule is evaluated twice for every answer: once inside the vector query, through the ``access`` metadata
stored with each vector, and again against the database row, so a deleted or since-restricted document is never shown
because an index entry lagged behind.
"""

from app.copilot.interfaces import PUBLIC_ACCESS
from app.core.deps import has_permission
from app.models.copilot import CopilotDocument
from app.models.user import User

MANAGE_PERMISSION = "copilot:documents"
# The only values a document's required permission may take. A fixed list keeps "who can see this" explainable.
VISIBILITY_PERMISSIONS = ("po:approve", "finance:manage", "supplier:write")


def held_visibility_permissions(user: User) -> list[str]:
    return [code for code in VISIBILITY_PERMISSIONS if has_permission(user, code)]


def access_values(user: User) -> list[str]:
    """What a vector query may match for this user: public passages and those of the permissions they hold."""
    return [PUBLIC_ACCESS, *held_visibility_permissions(user)]


def access_value_of(document: CopilotDocument) -> str:
    return document.required_permission or PUBLIC_ACCESS


def can_read(document: CopilotDocument, user: User) -> bool:
    return document.required_permission is None or has_permission(user, document.required_permission)


def can_manage(user: User) -> bool:
    return has_permission(user, MANAGE_PERMISSION)
