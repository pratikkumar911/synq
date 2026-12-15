from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator

BUSINESS_EXTRA = {"supplier", "visibility", "excerpt"}


class EventIn(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    event_id: str = Field(min_length=1)
    document_id: str = Field(min_length=1)
    revision: int = Field(gt=0)
    operation: Literal["upsert", "withdraw"]
    supplier: Optional[str] = None
    visibility: Optional[Literal["operations", "finance"]] = None
    excerpt: Optional[str] = None

    @model_validator(mode="after")
    def check_shape(self):
        if not self.event_id.strip() or not self.document_id.strip():
            raise ValueError("ids must not be blank")
        given = self.model_fields_set & BUSINESS_EXTRA
        if self.operation == "upsert":
            if given != BUSINESS_EXTRA or None in (self.supplier, self.visibility, self.excerpt):
                raise ValueError("upsert requires supplier, visibility and excerpt")
            if not self.supplier.strip():
                raise ValueError("supplier must not be blank")
        elif given:
            raise ValueError("withdraw must omit supplier, visibility and excerpt")
        return self


class AnswerIn(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    supplier: str
    question: str
