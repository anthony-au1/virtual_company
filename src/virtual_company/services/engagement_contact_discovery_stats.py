"""Execution-local aggregate telemetry for Engagement Contact Discovery."""

from dataclasses import asdict, dataclass, field

from virtual_company.services.engagement_contact_ranking import ContactRankingSummary


@dataclass
class ContactDiscoveryStats:
    """Counts and stage outcomes for one discovery execution."""

    stage: str = "context"
    failure_stage: str | None = None
    stage_outcomes: dict[str, str] = field(default_factory=dict)
    target_role_count: int | None = None
    configured_max_query_count: int = 0
    effective_results_per_query: int = 0
    effective_candidates_per_page: int = 0
    effective_max_contact_count: int = 0
    generated_query_count: int | None = None
    validated_query_count: int = 0
    query_validation_outcome: str = "not_reached"
    executed_query_count: int = 0
    query_generation_duration_ms: int = 0
    source_discovery_duration_ms: int = 0
    search_result_count: int = 0
    considered_search_result_count: int = 0
    invalid_search_url_count: int = 0
    duplicate_search_url_count: int = 0
    unique_eligible_source_count: int = 0
    selected_source_count: int = 0
    configured_source_limit: int = 0
    effective_source_limit: int = 0
    fetch_attempt_count: int = 0
    fetched_page_count: int = 0
    failed_fetch_count: int = 0
    unavailable_source_count: int = 0
    unsupported_or_empty_count: int = 0
    invalid_final_url_count: int = 0
    duplicate_final_url_count: int = 0
    truncated_page_count: int = 0
    extraction_eligible_page_count: int = 0
    fetch_duration_ms: int = 0
    extraction_operation_count: int = 0
    successful_extraction_count: int = 0
    failed_extraction_count: int = 0
    zero_candidate_page_count: int = 0
    extracted_candidate_count: int = 0
    extraction_duration_ms: int = 0
    evaluated_candidate_count: int = 0
    invalid_role_reference_count: int = 0
    invalid_discovery_reason_count: int = 0
    factual_grounding_rejection_count: int = 0
    grounded_candidate_count: int = 0
    grounding_duration_ms: int = 0
    deduplicated_candidate_count: int | None = None
    duplicate_candidates_removed: int | None = None
    deduplication_duration_ms: int = 0
    ranking_executed: bool | None = None
    ranking_provider: str | None = None
    ranking_model: str | None = None
    ranking_skip_reason: str | None = None
    ranking_validation_outcome: str | None = None
    ranking_fallback_used: bool | None = None
    ranking_fallback_category: str | None = None
    selected_contact_count: int | None = None
    ranking_duration_ms: int = 0
    persistence_selected_count: int | None = None
    persisted_contact_count: int | None = None
    persistence_outcome: str = "not_reached"
    persistence_duration_ms: int = 0

    def __post_init__(self) -> None:
        if not self.stage_outcomes:
            self.stage_outcomes = {
                stage: "not_reached"
                for stage in (
                    "context",
                    "query_generation",
                    "source_discovery",
                    "fetching",
                    "extraction",
                    "grounding",
                    "deduplication",
                    "ranking",
                    "persistence",
                )
            }

    def payload(self, duration_ms: int) -> dict[str, object]:
        payload = asdict(self)
        payload.pop("stage")
        payload["total_duration_ms"] = duration_ms
        return payload

    def start(self, stage: str) -> None:
        self.stage = stage
        if self.stage_outcomes[stage] != "completed":
            self.stage_outcomes[stage] = "in_progress"

    def complete(self, stage: str) -> None:
        self.stage_outcomes[stage] = "completed"

    def record_ranking(self, summary: ContactRankingSummary) -> None:
        self.ranking_executed = summary.executed
        self.ranking_provider = summary.provider
        self.ranking_model = summary.model
        self.ranking_skip_reason = summary.skip_reason
        self.ranking_validation_outcome = summary.validation_outcome
        self.ranking_fallback_used = summary.fallback_used
        self.ranking_fallback_category = summary.fallback_category
        self.selected_contact_count = summary.selected_contact_count

    def record_ranking_failure(
        self, *, executed: bool, provider: str, model: str
    ) -> None:
        self.ranking_executed = executed
        self.ranking_provider = provider
        self.ranking_model = model
