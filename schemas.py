"""Pydantic schemas for strict input validation and structured AI extraction."""

from typing import Any, Literal
from pydantic import BaseModel, Field, field_validator


MessageType = Literal[
    "transfer_request",
    "supplier_note",
    "owner_question",
    "chatter",
    "unclear",
]


class IncomingMessage(BaseModel):
    """Validated payload when a message enters the API."""

    sender: str = Field(default="Supervisor", min_length=1, max_length=80)
    text: str = Field(..., min_length=1, max_length=4000)
    timestamp: str | None = Field(default=None, max_length=40)
    idempotency_key: str | None = Field(default=None, max_length=128)

    @field_validator("text", "sender")
    @classmethod
    def must_not_be_blank(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field must not be blank.")
        return cleaned


class TransferRequestFields(BaseModel):
    """Structured details for moving tools, materials, or labour between sites."""

    category: Literal["tool", "material", "labour"] | None = None
    item: str | None = None
    quantity: int | None = Field(default=None, ge=1)
    from_site: str | None = None
    to_site: str | None = None
    needed_by: str | None = None


class SupplierNoteFields(BaseModel):
    """Structured details for supplier/labour balance notes and payment instructions."""

    supplier: str | None = None
    # Each line is [label, signed_amount], e.g. ["dawan ji return", -3000]
    lines: list[tuple[str, int]] = Field(default_factory=list)
    stated_total: int | None = None


class OwnerQuestionFields(BaseModel):
    """Direct question that needs a quick owner decision."""

    question: str | None = None
    options: list[str] = Field(default_factory=list)


class UnclearFields(BaseModel):
    """Tracks what is missing when a message is too vague to act on."""

    missing: list[str] = Field(default_factory=list)


class CallUpdateInput(BaseModel):
    """Validated payload when the owner logs context from an off-app phone call."""

    spoken_with: str = Field(..., min_length=1, max_length=100)
    summary: str = Field(..., min_length=1, max_length=2000)

    @field_validator("spoken_with", "summary")
    @classmethod
    def must_not_be_blank_call_field(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field must not be blank.")
        return cleaned


class ExtractionResult(BaseModel):
    """Unified output returned by the extraction agent."""

    message_type: MessageType
    fields: dict[str, Any] = Field(default_factory=dict)
    missing_fields: list[str] = Field(default_factory=list)
    needs_clarification: bool = False
    clarification_question: str | None = None
    # Model's self-reported guess (kept for logging only, never used for routing)
    llm_self_confidence: float = Field(default=0.5, ge=0.0, le=1.0)
    prompt_injection_detected: bool = False
