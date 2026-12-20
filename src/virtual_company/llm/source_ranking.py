"""Structured output shared by the Research and Exploration rankers."""

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

_NonEmptyString = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class RankedCompanySource(BaseModel):
    """One model-ranked source and its concise diagnostic reason."""

    model_config = ConfigDict(extra="forbid")

    candidate_id: _NonEmptyString
    reason: _NonEmptyString


class RankedCompanySources(BaseModel):
    """An ordered permutation of supplied source identifiers with reasons."""

    model_config = ConfigDict(extra="forbid")

    ranked_candidates: list[RankedCompanySource] = Field(min_length=1)
