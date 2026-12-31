"""Reusable Pydantic field types.

Constraints that apply to the same concept in more than one model live here, so
a login email and an HR-created employee email cannot validate differently.
"""

from typing import Annotated

from pydantic import Field

# Deliberately permissive: the check is "looks addressable", not RFC 5322.
EMAIL_PATTERN = r"^[^\s@]+@[^\s@]+\.[^\s@]+$"

Email = Annotated[str, Field(min_length=3, max_length=320, pattern=EMAIL_PATTERN)]
PersonName = Annotated[str, Field(min_length=1, max_length=200)]
OrgLabel = Annotated[str, Field(min_length=1, max_length=200)]
