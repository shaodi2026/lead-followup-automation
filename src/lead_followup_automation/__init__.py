"""Lead follow-up automation: import, score, cadence, templates, pipeline, funnel."""
from .cadence import Cadence, FollowUpTask
from .funnel import FunnelReport, funnel_report
from .leads import Lead, deduplicate, import_csv, leads_from_csv_text, normalize_email, normalize_phone
from .pipeline import ALLOWED, STAGES, InvalidTransition, Pipeline, Transition
from .scoring import ScoringRules, score_all, score_lead
from .templates import render, render_for_step, stage_for_step

__all__ = [
    "Lead", "import_csv", "leads_from_csv_text", "deduplicate",
    "normalize_email", "normalize_phone",
    "ScoringRules", "score_lead", "score_all",
    "Cadence", "FollowUpTask",
    "render", "render_for_step", "stage_for_step",
    "Pipeline", "Transition", "InvalidTransition", "STAGES", "ALLOWED",
    "FunnelReport", "funnel_report",
]
__version__ = "1.0.0"
