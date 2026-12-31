"""The agent's output schema cannot express a mandatory item."""

from backend.models.intake import ProposedItem, ProposedPlan


def test_agent_output_schema_has_no_verify_by_or_required():
    schema = str(ProposedPlan.model_json_schema())
    assert "verify_by" not in schema and 'required": true' not in schema
    assert "verify_by" not in ProposedItem.model_fields and "required" not in ProposedItem.model_fields
