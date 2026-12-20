"""Pydantic schemas: the contract for everything the LLM returns."""
import re
from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator, model_validator

YesNo = Literal["Yes", "No"]
ComplaintCategory = Literal[
    "Product Defect",
    "Delivery Issue",
    "Billing & Payment",
    "Service Quality",
    "Technical Support",
    "Refund & Return",
    "Account Issue",
    "Other",
]
CaseStatus = Literal["Open", "In Progress", "Resolved", "Escalated", "Closed", "Not a Complaint"]

_EMPTY_MARKERS = {"", "n/a", "na", "none", "null", "not provided", "not stated", "unknown", "-"}
_EMAIL_RE = re.compile(r"^[\w.+-]+@[\w-]+(\.[\w-]+)+$")
_PLACEHOLDER_RE = re.compile(r"\[[^\]]{2,}\]")


class ComplaintCase(BaseModel):
    """Structured information extracted from one complaint document."""

    customer_name: Optional[str] = Field(..., description="Full name of the customer, or null if not stated.")
    email: Optional[str] = Field(..., description="Customer email address exactly as written, or null.")
    phone_number: Optional[str] = Field(..., description="Customer phone number exactly as written, or null.")
    complaint_category: ComplaintCategory = Field(..., description="Best-fitting complaint category.")
    issue_description: str = Field(..., description="One to three sentence factual description of the issue.")
    resolution_provided: Optional[str] = Field(..., description="Resolution already given, or null if none.")
    complaint: YesNo = Field(..., description="Yes if the document is a customer complaint, otherwise No.")
    escalation_required: YesNo = Field(..., description="Yes if the case was or must be escalated.")
    supporting_document_available: YesNo = Field(
        ..., description="Yes if the document says supporting evidence is attached or available."
    )
    case_status: CaseStatus = Field(..., description="Overall status of the case.")

    @field_validator("customer_name", "email", "phone_number", "resolution_provided", mode="before")
    @classmethod
    def _blank_to_none(cls, value):
        if value is None:
            return None
        text = str(value).strip()
        return None if text.lower() in _EMPTY_MARKERS else text

    @field_validator("email")
    @classmethod
    def _valid_email(cls, value):
        if value is not None and not _EMAIL_RE.match(value):
            return None  # malformed email is treated as missing rather than stored
        return value

    @field_validator("issue_description")
    @classmethod
    def _issue_not_empty(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("issue_description must not be empty")
        return value.strip()

    @model_validator(mode="after")
    def _consistent_status(self):
        if self.complaint == "No":
            self.case_status = "Not a Complaint"
            self.escalation_required = "No"
        return self


class CustomerEmail(BaseModel):
    """Customer-facing response email (signature is appended by code, not the LLM)."""

    subject: str = Field(..., description="Short professional subject line.")
    body: str = Field(..., description="Email body from greeting to closing sentence, without a signature.")

    @field_validator("subject", "body")
    @classmethod
    def _strip(cls, value: str) -> str:
        return value.strip()

    @field_validator("body")
    @classmethod
    def _body_quality(cls, value: str) -> str:
        if len(value) < 40:
            raise ValueError("email body is too short")
        if _PLACEHOLDER_RE.search(value):
            raise ValueError("email body contains a [placeholder]; use only facts from the document")
        return value


class CaseSummary(BaseModel):
    """Concise internal management summary."""

    case_overview: str = Field(..., description="Two-sentence overview of the case.")
    key_issue: str = Field(..., description="The core problem in one sentence.")
    action_taken: str = Field(..., description="Actions already taken, or 'None recorded'.")
    current_status: str = Field(..., description="Current state of the case.")
    recommended_next_action: str = Field(..., description="Single most useful next step (a recommendation).")
