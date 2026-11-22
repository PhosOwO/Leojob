"""Compatibility facade for the historical jat.storage import path.

New code should import persistence operations from their domain module.
"""

from jat.persistence.common import (
    APPLICATION_COLUMNS,
    _application_metadata,
    _company_identity,
    _first_metadata_value,
    _json_object,
    _minimal_application_extra,
    _normalize_application_time,
    _source_system,
    _text,
    _timestamp,
)
from jat.persistence.database import (
    _apply_pending_marker_backed_migrations,
    _create_company_identity_schema,
    _initialize_database,
    _initialize_database_v1,
    _migrate_application_identity,
    _migrate_application_metadata_columns,
    _migrate_capture_extra_data_v1,
    _migrate_capture_rule_proposal_status,
    _migrate_company_display_preferences,
    _pending_marker_backed_migrations,
    _restore_consolidated_applications,
    connect_database,
    database_session,
)
from jat.persistence.database import _DATABASE_SCHEMA_VERSION, _MARKER_BACKED_MIGRATION_KEYS
from jat.persistence.resume_profiles import (
    _collected_field_signature,
    collect_resume_fill_fields,
    get_active_resume_fill_profile,
    get_resume_fill_profile,
    migrate_legacy_internships,
    save_resume_fill_profile,
)
from jat.persistence.job_intents import (
    _normalize_job_title,
    agent_application_intent_snapshot,
    agent_update_application_intent_status,
    application_change_event_cursor,
    application_change_events_after,
    create_job_application_intent,
    job_application_companies,
    job_application_links,
    job_intent_states,
    link_job_application,
    update_job_application_intent,
)
from jat.persistence.capture_rules import (
    enqueue_capture_rule_proposal,
    get_capture_rule_proposal,
    load_user_capture_rules,
    pending_capture_rule_proposals,
    save_user_capture_rule,
    set_user_capture_rule_status,
    update_capture_rule_proposal,
)
from jat.persistence.jd import (
    _capture_jds,
    _jd_candidates,
    _jd_fields,
    applications_as_matches,
    export_workbook,
    upsert_jd_matches,
)
from jat.persistence.applications import (
    _archive_duplicate_applications,
    _archive_invalid_title_duplicates,
    _archive_row,
    _capture_source_fingerprint,
    _identity_registry_row,
    _latest_application_per_company_title,
    _reconcile_invalid_title_row,
    _refresh_archived_capture,
    _register_application_identity,
    _upsert_row,
    agent_archive_company_if_unchanged,
    agent_company_archive_candidates,
    archive_application,
    company_uuid_for_key,
    list_applications,
    reconcile_invalid_capture_titles,
    restore_company_applications,
    upsert_capture_applications,
)
