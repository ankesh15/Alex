from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator


class RetrievalFilters(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    document_ids: list[Annotated[str, StringConstraints(min_length=1, max_length=36)]] = Field(
        default_factory=list, max_length=50,
    )
    file_types: list[Literal["pdf", "docx", "txt"]] = Field(default_factory=list, max_length=3)
    filename: str | None = Field(default=None, min_length=1, max_length=255)
    section: str | None = Field(default=None, min_length=1, max_length=160)
    author: str | None = Field(default=None, min_length=1, max_length=160)
    page_from: int | None = Field(default=None, ge=1, le=100000)
    page_to: int | None = Field(default=None, ge=1, le=100000)

    @model_validator(mode="after")
    def validate_filters(self):
        if self.page_from is not None and self.page_to is not None and self.page_from > self.page_to:
            raise ValueError("The first page must be at or before the last page.")
        text_filters = [*self.document_ids, self.filename, self.section, self.author]
        if any(value and "\x00" in value for value in text_filters):
            raise ValueError("Filter values cannot contain NUL characters.")
        return self

    def canonical(self) -> dict | None:
        values = self.model_dump(exclude_defaults=True, exclude_none=True)
        for key in ("document_ids", "file_types"):
            if key in values:
                values[key] = sorted(set(values[key]))
        return values or None
