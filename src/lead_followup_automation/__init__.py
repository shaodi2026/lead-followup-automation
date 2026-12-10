"""Lead follow-up automation: import, dedupe (exact + fuzzy), score,
cadence, templates, pipeline, funnel, SLA checks, rule-based reply
intent classification, timezone-aware send windows, sequence step
analytics, pipeline value forecasting, CRM field-mapping import and
ICS calendar export. Zero third-party dependencies."""
from .cadence import Cadence, FollowUpTask
from .crm_import import MappingReport, import_crm_csv, import_crm_csv_text, map_headers
from .forecast import ForecastReport, expected_value_of, forecast_pipeline, rates_from_history
from .funnel import FunnelReport, funnel_report
from .fuzzy_dedupe import (
    MergeAudit, audit_report, company_similarity, find_clusters,
    fuzzy_deduplicate, merge_cluster, name_similarity, normalize_company,
)
from .ics_export import CalendarEvent, build_ics, events_from_sends, parse_ics, write_ics
from .intent import (
    IntentResult, accuracy_on_labeled, classify_batch, classify_intent,
    explain, intent_counts, suggested_action,
)
from .leads import Lead, deduplicate, import_csv, leads_from_csv_text, normalize_email, normalize_phone
from .pipeline import ALLOWED, STAGES, InvalidTransition, Pipeline, Transition
from .scoring import ScoringRules, score_all, score_lead
from .sequence_analytics import SequenceReport, StepEvent, analyze_sequence, events_from_outcomes, step_table_csv
from .sla import SLAConfig, SLAReport, SLAViolation, check_sla, worst_offenders
from .templates import render, render_for_step, stage_for_step
from .timezone_windows import (
    ScheduledSend, SendWindow, group_by_timezone, is_within_window,
    next_send_time, schedule_sends, schedule_table, send_time_for_due_date,
    to_local, to_utc, utc_offset_hours,
)

__all__ = [
    "Lead", "import_csv", "leads_from_csv_text", "deduplicate",
    "normalize_email", "normalize_phone",
    "ScoringRules", "score_lead", "score_all",
    "Cadence", "FollowUpTask",
    "render", "render_for_step", "stage_for_step",
    "Pipeline", "Transition", "InvalidTransition", "STAGES", "ALLOWED",
    "FunnelReport", "funnel_report",
    "fuzzy_deduplicate", "find_clusters", "merge_cluster", "MergeAudit",
    "audit_report", "normalize_company", "name_similarity", "company_similarity",
    "SLAConfig", "SLAReport", "SLAViolation", "check_sla", "worst_offenders",
    "classify_intent", "classify_batch", "IntentResult", "intent_counts",
    "suggested_action", "accuracy_on_labeled", "explain",
    "SendWindow", "ScheduledSend", "next_send_time", "send_time_for_due_date",
    "schedule_sends", "schedule_table", "group_by_timezone", "is_within_window",
    "to_local", "to_utc", "utc_offset_hours",
    "StepEvent", "SequenceReport", "analyze_sequence", "events_from_outcomes",
    "step_table_csv",
    "forecast_pipeline", "ForecastReport", "rates_from_history", "expected_value_of",
    "import_crm_csv", "import_crm_csv_text", "map_headers", "MappingReport",
    "CalendarEvent", "build_ics", "write_ics", "parse_ics", "events_from_sends",
]
__version__ = "2.0.0"
