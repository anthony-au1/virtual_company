"""Regression checks for Engagement LLM structured-output contracts."""

import pytest
from pydantic import ValidationError

from virtual_company.workflows.engagement.schemas import (
    MAX_CANDIDATES_PER_PAGE,
    ContactFinding,
    ContactFindings,
    EngagementOutreachDraftOutput,
    EngagementStrategyGenerationOutput,
    GeneratedEngagementStrategy,
)


def test_contact_schema_preserves_fields_optional_values_and_limits() -> None:
    schema = ContactFinding.model_json_schema()
    assert schema["additionalProperties"] is False
    assert schema["required"] == ["full_name", "job_title", "excerpt"]
    for field in ("matched_target_role_ref", "reason"):
        assert schema["properties"][field]["default"] is None
        assert schema["properties"][field]["anyOf"] == [
            {"type": "string"},
            {"type": "null"},
        ]
    for field, minimum, maximum in (
        ("full_name", 1, 255),
        ("job_title", 1, 255),
        ("excerpt", 1, 1000),
    ):
        assert schema["properties"][field]["minLength"] == minimum
        assert schema["properties"][field]["maxLength"] == maximum
    for field, maximum in (("email", 320), ("linkedin_url", 400)):
        property_schema = schema["properties"][field]
        assert property_schema["default"] is None
        assert property_schema["anyOf"][0]["maxLength"] == maximum
        assert property_schema["anyOf"][1] == {"type": "null"}

    contacts_schema = ContactFindings.model_json_schema()
    assert contacts_schema["additionalProperties"] is False
    assert contacts_schema["required"] == ["contacts"]
    assert contacts_schema["properties"]["contacts"]["maxItems"] == (
        MAX_CANDIDATES_PER_PAGE
    )
    assert MAX_CANDIDATES_PER_PAGE == 10


def test_contact_models_preserve_validation_and_optional_defaults() -> None:
    finding = ContactFinding(
        full_name="Alex Chen",
        job_title="CTO",
        matched_target_role_ref="r1",
        reason="Relevant to the strategy.",
        excerpt="Alex Chen is CTO at Acme.",
    )
    assert finding.email is None
    assert finding.linkedin_url is None
    with pytest.raises(ValidationError):
        ContactFinding(
            full_name="",
            job_title="CTO",
            excerpt="Alex Chen is CTO at Acme.",
        )
    with pytest.raises(ValidationError):
        ContactFinding(
            full_name="Alex Chen",
            job_title="CTO",
            excerpt="Alex Chen is CTO at Acme.",
            unsupported="value",
        )
    with pytest.raises(ValidationError):
        ContactFindings(
            contacts=[
                finding.model_dump()
                for _ in range(MAX_CANDIDATES_PER_PAGE + 1)
            ]
        )


def test_strategy_output_schema_and_defaults_are_preserved() -> None:
    schema = EngagementStrategyGenerationOutput.model_json_schema()
    assert schema["additionalProperties"] is False
    assert schema["required"] == ["strategies"]
    strategy_schema = schema["$defs"]["GeneratedEngagementStrategy"]
    assert strategy_schema["additionalProperties"] is False
    assert strategy_schema["required"] == [
        "name",
        "value_proposition",
        "outreach_angle",
        "hypothesis_refs",
    ]
    assert strategy_schema["properties"]["hypothesis_refs"]["minItems"] == 1
    assert strategy_schema["properties"]["target_roles"]["items"]["$ref"] == (
        "#/$defs/TargetRoleInput"
    )
    role_schema = schema["$defs"]["TargetRoleInput"]
    assert role_schema["properties"]["priority"]["exclusiveMinimum"] == 0
    assert role_schema["required"] == ["role", "priority", "reason"]

    strategy = GeneratedEngagementStrategy(
        name="Integration partnership",
        value_proposition="Reduce integration effort.",
        outreach_angle="Discuss the expansion.",
        hypothesis_refs=["H1"],
    )
    assert strategy.target_roles == []
    assert strategy.reasoning is None
    with pytest.raises(ValidationError):
        GeneratedEngagementStrategy(
            name="Integration partnership",
            value_proposition="Reduce integration effort.",
            outreach_angle="Discuss the expansion.",
            hypothesis_refs=[],
        )


def test_outreach_output_contains_only_bounded_message_content() -> None:
    output = EngagementOutreachDraftOutput(
        subject="  A relevant subject  ",
        body="  A concise grounded message.  ",
    )
    assert output.subject == "A relevant subject"
    assert output.body == "A concise grounded message."

    with pytest.raises(ValidationError):
        EngagementOutreachDraftOutput(subject=None, body="  ")
    with pytest.raises(ValidationError):
        EngagementOutreachDraftOutput.model_validate(
            {"subject": None, "body": "A message", "reason": "Internal rationale"}
        )
