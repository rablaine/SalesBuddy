"""
Idempotent database migrations for Sales Buddy.

This module provides safe, repeatable schema migrations that can run on every
deployment without risk of data loss. Each migration checks if it needs to run
before making changes.

Usage:
    from app.migrations import run_table_renames, run_migrations
    run_table_renames(db)   # Must run BEFORE db.create_all()
    run_migrations(db)      # Runs AFTER db.create_all()

Guidelines for adding new migrations:
1. Always check if the change is needed before applying (idempotent)
2. Use inspector.get_columns() to check for existing columns
3. Use inspector.get_table_names() to check for existing tables
4. Never use DROP TABLE or DROP COLUMN without explicit user confirmation
5. Add a descriptive print statement so deploy logs show what happened
6. Use create_migration_backup from app.services.migration_backups for snapshots;
   register new labels there so retry reuse and successful-startup retention apply
"""
from collections.abc import Callable

from sqlalchemy import inspect, text


def run_table_renames(db):
    """
    Rename tables from old call_logs naming to new notes naming.

    Must run BEFORE db.create_all() so SQLAlchemy sees the tables by their
    new names and doesn't create duplicate empty tables alongside the old ones.

    Uses ALTER TABLE RENAME TO (safe on SQLite 3.26+ which auto-updates FK
    references in other tables).
    """
    inspector = inspect(db.engine)
    existing = set(inspector.get_table_names())

    renames = [
        ('call_logs', 'notes'),
        ('call_logs_topics', 'notes_topics'),
        ('call_logs_partners', 'notes_partners'),
        ('call_logs_milestones', 'notes_milestones'),
        ('engagement_tasks', 'action_items'),
    ]

    any_renamed = False
    with db.engine.connect() as conn:
        for old, new in renames:
            if old in existing and new not in existing:
                conn.execute(text(f"ALTER TABLE [{old}] RENAME TO [{new}]"))
                print(f"  Renamed table '{old}' -> '{new}'")
                any_renamed = True
        conn.commit()

    if any_renamed:
        print("Table renames complete.")


def run_migrations(db):
    """
    Run all idempotent schema migrations.
    
    Safe to run multiple times - only applies changes that haven't been made yet.
    This replaces Flask-Migrate/Alembic for simpler, safer deployments.
    
    Args:
        db: SQLAlchemy database instance
    """
    inspector = inspect(db.engine)
    existing_tables = inspector.get_table_names()
    
    # =========================================================================
    # Add new migrations below this line
    # =========================================================================

    _migrate_dashboard_layout(db)
    _add_column_if_not_exists(
        db, inspector, 'manager_initiative_items', 'points_created_at', 'DATETIME',
    )
    _migrate_initiative_project_links(db)
    for column, definition in (
        ('active_key', 'VARCHAR(200)'),
        ('request_key', 'VARCHAR(200)'),
        ('initiator', 'VARCHAR(32)'),
        ('progress_json', 'TEXT'),
        ('progress_at', 'DATETIME'),
        ('last_success_at', 'DATETIME'),
    ):
        _add_column_if_not_exists(db, inspector, 'jobs', column, definition)
    from sqlalchemy import Index, MetaData, Table

    jobs = Table('jobs', MetaData(), autoload_with=db.engine)
    for column in ('active_key', 'request_key'):
        Index(f'uq_jobs_{column}', jobs.c[column], unique=True).create(db.engine, checkfirst=True)
    
    # Migration: Upgrade milestones table for MSX integration
    _migrate_milestones_for_msx(db, inspector)

    # Migration: Rename the persisted task classification without losing data
    _migrate_msx_task_hva_column(db, inspector)
    
    # Migration: Upgrade call_date from Date to DateTime for meeting timestamps
    _migrate_call_date_to_datetime(db, inspector)
    
    # Migration: Add milestone tracker fields (due_date, dollar_value, workload, etc.)
    _migrate_milestone_tracker_fields(db, inspector)
    
    # Migration: Add due_date column to msx_tasks table
    _migrate_msx_tasks_due_date(db, inspector)
    
    # Migration: Create opportunities table and add opportunity_id FK to milestones
    _migrate_opportunities_table(db, inspector)

    # Migration: Store the task's actual MSX creation timestamp
    _migrate_msx_tasks_created_on(db, inspector)
    _migrate_owned_task_inventory(db)

    # Repair legacy task parents before rebuilding the required-note schema.
    _migrate_msx_tasks_nullable_note(db, inspector)
    
    # Migration: Create sync_status table for tracking sync completion
    _migrate_sync_status_table(db, inspector)
    
    # Migration: Add on_deal_team column to opportunities table
    _migrate_opportunities_deal_team(db, inspector)
    
    # Migration: Add workiq_summary_prompt to user_preferences
    _migrate_workiq_summary_prompt(db, inspector)
    _migrate_se_specialty(db, inspector)
    _migrate_theme_family(db, inspector)
    _migrate_loading_indicator(db, inspector)
    
    # Migration: Add guided_tour_completed to user_preferences
    _migrate_guided_tour_completed(db, inspector)
    
    # Migration: Add dismissed_update_commit to user_preferences
    _migrate_dismissed_update_commit(db, inspector)

    # Migration: Add current_commit/previous_commit to user_preferences
    _migrate_commit_tracking(db, inspector)
    
    # Migration: Drop orphan tables from old auth/migration systems
    _drop_orphan_tables(db, existing_tables)

    # Migration: Create connect_exports table for Connect self-evaluation tracking
    _migrate_connect_exports_table(db, inspector)

    # Migration: Add workiq_connect_impact to user_preferences
    _migrate_workiq_connect_impact(db, inspector)

    # Migration: Drop colored_sellers column from user_preferences (feature removed)
    _drop_colored_sellers_column(db, inspector)

    # Migration: Add ai_summary column to connect_exports
    _migrate_connect_exports_ai_summary(db, inspector)

    # Migration: Normalize string TPIDs to integers (fixes type mismatch from early imports)
    _migrate_customer_tpid_to_int(db, inspector)

    # Migration: Enforce unique constraint on customers.tpid
    _migrate_customer_tpid_unique(db, inspector)

    # Migration: Drop user_id columns from all tables (single-user system)
    _drop_user_id_columns(db, inspector)

    # Migration: Add website and favicon_b64 columns to customers
    _migrate_customer_favicon_columns(db, inspector)

    # Migration: Make customer_id nullable on notes (support non-customer overview)
    _migrate_notes_nullable_customer(db, inspector)

    # Migration: Rename columns from old call_log naming to note naming
    _rename_calllog_columns(db, inspector)

    # Migration: Rename customers.overview -> account_context
    _rename_overview_to_account_context(db, inspector)

    # Migration: Add default template FK columns to user_preferences
    _add_column_if_not_exists(db, inspector, 'user_preferences', 'default_template_customer_id', 'INTEGER REFERENCES note_templates(id) ON DELETE SET NULL')
    _add_column_if_not_exists(db, inspector, 'user_preferences', 'default_template_noncustomer_id', 'INTEGER REFERENCES note_templates(id) ON DELETE SET NULL')

    # Migration: Seed built-in note templates if table is empty
    _seed_note_templates(db, inspector)

    # Migration: Add MSX detail columns to opportunities (cache-on-read)
    _migrate_opportunity_details_columns(db, inspector)

    # Migration: Rename partners.notes -> overview (avoid conflict with notes relationship)
    _rename_partner_notes_to_overview(db, inspector)

    # Migration: Add website and favicon_b64 columns to partners
    _migrate_partner_favicon_columns(db, inspector)

    # Migration: Add DAE (account owner) columns to customers
    _add_column_if_not_exists(db, inspector, 'customers', 'dae_name', 'VARCHAR(200)')
    _add_column_if_not_exists(db, inspector, 'customers', 'dae_alias', 'VARCHAR(100)')

    # Migration: Add CSAM table and customer FK
    _migrate_csam_support(db, inspector)

    # Migration: Create solution_engineers_territories M2M table (DSS territory linking)
    _migrate_se_territories(db, inspector)

    # Migration: Create alignment tables (custom alignment sync feature)
    _migrate_alignment_tables(db, inspector)

    # Migration: Add official MSXi snapshot columns to the U2C tables
    _migrate_u2c_official_import(db, inspector)

    # Migration: Add version-history columns for the automated U2C refresh
    _migrate_u2c_version_history(db, inspector)

    # Note: milestone_comments table is created by db.create_all() — no migration needed

    # Migration: Add review_status, review_notes, reviewed_at to revenue_analyses
    if _table_exists(inspector, 'revenue_analyses'):
        _add_column_if_not_exists(db, inspector, 'revenue_analyses', 'review_status',
                                  "VARCHAR(20) NOT NULL DEFAULT 'new'")
        _add_column_if_not_exists(db, inspector, 'revenue_analyses', 'review_notes', 'TEXT')
        _add_column_if_not_exists(db, inspector, 'revenue_analyses', 'reviewed_at', 'DATETIME')
        _add_column_if_not_exists(db, inspector, 'revenue_analyses', 'previous_review_status', 'VARCHAR(20)')
        _add_column_if_not_exists(db, inspector, 'revenue_analyses', 'previous_review_notes', 'TEXT')

    # Migration: Add backup settings to user_preferences (replaces backup_config.json)
    _add_column_if_not_exists(db, inspector, 'user_preferences', 'onedrive_path', 'VARCHAR(500)')
    _add_column_if_not_exists(db, inspector, 'user_preferences', 'backup_retention_daily', 'INTEGER NOT NULL DEFAULT 7')
    _add_column_if_not_exists(db, inspector, 'user_preferences', 'backup_retention_weekly', 'INTEGER NOT NULL DEFAULT 4')
    _add_column_if_not_exists(db, inspector, 'user_preferences', 'backup_retention_monthly', 'INTEGER NOT NULL DEFAULT 3')

    # One-time: migrate backup_config.json -> database
    _migrate_backup_config_to_db(db)

    # Migration: Add cached_comments_json and details_fetched_at to milestones
    if _table_exists(inspector, 'milestones'):
        _add_column_if_not_exists(db, inspector, 'milestones', 'cached_comments_json', 'TEXT')
        _add_column_if_not_exists(db, inspector, 'milestones', 'details_fetched_at', 'DATETIME')
        _add_column_if_not_exists(db, inspector, 'milestones', 'customer_commitment', 'VARCHAR(50)')
        _add_column_if_not_exists(db, inspector, 'milestones', 'owner_name', 'VARCHAR(200)')
        _add_column_if_not_exists(db, inspector, 'milestones', 'committed_at', 'DATETIME')
        _add_column_if_not_exists(db, inspector, 'milestones', 'completed_at', 'DATETIME')
        _add_column_if_not_exists(db, inspector, 'milestones', 'msx_created_on', 'DATETIME')
        _add_column_if_not_exists(db, inspector, 'milestones', 'msx_modified_on', 'DATETIME')

    # Migration: Add heartbeat_at column to sync_status (detect actively running syncs)
    if _table_exists(inspector, 'sync_status'):
        _add_column_if_not_exists(db, inspector, 'sync_status', 'heartbeat_at', 'DATETIME')

    _migrate_legacy_revenue_parents(db)

    # Data cleanup: Remove "Total" summary rows from revenue data (imported from spreadsheet)
    _cleanup_total_revenue_rows(db, existing_tables)

    # Note: customer_contacts table is created by db.create_all() - no migration needed

    # Migration: Add DSS seller mode columns to user_preferences
    _add_column_if_not_exists(db, inspector, 'user_preferences', 'user_role', 'VARCHAR(10)')
    _add_column_if_not_exists(db, inspector, 'user_preferences', 'my_seller_id', 'INTEGER REFERENCES sellers(id)')
    _add_column_if_not_exists(db, inspector, 'user_preferences', 'my_seller_alias', 'VARCHAR(100)')

    # Migration: Convert estimated_acr from string to integer (monthly $ amount)
    _migrate_estimated_acr_to_int(db, inspector)

    # Migration: Add engagement_writeback_mode to user_preferences
    _add_column_if_not_exists(db, inspector, 'user_preferences',
                              'engagement_writeback_mode', "VARCHAR(20) NOT NULL DEFAULT 'ai_summary'")

    # Migration: Add msx_auto_writeback to user_preferences (default off)
    _add_column_if_not_exists(db, inspector, 'user_preferences',
                              'msx_auto_writeback', "BOOLEAN NOT NULL DEFAULT 0")

    # Migration: Add last_copilot_sync to user_preferences
    _add_column_if_not_exists(db, inspector, 'user_preferences',
                              'last_copilot_sync', "DATETIME")

    # Migration: Add source and source_url columns to action_items
    _add_column_if_not_exists(db, inspector, 'action_items',
                              'source', "VARCHAR(20) NOT NULL DEFAULT 'engagement'")
    _add_column_if_not_exists(db, inspector, 'action_items',
                              'source_url', "VARCHAR(2000)")

    # Migration: Make action_items.engagement_id nullable (for copilot/project items)
    _make_column_nullable(db, inspector, 'action_items', 'engagement_id')

    # Migration: Add dashboard toggle preferences
    _add_column_if_not_exists(db, inspector, 'user_preferences',
                              'copilot_actions_enabled', "BOOLEAN NOT NULL DEFAULT 1")
    _add_column_if_not_exists(db, inspector, 'user_preferences',
                              'show_stale_milestones', "BOOLEAN NOT NULL DEFAULT 1")
    _add_column_if_not_exists(db, inspector, 'user_preferences',
                              'show_hygiene_tasks', "BOOLEAN NOT NULL DEFAULT 1")

    # Migration: Add project_id to action_items (for project-sourced tasks)
    _add_column_if_not_exists(db, inspector, 'action_items',
                              'project_id', "INTEGER REFERENCES projects(id)")

    # Migration: Add compensated_buckets to user_preferences (revenue bucket fallback)
    _add_column_if_not_exists(db, inspector, 'user_preferences',
                              'compensated_buckets', "TEXT")

    # Migration: Add milestone sync scheduler fields to user_preferences
    _add_column_if_not_exists(db, inspector, 'user_preferences',
                              'milestone_auto_sync', "BOOLEAN DEFAULT 1 NOT NULL")
    _add_column_if_not_exists(db, inspector, 'user_preferences',
                              'milestone_sync_hour', "INTEGER")
    _add_column_if_not_exists(db, inspector, 'user_preferences',
                              'milestone_sync_minute', "INTEGER")

    # Migration: Add title column to partner_contacts
    _add_column_if_not_exists(db, inspector, 'partner_contacts', 'title', 'VARCHAR(200)')

    # Migration: Create note_attendees table
    if 'note_attendees' not in inspector.get_table_names():
        db.session.execute(db.text('''
            CREATE TABLE note_attendees (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                note_id INTEGER NOT NULL REFERENCES notes(id),
                customer_contact_id INTEGER REFERENCES customer_contacts(id),
                partner_contact_id INTEGER REFERENCES partner_contacts(id),
                solution_engineer_id INTEGER REFERENCES solution_engineers(id),
                seller_id INTEGER REFERENCES sellers(id),
                external_name VARCHAR(200),
                external_email VARCHAR(255),
                created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        '''))
        db.session.execute(db.text(
            'CREATE INDEX idx_note_attendees_note_id ON note_attendees(note_id)'
        ))
        db.session.commit()
        print("  Created note_attendees table")

    # Migration: Add photo_b64 column to customer_contacts and partner_contacts
    _add_column_if_not_exists(db, inspector, 'customer_contacts', 'photo_b64', 'TEXT')
    _add_column_if_not_exists(db, inspector, 'partner_contacts', 'photo_b64', 'TEXT')
    _add_column_if_not_exists(db, inspector, 'customer_contacts', 'photo_full_b64', 'TEXT')
    _add_column_if_not_exists(db, inspector, 'partner_contacts', 'photo_full_b64', 'TEXT')

    # Note: internal_contacts table is created by db.create_all() - no migration needed

    # Migration: Add internal_contact_id FK to note_attendees
    _add_column_if_not_exists(db, inspector, 'note_attendees',
                              'internal_contact_id', 'INTEGER REFERENCES internal_contacts(id)')

    # Note: InternalContact records for DAEs are created during MSX account
    # sync (sync_accounts in msx.py), not seeded here. Users should run an
    # account sync after upgrading to populate DAEs as internal contacts.

    # Migration: Add AI-generated story fields to engagements
    _add_column_if_not_exists(db, inspector, 'engagements', 'business_outcome', 'TEXT')
    _add_column_if_not_exists(db, inspector, 'engagements', 'ai_key_individuals', 'TEXT')
    _add_column_if_not_exists(db, inspector, 'engagements', 'ai_technical_problem', 'TEXT')
    _add_column_if_not_exists(db, inspector, 'engagements', 'ai_business_impact', 'TEXT')
    _add_column_if_not_exists(db, inspector, 'engagements', 'ai_solution_resources', 'TEXT')
    _add_column_if_not_exists(db, inspector, 'engagements', 'ai_estimated_acr', 'INTEGER')
    _add_column_if_not_exists(db, inspector, 'engagements', 'ai_target_date', 'DATE')

    # Migration: Add stale_since column to customers (M&A detection)
    _add_column_if_not_exists(db, inspector, 'customers', 'stale_since', 'DATETIME')

    # Migration: Create engagement_contacts table and migrate key_individuals data
    _migrate_engagement_contacts(db, inspector)

    # Migration: Add entity tracking columns to usage_events
    _add_column_if_not_exists(db, inspector, 'usage_events', 'entity_type', 'VARCHAR(50)')
    _add_column_if_not_exists(db, inspector, 'usage_events', 'entity_id', 'INTEGER')

    # Migration: Rename CHURN_RISK category to DECLINING
    _rename_churn_risk_to_declining(db)

    # Migration: Add start_minimized to user_preferences (desktop shell tray boot)
    _add_column_if_not_exists(db, inspector, 'user_preferences',
                              'start_minimized', "BOOLEAN NOT NULL DEFAULT 0")

    # Migration: Add revenue bucket taxonomy tracking to user_preferences
    _add_column_if_not_exists(db, inspector, 'user_preferences',
                              'bucket_taxonomy_version', "INTEGER NOT NULL DEFAULT 0")
    _add_column_if_not_exists(db, inspector, 'user_preferences',
                              'bucket_taxonomy_notice', "TEXT")
    _add_column_if_not_exists(db, inspector, 'user_preferences',
                              'compensated_buckets_fiscal_year', "VARCHAR(10)")
    _add_column_if_not_exists(
        db,
        inspector,
        'user_preferences',
        'compensated_buckets_confirmed_taxonomy_version',
        "INTEGER",
    )
    _reconcile_msx_task_hva_flags(db, inspector)

    # Migration: Add activity coverage fields to meetings and MSX tasks
    _add_column_if_not_exists(db, inspector, 'prefetched_meetings',
                              'milestone_id', 'INTEGER REFERENCES milestones(id)')
    _add_column_if_not_exists(db, inspector, 'prefetched_meetings',
                              'draft_subject', 'VARCHAR(500)')
    _add_column_if_not_exists(db, inspector, 'prefetched_meetings',
                              'draft_description', 'TEXT')
    _add_column_if_not_exists(db, inspector, 'prefetched_meetings',
                              'draft_task_category', 'INTEGER')
    _add_column_if_not_exists(db, inspector, 'prefetched_meetings',
                              'draft_duration_minutes', 'INTEGER')
    _add_column_if_not_exists(db, inspector, 'prefetched_meetings',
                              'enrichment_status', 'VARCHAR(20)')
    _add_column_if_not_exists(db, inspector, 'prefetched_meetings',
                              'enrichment_summary', 'TEXT')
    _add_column_if_not_exists(db, inspector, 'prefetched_meetings',
                              'enrichment_error', 'TEXT')
    _add_column_if_not_exists(db, inspector, 'prefetched_meetings',
                              'enrichment_attempts', 'INTEGER NOT NULL DEFAULT 0')
    _add_column_if_not_exists(db, inspector, 'prefetched_meetings',
                              'enriched_at', 'DATETIME')
    _add_column_if_not_exists(db, inspector, 'prefetched_meetings',
                              'suggested_milestone_id',
                              'INTEGER REFERENCES milestones(id)')
    _add_column_if_not_exists(db, inspector, 'prefetched_meetings',
                              'milestone_match_reason', 'TEXT')
    _add_column_if_not_exists(db, inspector, 'msx_tasks',
                              'meeting_id',
                              'INTEGER REFERENCES prefetched_meetings(id)')
    _add_column_if_not_exists(db, inspector, 'msx_tasks',
                              'statecode', 'INTEGER')
    _add_column_if_not_exists(db, inspector, 'msx_tasks',
                              'statuscode', 'INTEGER')
    _add_column_if_not_exists(db, inspector, 'msx_tasks',
                              'actual_end', 'DATETIME')
    _add_column_if_not_exists(db, inspector, 'milestones',
                              'milestone_category', 'VARCHAR(100)')
    if 'msx_tasks' in existing_tables:
        with db.engine.connect() as conn:
            conn.execute(text(
                'CREATE UNIQUE INDEX IF NOT EXISTS ix_msx_tasks_meeting_id '
                'ON msx_tasks(meeting_id) WHERE meeting_id IS NOT NULL'
            ))
            conn.commit()

    # =========================================================================
    # End migrations
    # =========================================================================
    _migrate_task_customer_links(db)
    _add_column_if_not_exists(
        db, inspector, 'user_preferences', 'activity_coverage_blocklist',
        "JSON NOT NULL DEFAULT '[]'",
    )

    print("Database schema up to date.")


def _migrate_task_customer_links(db) -> None:
    """Add indexed customer attribution and backfill cached account task parents."""
    from app.models import Customer, Milestone, MsxTask
    from app.services.msx_api import extract_account_id_from_url

    inspector = inspect(db.engine)
    if 'msx_tasks' not in inspector.get_table_names():
        return
    _add_column_if_not_exists(
        db, inspector, 'msx_tasks', 'customer_id', 'INTEGER REFERENCES customers(id)',
    )
    with db.engine.begin() as conn:
        conn.execute(text(
            'CREATE INDEX IF NOT EXISTS ix_msx_tasks_customer_id ON msx_tasks(customer_id)'
        ))
    accounts = {
        account_id.lower(): customer_id
        for customer_id, url in db.session.query(Customer.id, Customer.tpid_url)
        for account_id in [extract_account_id_from_url(url)]
        if account_id
    }
    milestones = dict(db.session.query(Milestone.id, Milestone.customer_id).all())
    for task in MsxTask.query.filter(MsxTask.customer_id.is_(None)).all():
        if task.msx_regarding_type == 'account':
            task.customer_id = accounts.get((task.msx_regarding_id or '').lower())
        elif task.milestone_id:
            task.customer_id = milestones.get(task.milestone_id)
    db.session.commit()


def _sqlite_table_definitions(create_sql: str) -> list[str]:
    """Split SQLite table definitions without splitting expressions or quoted text."""
    import re

    body = create_sql[create_sql.index('(') + 1:create_sql.rindex(')')]
    tokens = r"""'(?:''|[^'])*'|"(?:""|[^"])*"|`[^`]*`|\[[^\]]*\]|[(),]"""
    depth = 0
    start = 0
    definitions = []
    for match in re.finditer(tokens, body):
        token = match.group()
        if token == '(':
            depth += 1
        elif token == ')':
            depth -= 1
        elif token == ',' and depth == 0:
            definitions.append(body[start:match.start()].strip())
            start = match.end()
    definitions.append(body[start:].strip())
    return definitions


def _initiative_project_schema_sql(create_sql: str, inspector) -> str:
    """Extend the original DDL, retaining unrelated columns and table constraints."""
    import re

    table = 'manager_initiative_items'
    definitions = _sqlite_table_definitions(create_sql)
    checks = [
        definition for definition in definitions
        if re.search(r'\bCHECK\s*\(', definition, re.IGNORECASE)
        and re.search(r'\bitem_type\b', definition, re.IGNORECASE)
    ]
    if len(checks) != 2 or any(
        re.match(r'item_type\b', definition, re.IGNORECASE) for definition in checks
    ):
        raise RuntimeError('Unexpected initiative item CHECK constraints; migration aborted')
    definitions = [definition for definition in definitions if definition not in checks]
    columns = {column['name'] for column in inspector.get_columns(table)}
    if 'project_id' not in columns:
        definitions.insert(0, 'project_id INTEGER')
        definitions.append('FOREIGN KEY (project_id) REFERENCES projects (id) ON DELETE SET NULL')
    else:
        project_fks = [
            fk for fk in inspector.get_foreign_keys(table)
            if fk['constrained_columns'] == ['project_id']
        ]
        if not project_fks:
            definitions.append(
                'FOREIGN KEY (project_id) REFERENCES projects (id) ON DELETE SET NULL'
            )
        elif any(
            fk['referred_table'] != 'projects' or fk['referred_columns'] != ['id']
            or fk['options'].get('ondelete', '').upper() != 'SET NULL'
            for fk in project_fks
        ):
            raise RuntimeError('Unexpected project foreign key; migration aborted')
    uniques = inspector.get_unique_constraints(table) + inspector.get_indexes(table)
    if not any(
        unique.get('unique', True) and unique['column_names'] == ['section_id', 'project_id']
        for unique in uniques
    ):
        definitions.append('UNIQUE (section_id, project_id)')
    definitions.extend([
        "CHECK (item_type IN ('milestone', 'engagement', 'project'))",
        "CHECK ((item_type = 'milestone' AND engagement_id IS NULL AND project_id IS NULL) "
        "OR (item_type = 'engagement' AND milestone_id IS NULL AND project_id IS NULL) "
        "OR (item_type = 'project' AND milestone_id IS NULL AND engagement_id IS NULL))",
    ])
    suffix = create_sql[create_sql.rindex(')') + 1:]
    return (
        'CREATE TABLE "_initiative_items_project_new" (\n'
        + ',\n'.join(definitions) + ')' + suffix
    )


def _migrate_initiative_project_links(db) -> None:
    """Atomically rebuild legacy initiative links after a WAL-aware SQLite backup.

    The original table is never renamed, so immutable discussed-point foreign
    keys keep referencing its stable name and IDs. Disk backups remain beside
    the database; in-memory databases retain an in-memory backup until completion.
    """
    import re

    table = 'manager_initiative_items'
    inspector = inspect(db.engine)
    if table not in inspector.get_table_names():
        return
    if db.engine.dialect.name != 'sqlite':
        raise RuntimeError('Initiative project migration requires SQLite')
    columns = inspector.get_columns(table)
    checks = inspector.get_check_constraints(table)
    normalized = [
        re.sub(r'[\s"()\[\]]', '', check['sqltext']).lower() for check in checks
    ]
    expected_checks = [
        "item_typein'milestone','engagement','project'",
        "item_type='milestone'andengagement_idisnullandproject_idisnull"
        "oritem_type='engagement'andmilestone_idisnullandproject_idisnull"
        "oritem_type='project'andmilestone_idisnullandengagement_idisnull",
    ]
    project_column = next((column for column in columns if column['name'] == 'project_id'), None)
    project_fk = any(
        fk['constrained_columns'] == ['project_id'] and fk['referred_table'] == 'projects'
        and fk['referred_columns'] == ['id']
        and fk['options'].get('ondelete', '').upper() == 'SET NULL'
        for fk in inspector.get_foreign_keys(table)
    )
    project_uniques = inspector.get_unique_constraints(table) + inspector.get_indexes(table)
    project_unique = any(
        unique.get('unique', True) and unique['column_names'] == ['section_id', 'project_id']
        for unique in project_uniques
    )
    if (project_column and project_column['nullable'] and project_fk and project_unique
            and all(check in normalized for check in expected_checks)):
        return

    with db.engine.connect() as connection:
        create_sql = connection.execute(text(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name=:table",
        ), {'table': table}).scalar_one()
    new_sql = _initiative_project_schema_sql(create_sql, inspector)
    _rebuild_sqlite_table(
        db, table, new_sql, '_initiative_items_project_new', 'initiative-projects',
    )
    print("  Added project links to initiative items, preserving discussion history")


def _rebuild_sqlite_table(
    db, table: str, new_sql: str, new_table: str, label: str, *,
    omitted_columns: tuple[str, ...] = (), expressions: dict[str, str] | None = None,
    omitted_indexes: tuple[str, ...] = (),
    sql_functions: dict[str, Callable[[object], object]] | None = None,
    renamed_columns: dict[str, str] | None = None,
) -> None:
    """Back up and atomically replace a table, preserving IDs, indexes, triggers and FKs."""
    from app.services.migration_backups import create_migration_backup
    from scripts.upgrade import CORE_TABLES

    columns = inspect(db.engine).get_columns(table)
    db.session.commit()
    connection = db.engine.raw_connection()
    raw = connection.driver_connection
    foreign_keys = raw.execute('PRAGMA foreign_keys').fetchone()[0]
    legacy_alter = raw.execute('PRAGMA legacy_alter_table').fetchone()[0]
    backup_path = None
    try:
        for name, function in (sql_functions or {}).items():
            raw.create_function(name, 1, function, deterministic=True)
        backup_path = create_migration_backup(raw, label)
        print(f"  {label} migration backup: {backup_path or 'isolated in-memory copy'}")

        raw.execute('PRAGMA foreign_keys=OFF')
        if raw.execute('PRAGMA foreign_keys').fetchone()[0]:
            raise RuntimeError(f'Could not disable foreign keys for {label} migration')
        raw.execute('BEGIN IMMEDIATE')
        existing_violations = set(raw.execute('PRAGMA foreign_key_check').fetchall())
        objects = raw.execute(
            "SELECT name, sql FROM sqlite_master WHERE tbl_name=? "
            "AND type IN ('index', 'trigger') AND sql IS NOT NULL", (table,),
        ).fetchall()
        if omitted_columns:
            import re

            for name, object_sql in objects:
                if name not in omitted_indexes and any(
                    re.search(rf'\b{re.escape(column)}\b', object_sql, re.IGNORECASE)
                    for column in omitted_columns
                ):
                    raise RuntimeError(f'{label} migration has dependent schema on a removed column')
        raw.execute(new_sql)
        copied = [column for column in columns if column['name'] not in omitted_columns
                  and not column.get('computed')]
        copied_names = [column['name'] for column in copied]
        copied_names.extend(name for name in expressions or {} if name not in copied_names)
        names = ', '.join('"' + name.replace('"', '""') + '"' for name in copied_names)
        values = ', '.join(
            (expressions or {}).get(name, '"' + name.replace('"', '""') + '"')
            for name in copied_names
        )
        raw.execute(
            f'INSERT INTO "{new_table}" ({names}) SELECT {values} FROM "{table}"'
        )
        before_count = raw.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]
        after_count = raw.execute(f'SELECT COUNT(*) FROM "{new_table}"').fetchone()[0]
        if before_count != after_count:
            raise RuntimeError(f'{label} migration row count mismatch')
        before_values = f'SELECT {values}, COUNT(*) FROM "{table}" GROUP BY {values}'
        after_values = f'SELECT {names}, COUNT(*) FROM "{new_table}" GROUP BY {names}'
        if raw.execute(
            f'{before_values} EXCEPT {after_values}'
        ).fetchone() or raw.execute(
            f'{after_values} EXCEPT {before_values}'
        ).fetchone():
            raise RuntimeError(f'{label} migration changed preserved values')
        old_sequence = None
        if raw.execute(
            "SELECT 1 FROM sqlite_master WHERE name='sqlite_sequence'",
        ).fetchone():
            old_sequence = raw.execute(
                'SELECT seq FROM sqlite_sequence WHERE name=?', (table,),
            ).fetchone()
        raw.execute(f'DROP TABLE "{table}"')
        # Views and external triggers may reference the canonical name during this gap.
        raw.execute('PRAGMA legacy_alter_table=ON')
        raw.execute(f'ALTER TABLE "{new_table}" RENAME TO "{table}"')
        raw.execute(f'PRAGMA legacy_alter_table={legacy_alter}')
        if old_sequence:
            raw.execute(
                'UPDATE sqlite_sequence SET seq=MAX(seq, ?) WHERE name=?',
                (old_sequence[0], table),
            )
        for name, object_sql in objects:
            if name in omitted_indexes:
                continue
            raw.execute(object_sql)
        for old_name, new_name in (renamed_columns or {}).items():
            quoted_old = '"' + old_name.replace('"', '""') + '"'
            quoted_new = '"' + new_name.replace('"', '""') + '"'
            raw.execute(f'ALTER TABLE "{table}" RENAME COLUMN {quoted_old} TO {quoted_new}')
        # Older migrations left unrelated dangling FKs in some deployed databases.
        # Only this table and its inbound references can change in this rebuild.
        affected_tables = {table}
        for (candidate,) in raw.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
        ).fetchall():
            quoted_candidate = '"' + candidate.replace('"', '""') + '"'
            if any(
                fk[2] == table
                for fk in raw.execute(f'PRAGMA foreign_key_list({quoted_candidate})')
            ):
                affected_tables.add(candidate)
        violations = []
        for affected_table in sorted(affected_tables):
            quoted_table = '"' + affected_table.replace('"', '""') + '"'
            violations.extend(
                row for row in raw.execute(f'PRAGMA foreign_key_check({quoted_table})').fetchall()
                if affected_table == table or row not in existing_violations
                or affected_table in CORE_TABLES or table not in CORE_TABLES
            )
        if violations:
            raise RuntimeError(f'{label} migration foreign key violations: {violations!r}')
        raw.commit()
    except Exception as error:
        raw.rollback()
        raise RuntimeError(
            f'{label} migration failed; rolled back. Backup: {backup_path or "memory"}'
        ) from error
    finally:
        try:
            raw.execute(f'PRAGMA legacy_alter_table={legacy_alter}')
            raw.execute(f'PRAGMA foreign_keys={foreign_keys}')
            if raw.execute('PRAGMA foreign_keys').fetchone()[0] != foreign_keys:
                raise RuntimeError(f'Could not restore {label} migration foreign key state')
        finally:
            for name in sql_functions or {}:
                raw.create_function(name, 1, None)
            connection.close()


def _migrate_owned_task_inventory(db) -> None:
    """Allow owned tasks outside local milestones, after a verified SQLite backup."""
    import re

    inspector = inspect(db.engine)
    if 'msx_tasks' not in inspector.get_table_names():
        return
    for name, definition in (
        ('is_current_owner', 'BOOLEAN NOT NULL DEFAULT 1'),
        ('is_created_by_user', 'BOOLEAN NOT NULL DEFAULT 0'),
        ('msx_regarding_id', 'VARCHAR(50)'),
        ('msx_regarding_type', 'VARCHAR(100)'),
        ('msx_regarding_name', 'VARCHAR(500)'),
    ):
        _add_column_if_not_exists(db, inspector, 'msx_tasks', name, definition)
    inspector = inspect(db.engine)
    column = next(c for c in inspector.get_columns('msx_tasks')
                  if c['name'] == 'milestone_id')
    legacy_parents = {
        ('milestone_id', '_old_milestones'): 'milestones',
        ('note_id', 'call_logs_backup'): 'notes',
        ('note_id', '_old_call_logs'): 'notes',
    }
    parent_repairs = {
        fk['referred_table']: legacy_parents[(fk['constrained_columns'][0], fk['referred_table'])]
        for fk in inspector.get_foreign_keys('msx_tasks')
        if len(fk['constrained_columns']) == 1
        and (fk['constrained_columns'][0], fk['referred_table']) in legacy_parents
        and fk['referred_columns'] == ['id']
    }
    if column['nullable'] and not parent_repairs:
        return
    with db.engine.connect() as connection:
        create_sql = connection.execute(text(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='msx_tasks'",
        )).scalar_one()
    new_sql = create_sql
    if not column['nullable']:
        new_sql, replaced = re.subn(
            r'((?:"milestone_id"|milestone_id)\s+INTEGER)\s+NOT\s+NULL',
            r'\1', new_sql, count=1, flags=re.IGNORECASE,
        )
        if replaced != 1:
            raise RuntimeError('Could not safely relax the MSX task milestone constraint')
    for old_parent, canonical_parent in parent_repairs.items():
        new_sql, replaced = re.subn(
            rf'(\bREFERENCES\s+)(?:"{old_parent}"|{old_parent})(?=\s*\()',
            rf'\1"{canonical_parent}"', new_sql, flags=re.IGNORECASE,
        )
        if replaced != 1:
            raise RuntimeError(f'Could not safely repair the MSX task {old_parent} reference')
    new_sql, renamed = re.subn(
        r'^(CREATE TABLE\s+)(?:"msx_tasks"|msx_tasks)',
        r'\1"_msx_tasks_owned_new"', new_sql, count=1, flags=re.IGNORECASE,
    )
    if renamed != 1:
        raise RuntimeError('Could not safely prepare the owned MSX task table')
    _rebuild_sqlite_table(db, 'msx_tasks', new_sql, '_msx_tasks_owned_new', 'owned-tasks')
    print('  MSX tasks now support work outside local milestones')


def _migrate_se_specialty(db, inspector) -> None:
    """Default existing/unset preferences to Data without changing explicit specialties."""
    inspector.clear_cache()
    if not _table_exists(inspector, 'user_preferences'):
        return
    _add_column_if_not_exists(
        db, inspector, 'user_preferences', 'se_specialty',
        "VARCHAR(40) DEFAULT 'data' NOT NULL",
    )
    with db.engine.begin() as connection:
        connection.execute(text(
            "UPDATE user_preferences SET se_specialty = 'data' "
            "WHERE se_specialty IS NULL OR TRIM(se_specialty) = ''"
        ))


def _migrate_theme_family(db, inspector) -> None:
    """Add the Graphite palette default without resetting existing appearance preferences."""
    inspector.clear_cache()
    if _table_exists(inspector, 'user_preferences'):
        _add_column_if_not_exists(
            db, inspector, 'user_preferences', 'theme_family',
            "VARCHAR(20) DEFAULT 'graphite' NOT NULL",
        )


def _migrate_loading_indicator(db, inspector) -> None:
    """Add loading feedback defaults without overwriting existing appearance choices."""
    inspector.clear_cache()
    if _table_exists(inspector, 'user_preferences'):
        _add_column_if_not_exists(
            db, inspector, 'user_preferences', 'loading_indicator_enabled',
            'BOOLEAN DEFAULT 1 NOT NULL',
        )
        _add_column_if_not_exists(
            db, inspector, 'user_preferences', 'loading_indicator_brightness',
            'INTEGER DEFAULT 100 NOT NULL',
        )


def _migrate_dashboard_layout(db) -> None:
    """Add dashboard presentation and geometry without resetting saved choices or positions."""
    from sqlalchemy import MetaData, Table, select

    inspector = inspect(db.engine)
    tables = set(inspector.get_table_names())
    for table, columns in (
        ('dashboards', (
            ('filter_config', "JSON NOT NULL DEFAULT '{}'"),
            ('subtitle', "VARCHAR(500) NOT NULL DEFAULT ''"),
            ('content_width', "VARCHAR(16) NOT NULL DEFAULT 'wide'"),
            ('display_style', "VARCHAR(16) NOT NULL DEFAULT 'cards'"),
            ('layout_revision', 'INTEGER NOT NULL DEFAULT 0'),
        )),
        ('dashboard_widgets', (
            ('filters', "JSON NOT NULL DEFAULT '{}'"),
            ('layout_column', 'INTEGER NOT NULL DEFAULT 0'),
            ('layout_row', 'INTEGER'),
            ('column_span', 'INTEGER NOT NULL DEFAULT 12'),
            ('row_span', 'INTEGER NOT NULL DEFAULT 8'),
            ('variant_key', "VARCHAR(32) NOT NULL DEFAULT 'detailed'"),
        )),
    ):
        if table in tables:
            for column, definition in columns:
                _add_column_if_not_exists(db, inspector, table, column, definition)
    if 'dashboard_widgets' not in tables:
        return
    widgets = Table('dashboard_widgets', MetaData(), autoload_with=db.engine)
    rows = db.session.execute(select(widgets).order_by(
        widgets.c.dashboard_id, widgets.c.sort_order, widgets.c.id,
    )).mappings().all()
    bottom: dict[int, int] = {}
    for row in rows:
        dashboard_id = row['dashboard_id']
        if row['layout_row'] is None:
            position = bottom.get(dashboard_id, 0)
            db.session.execute(widgets.update().where(widgets.c.id == row['id']).values(
                layout_row=position,
            ))
        else:
            position = row['layout_row']
        bottom[dashboard_id] = max(bottom.get(dashboard_id, 0), position + row['row_span'])
    db.session.commit()


def _add_column_if_not_exists(db, inspector, table: str, column: str, column_def: str):
    """
    Add a column to a table if it doesn't already exist.
    
    Args:
        db: SQLAlchemy database instance
        inspector: SQLAlchemy inspector instance
        table: Name of the table to modify
        column: Name of the column to add
        column_def: SQL column definition (e.g., 'TEXT', 'INTEGER DEFAULT 0')
    
    Example:
        _add_column_if_not_exists(db, inspector, 'customers', 'priority', 'INTEGER DEFAULT 0')
    """
    inspector.clear_cache()
    if not inspector.has_table(table):
        return
    columns = [c['name'] for c in inspector.get_columns(table)]
    if column not in columns:
        db.session.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {column_def}"))
        db.session.commit()
        print(f"  Added column '{column}' to '{table}'")


def _migration_table_sql(db, table: str) -> str:
    """Read original DDL rather than reconstructing a historical table from today's model."""
    with db.engine.connect() as connection:
        return connection.execute(text(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name=:table",
        ), {'table': table}).scalar_one()


def _replacement_table_sql(create_sql: str, table: str, replacement: str) -> str:
    """Rename only the CREATE target, never the live table or its inbound references."""
    import re

    identifier = rf'(?:"{re.escape(table)}"|`{re.escape(table)}`|\[{re.escape(table)}\]|{re.escape(table)})'
    sql, count = re.subn(
        rf'^(\s*CREATE TABLE\s+(?:IF NOT EXISTS\s+)?){identifier}(?=\s*\()',
        rf'\1"{replacement}"', create_sql, count=1, flags=re.IGNORECASE,
    )
    if count != 1:
        raise RuntimeError(f'Could not safely prepare replacement table for {table}')
    return sql


def _make_column_nullable(db, inspector, table: str, column: str) -> None:
    """Relax one constraint while preserving original columns, values and dependent schema."""
    import re

    inspector.clear_cache()
    if table not in inspector.get_table_names():
        return
    col_info = next((c for c in inspector.get_columns(table) if c['name'] == column), None)
    if not col_info or col_info['nullable']:
        return
    create_sql = _migration_table_sql(db, table)
    definitions = _sqlite_table_definitions(create_sql)
    identifier = rf'(?:"{re.escape(column)}"|`{re.escape(column)}`|\[{re.escape(column)}\]|{re.escape(column)})'
    changed = 0
    for index, definition in enumerate(definitions):
        if re.match(rf'^{identifier}\s', definition, re.IGNORECASE):
            tokens = r"""'(?:''|[^'])*'|"(?:""|[^"])*"|`[^`]*`|\[[^\]]*\]|[()]|\bNOT\s+NULL\b"""
            depth = 0
            for match in re.finditer(tokens, definition, re.IGNORECASE):
                token = match.group()
                if token == '(':
                    depth += 1
                elif token == ')':
                    depth -= 1
                elif depth == 0 and re.fullmatch(r'NOT\s+NULL', token, re.IGNORECASE):
                    definitions[index] = definition[:match.start()] + definition[match.end():]
                    changed += 1
                    break
            break
    if changed != 1:
        raise RuntimeError(f'Could not safely relax {table}.{column}')
    replacement = f'_{table}_{column}_nullable'
    new_sql = (
        f'CREATE TABLE "{replacement}" (\n' + ',\n'.join(definitions)
        + ')' + create_sql[create_sql.rindex(')') + 1:]
    )
    _rebuild_sqlite_table(db, table, new_sql, replacement, 'nullable-column')
    inspector.clear_cache()
    db.session.expire_all()
    print(f"  Made '{table}.{column}' nullable, preserving data and dependent schema")


def _add_index_if_not_exists(db, inspector, table: str, index_name: str, columns: list):
    """
    Add an index to a table if it doesn't already exist.
    
    Args:
        db: SQLAlchemy database instance
        inspector: SQLAlchemy inspector instance
        table: Name of the table
        index_name: Name for the index
        columns: List of column names to index
    
    Example:
        _add_index_if_not_exists(db, inspector, 'notes', 'ix_notes_date', ['call_date'])
    """
    existing_indexes = [idx['name'] for idx in inspector.get_indexes(table)]
    if index_name not in existing_indexes:
        cols = ', '.join(columns)
        with db.engine.connect() as conn:
            conn.execute(text(f"CREATE INDEX {index_name} ON {table} ({cols})"))
            conn.commit()
        print(f"  Added index '{index_name}' on '{table}'")


def _table_exists(inspector, table: str) -> bool:
    """Check if a table exists in the database."""
    return table in inspector.get_table_names()


def _column_exists(inspector, table: str, column: str) -> bool:
    """Check if a column exists in a table."""
    columns = [c['name'] for c in inspector.get_columns(table)]
    return column in columns


def _migrate_backup_config_to_db(db):
    """One-time migration: move backup_config.json values into user_preferences.

    Reads onedrive_path and retention from the old JSON config file and writes
    them into the database.  Only runs if the DB has no onedrive_path set yet
    and the JSON file exists.  Safe to run multiple times (idempotent).
    """
    import json
    import os
    from pathlib import Path

    # Check if DB already has an onedrive_path set
    with db.engine.connect() as conn:
        row = conn.execute(
            text("SELECT onedrive_path FROM user_preferences LIMIT 1")
        ).fetchone()
        if row and row[0]:
            return  # Already migrated

    # Find the old config file
    project_root = Path(os.path.abspath(__file__)).parent.parent
    config_path = project_root / "data" / "backup_config.json"
    if not config_path.exists():
        return

    try:
        with open(config_path, "r", encoding="utf-8-sig") as f:
            config = json.load(f)
    except (json.JSONDecodeError, OSError):
        return

    onedrive = config.get("onedrive_path", "")
    if not onedrive:
        return

    retention = config.get("retention", {})
    daily = retention.get("daily", 7)
    weekly = retention.get("weekly", 4)
    monthly = retention.get("monthly", 3)

    with db.engine.connect() as conn:
        conn.execute(text(
            "UPDATE user_preferences SET "
            "onedrive_path = :path, "
            "backup_retention_daily = :daily, "
            "backup_retention_weekly = :weekly, "
            "backup_retention_monthly = :monthly "
            "WHERE id = (SELECT id FROM user_preferences LIMIT 1)"
        ), {"path": onedrive, "daily": daily, "weekly": weekly, "monthly": monthly})
        conn.commit()
    print(f"  Migrated backup config to database (OneDrive: {onedrive})")


def _migrate_milestones_for_msx(db, inspector):
    """Extend pre-MSX milestones without deleting records or note associations."""
    inspector.clear_cache()
    if _table_exists(inspector, 'milestones'):
        if not _column_exists(inspector, 'milestones', 'msx_milestone_id'):
            _add_column_if_not_exists(
                db, inspector, 'milestones', 'msx_milestone_id', 'VARCHAR(50)',
            )
        for column, definition in (
            ('milestone_number', 'VARCHAR(50)'), ('title', 'VARCHAR(500)'),
            ('msx_status', 'VARCHAR(50)'), ('msx_status_code', 'INTEGER'),
            ('opportunity_name', 'VARCHAR(500)'),
        ):
            _add_column_if_not_exists(db, inspector, 'milestones', column, definition)
        inspector.clear_cache()
        unique = inspector.get_unique_constraints('milestones') + inspector.get_indexes('milestones')
        if not any(item.get('unique', True) and item['column_names'] == ['msx_milestone_id']
                   for item in unique):
            with db.engine.begin() as connection:
                connection.execute(text(
                    'CREATE UNIQUE INDEX IF NOT EXISTS uq_milestones_msx_milestone_id '
                    'ON milestones(msx_milestone_id)',
                ))
    
    # Create msx_tasks table if it doesn't exist
    if not _table_exists(inspector, 'msx_tasks'):
        print("  Creating msx_tasks table...")
        with db.engine.connect() as conn:
            conn.execute(text("""
                CREATE TABLE msx_tasks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    msx_task_id VARCHAR(50) NOT NULL UNIQUE,
                    msx_task_url VARCHAR(2000),
                    subject VARCHAR(500) NOT NULL,
                    description TEXT,
                    task_category INTEGER NOT NULL,
                    task_category_name VARCHAR(100),
                    duration_minutes INTEGER DEFAULT 60 NOT NULL,
                    is_hva BOOLEAN DEFAULT 0 NOT NULL,
                    note_id INTEGER REFERENCES notes(id),
                    milestone_id INTEGER NOT NULL REFERENCES milestones(id),
                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL
                )
            """))
            conn.commit()
        print("    Created msx_tasks table")
    
    
def _migrate_call_date_to_datetime(db, inspector):
    """Convert historical local note dates without renaming their live parent table."""
    import re

    inspector.clear_cache()
    if not _table_exists(inspector, 'notes'):
        return
    
    # Check if call_date is already DateTime by inspecting column type
    columns = {c['name']: c for c in inspector.get_columns('notes')}
    if 'call_date' not in columns:
        return
    
    col_type = str(columns['call_date']['type']).upper()
    
    # If it's already DATETIME, skip
    if 'DATETIME' in col_type:
        return
    
    with db.engine.connect() as connection:
        dates = connection.execute(text('SELECT call_date FROM notes')).scalars().all()
    from datetime import datetime

    for value in dates:
        if value is None and columns['call_date']['nullable']:
            continue
        try:
            parsed = datetime.fromisoformat(str(value))
            if parsed.tzinfo is not None:
                raise ValueError('Historical call dates must remain naive local times')
        except (TypeError, ValueError) as error:
            raise RuntimeError(
                'Unrecognized historical call_date; original note data left unchanged',
            ) from error
    create_sql = _migration_table_sql(db, 'notes')
    new_sql, count = re.subn(
        r'((?:"call_date"|call_date)\s+)DATE\b', r'\1DATETIME',
        create_sql, count=1, flags=re.IGNORECASE,
    )
    if count != 1:
        raise RuntimeError('Could not safely convert the historical note date type')
    new_sql = _replacement_table_sql(new_sql, 'notes', '_notes_datetime_new')
    expression = (
        "CASE WHEN length(call_date)=10 THEN call_date || ' 00:00:00' "
        "ELSE replace(call_date, 'T', ' ') END"
    )
    _rebuild_sqlite_table(
        db, 'notes', new_sql, '_notes_datetime_new', 'note-datetime',
        expressions={'call_date': expression},
    )
    inspector.clear_cache()
    db.session.expire_all()
    print("    Upgraded call_date to DateTime successfully")


def _migrate_milestone_tracker_fields(db, inspector):
    """
    Add milestone tracker fields to the milestones table.
    
    New columns: due_date, dollar_value, workload, monthly_usage, last_synced_at
    """
    if not _table_exists(inspector, 'milestones'):
        return
    
    tracker_columns = [
        ('due_date', 'DATETIME'),
        ('dollar_value', 'FLOAT'),
        ('workload', 'VARCHAR(200)'),
        ('monthly_usage', 'FLOAT'),
        ('last_synced_at', 'DATETIME'),
        ('on_my_team', 'BOOLEAN DEFAULT 0'),
    ]
    
    for col_name, col_def in tracker_columns:
        _add_column_if_not_exists(db, inspector, 'milestones', col_name, col_def)
    
    # Add index on due_date for efficient tracker queries
    _add_index_if_not_exists(
        db, inspector, 'milestones', 'ix_milestones_due_date', ['due_date']
    )
    _add_index_if_not_exists(
        db, inspector, 'milestones', 'ix_milestones_msx_status', ['msx_status']
    )


def _migrate_msx_tasks_due_date(db, inspector):
    """
    Add due_date column to msx_tasks table.
    
    Stores the scheduledend value from MSX (Dynamics 365 task due date).
    """
    if not _table_exists(inspector, 'msx_tasks'):
        return
    
    _add_column_if_not_exists(db, inspector, 'msx_tasks', 'due_date', 'DATETIME')


def _migrate_msx_tasks_created_on(db, inspector):
    """Add the actual MSX task creation timestamp."""
    if not _table_exists(inspector, 'msx_tasks'):
        return

    _add_column_if_not_exists(
        db, inspector, 'msx_tasks', 'msx_created_on', 'DATETIME'
    )


def _migrate_opportunities_table(db, inspector):
    """
    Create opportunities table and add opportunity_id FK to milestones.
    
    Opportunities are parent entities to milestones in MSX.
    This migration:
    1. Creates the opportunities table if it doesn't exist
    2. Adds opportunity_id FK column to milestones table
    """
    if not _table_exists(inspector, 'opportunities'):
        print("  Creating opportunities table...")
        with db.engine.connect() as conn:
            conn.execute(text("""
                CREATE TABLE opportunities (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    msx_opportunity_id VARCHAR(50) NOT NULL UNIQUE,
                    opportunity_number VARCHAR(50),
                    name VARCHAR(500) NOT NULL,
                    customer_id INTEGER REFERENCES customers(id),
                    created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
                    updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL
                )
            """))
            conn.commit()
        print("    Created opportunities table")
    
    # Add opportunity_id FK to milestones
    if _table_exists(inspector, 'milestones'):
        _add_column_if_not_exists(
            db, inspector, 'milestones', 'opportunity_id',
            'INTEGER REFERENCES opportunities(id)'
        )
        _add_index_if_not_exists(
            db, inspector, 'milestones', 'ix_milestones_opportunity_id',
            ['opportunity_id']
        )


def _migrate_msx_tasks_nullable_note(db, inspector) -> None:
    """Relax required task notes without retargeting inbound links or losing schema."""
    import re

    inspector.clear_cache()
    if not _table_exists(inspector, 'msx_tasks'):
        return
    columns = inspector.get_columns('msx_tasks')
    note_col = next((c for c in columns if c['name'] == 'note_id'), None)
    if not note_col or note_col['nullable']:
        return

    with db.engine.connect() as connection:
        create_sql = connection.execute(text(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='msx_tasks'",
        )).scalar_one()
    new_sql, relaxed = re.subn(
        r'((?:"note_id"|note_id)\s+INTEGER)\s+NOT\s+NULL',
        r'\1', create_sql, count=1, flags=re.IGNORECASE,
    )
    if relaxed != 1:
        raise RuntimeError('Could not safely relax the MSX task note constraint')
    new_sql, renamed = re.subn(
        r'^(CREATE TABLE\s+)(?:"msx_tasks"|msx_tasks)',
        r'\1"_msx_tasks_note_new"', new_sql, count=1, flags=re.IGNORECASE,
    )
    if renamed != 1:
        raise RuntimeError('Could not safely prepare the nullable-note MSX task table')
    _rebuild_sqlite_table(
        db, 'msx_tasks', new_sql, '_msx_tasks_note_new', 'task-note-nullable',
    )
    inspector.clear_cache()
    db.session.expire_all()
    print('  Made note_id nullable on msx_tasks, preserving task links and schema')


def _migrate_sync_status_table(db, inspector):
    """
    Create sync_status table if it doesn't exist.
    
    This table tracks sync start/completion times so the onboarding wizard
    can distinguish between a completed sync and an interrupted one.
    db.create_all() handles table creation for new installs;
    this migration handles existing databases.
    """
    if not _table_exists(inspector, 'sync_status'):
        with db.engine.connect() as conn:
            conn.execute(text("""
                CREATE TABLE sync_status (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    sync_type VARCHAR(50) NOT NULL UNIQUE,
                    started_at DATETIME,
                    completed_at DATETIME,
                    success BOOLEAN,
                    items_synced INTEGER,
                    details TEXT
                )
            """))
            conn.commit()
        print("  Created sync_status table")


def _migrate_opportunities_deal_team(db, inspector):
    """Add on_deal_team column to opportunities table."""
    if 'opportunities' in inspector.get_table_names():
        _add_column_if_not_exists(
            db, inspector, 'opportunities', 'on_deal_team',
            'BOOLEAN NOT NULL DEFAULT 0'
        )


def _migrate_workiq_summary_prompt(db, inspector):
    """Add workiq_summary_prompt column to user_preferences table."""
    if 'user_preferences' in inspector.get_table_names():
        _add_column_if_not_exists(
            db, inspector, 'user_preferences', 'workiq_summary_prompt',
            'TEXT'
        )


def _migrate_guided_tour_completed(db, inspector):
    """Add guided_tour_completed column to user_preferences table."""
    if 'user_preferences' in inspector.get_table_names():
        _add_column_if_not_exists(
            db, inspector, 'user_preferences', 'guided_tour_completed',
            'BOOLEAN NOT NULL DEFAULT 0'
        )


def _migrate_dismissed_update_commit(db, inspector):
    """Add full-hash storage; existing SQLite VARCHAR(7) also accepts 40 characters."""
    if 'user_preferences' in inspector.get_table_names():
        _add_column_if_not_exists(
            db, inspector, 'user_preferences', 'dismissed_update_commit',
            'VARCHAR(40)'
        )


def _migrate_commit_tracking(db, inspector):
    """Add current_commit and previous_commit columns to user_preferences.

    Used by the admin Updates card to show "what just landed" without
    relying on per-tab sessionStorage.
    """
    if 'user_preferences' in inspector.get_table_names():
        _add_column_if_not_exists(
            db, inspector, 'user_preferences', 'current_commit', 'VARCHAR(40)'
        )
        _add_column_if_not_exists(
            db, inspector, 'user_preferences', 'previous_commit', 'VARCHAR(40)'
        )


def _drop_orphan_tables(db, existing_tables):
    """Drop tables left over from old auth system and Alembic migrations."""
    orphan_tables = ['account_linking_requests', 'ai_config', 'alembic_version']
    for table in orphan_tables:
        if table in existing_tables:
            db.session.execute(text(f'DROP TABLE IF EXISTS {table}'))
            db.session.commit()
            print(f"  Dropped orphan table: {table}")


def _migrate_connect_exports_table(db, inspector):
    """Create connect_exports table for tracking Connect self-evaluation exports."""
    if 'connect_exports' not in inspector.get_table_names():
        db.session.execute(text("""
            CREATE TABLE connect_exports (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name VARCHAR(200) NOT NULL,
                start_date DATE NOT NULL,
                end_date DATE NOT NULL,
                note_count INTEGER NOT NULL DEFAULT 0,
                customer_count INTEGER NOT NULL DEFAULT 0,
                created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """))
        db.session.commit()
        print("  Created table: connect_exports")


def _migrate_workiq_connect_impact(db, inspector):
    """Add workiq_connect_impact boolean to user_preferences table."""
    if 'user_preferences' in inspector.get_table_names():
        _add_column_if_not_exists(
            db, inspector, 'user_preferences', 'workiq_connect_impact',
            'BOOLEAN NOT NULL DEFAULT 1'
        )


def _drop_colored_sellers_column(db, inspector):
    """Drop colored_sellers column from user_preferences (feature removed).
    
    SQLite doesn't support DROP COLUMN directly in older versions, but Python 3.13
    uses SQLite 3.39+ which supports it. We check if the column exists first.
    """
    if 'user_preferences' in inspector.get_table_names():
        columns = [col['name'] for col in inspector.get_columns('user_preferences')]
        if 'colored_sellers' in columns:
            db.session.execute(text(
                'ALTER TABLE user_preferences DROP COLUMN colored_sellers'
            ))
            db.session.commit()
            print("  Dropped column: user_preferences.colored_sellers")


def _migrate_connect_exports_ai_summary(db, inspector):
    """Add ai_summary TEXT column to connect_exports table."""
    if 'connect_exports' in inspector.get_table_names():
        _add_column_if_not_exists(
            db, inspector, 'connect_exports', 'ai_summary', 'TEXT'
        )


def _parse_historical_tpid(value: object) -> int | None:
    """Validate an old TPID before changing its value or SQLite storage type."""
    import re

    if value is None:
        return None
    if isinstance(value, int):
        parsed = value
    elif isinstance(value, float) and value.is_integer():
        parsed = int(value)
    elif isinstance(value, str) and re.fullmatch(r'[+-]?\d+', value.strip()):
        parsed = int(value.strip())
    else:
        raise RuntimeError('Invalid historical customer TPID; original values preserved')
    if not -(2 ** 63) <= parsed < 2 ** 63:
        raise RuntimeError('Historical customer TPID exceeds SQLite integer range')
    return parsed


def _migrate_customer_tpid_to_int(db, inspector):
    """Cast any string-typed TPIDs to integers.

    Early MSX imports stored TPIDs as strings (e.g. '2853766') because the
    API returns them that way.  The column is BigInteger, but SQLite's
    flexible typing allowed strings through.  This causes type-mismatch
    issues when doing in-memory set lookups.      Idempotent: only updates
    rows where typeof(tpid) != 'integer'.
    """
    if 'customers' not in inspector.get_table_names():
        return

    from sqlalchemy import text

    rows = db.session.execute(text(
        "SELECT COUNT(*) FROM customers WHERE typeof(tpid) != 'integer' AND tpid IS NOT NULL"
    )).scalar()

    if rows and rows > 0:
        pending = db.session.execute(text(
            "SELECT id, tpid FROM customers WHERE typeof(tpid) != 'integer' AND tpid IS NOT NULL",
        )).fetchall()
        converted = [
            {'identity': identity, 'tpid': _parse_historical_tpid(value)}
            for identity, value in pending
        ]
        column = next(item for item in inspector.get_columns('customers') if item['name'] == 'tpid')
        if any(kind in str(column['type']).upper() for kind in ('CHAR', 'TEXT', 'CLOB')):
            import re

            create_sql, count = re.subn(
                r'((?:"tpid"|tpid)\s+)(?:VARCHAR(?:\(\d+\))?|CHAR(?:\(\d+\))?|TEXT|CLOB)'
                r'(?=\s|,|\))',
                r'\1BIGINT', _migration_table_sql(db, 'customers'),
                count=1, flags=re.IGNORECASE,
            )
            if count != 1:
                raise RuntimeError('Could not safely convert the historical TPID column type')
            _rebuild_sqlite_table(
                db, 'customers', _replacement_table_sql(
                    create_sql, 'customers', '_customers_tpid_new',
                ), '_customers_tpid_new', 'customer-tpid-type',
                expressions={'tpid': '_salesbuddy_historical_tpid(tpid)'},
                sql_functions={'_salesbuddy_historical_tpid': _parse_historical_tpid},
            )
            inspector.clear_cache()
            db.session.expire_all()
            print('  Converted historical TPID column and values to integer storage')
            return
        print(f"  Migrating: casting {rows} string TPIDs to integers")
        try:
            db.session.execute(text(
                'UPDATE customers SET tpid=:tpid WHERE id=:identity',
            ), converted)
            db.session.commit()
        except Exception:
            db.session.rollback()
            raise
        print(f"    Converted {rows} TPIDs to integer type")


def _migrate_customer_tpid_unique(db, inspector):
    """Deduplicate known TPIDs transactionally, preserving every discovered inbound link."""
    if 'customers' not in inspector.get_table_names():
        return

    # Check if a unique index on tpid already exists
    indexes = inspector.get_indexes('customers')
    for idx in indexes:
        if idx.get('unique') and idx.get('column_names') == ['tpid']:
            return  # Already migrated

    # Also check unique constraints
    uniques = inspector.get_unique_constraints('customers')
    for uc in uniques:
        if uc.get('column_names') == ['tpid']:
            return  # Already migrated

    print("  Migrating: enforcing unique constraint on customers.tpid")

    from app.services.migration_backups import create_migration_backup

    db.session.commit()
    connection = db.engine.raw_connection()
    raw = connection.driver_connection
    backup_path = None
    try:
        dupes = raw.execute(
            'SELECT tpid FROM customers WHERE tpid IS NOT NULL GROUP BY tpid HAVING COUNT(*)>1',
        ).fetchall()
        if dupes:
            backup_path = create_migration_backup(raw, 'customer-tpid')
            print(f'  Customer deduplication backup: {backup_path or "isolated in-memory copy"}')
        raw.execute('BEGIN IMMEDIATE')
        tables = [row[0] for row in raw.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'",
        )] if dupes else []
        links = []
        for table in tables:
            quoted = '"' + table.replace('"', '""') + '"'
            for fk in raw.execute(f'PRAGMA foreign_key_list({quoted})'):
                if fk[2] == 'customers':
                    if fk[1] != 0 or fk[4] != 'id':
                        raise RuntimeError('Unsupported composite customer relationship')
                    column = '"' + fk[3].replace('"', '""') + '"'
                    links.append((quoted, column))
        counts = {
            table: raw.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0]
            for table, _ in links if table != '"customers"'
        }
        before_violations = set(raw.execute('PRAGMA foreign_key_check').fetchall())
        has_notes = 'notes' in tables and any(
            row[1] == 'customer_id' for row in raw.execute('PRAGMA table_info(notes)')
        )
        for (tpid,) in dupes:
            ordering = (
                '(SELECT COUNT(*) FROM notes WHERE notes.customer_id=customers.id) DESC, id'
                if has_notes else 'id'
            )
            ids = [row[0] for row in raw.execute(
                f'SELECT id FROM customers WHERE tpid=? ORDER BY {ordering}', (tpid,),
            )]
            keep = ids[0]
            for duplicate in ids[1:]:
                for table, column in links:
                    raw.execute(
                        f'UPDATE {table} SET {column}=? WHERE {column}=?', (keep, duplicate),
                    )
                raw.execute('DELETE FROM customers WHERE id=?', (duplicate,))
        for table, count in counts.items():
            if raw.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0] != count:
                raise RuntimeError('Customer deduplication changed dependent record counts')
        if set(raw.execute('PRAGMA foreign_key_check').fetchall()) - before_violations:
            raise RuntimeError('Customer deduplication introduced foreign key violations')
        raw.execute('CREATE UNIQUE INDEX IF NOT EXISTS uq_customers_tpid ON customers(tpid)')
        raw.commit()
    except Exception as error:
        raw.rollback()
        raise RuntimeError(
            f'Customer deduplication failed; rolled back. Backup: {backup_path or "memory"}',
        ) from error
    finally:
        connection.close()
    inspector.clear_cache()
    db.session.expire_all()
    print("    Created unique index: uq_customers_tpid")


def _drop_user_id_columns(db, inspector):
    """Remove obsolete ownership without rebuilding from lossy current model metadata."""
    import re

    tables_with_user_id = [
        'pods', 'solution_engineers', 'verticals', 'territories',
        'sellers', 'customers', 'topics', 'specialties', 'partners',
        'partner_contacts', 'notes', 'opportunities', 'milestones',
        'user_preferences', 'ai_query_log', 'revenue_imports',
        'revenue_config', 'connect_exports',
    ]

    for table in tables_with_user_id:
        inspector = inspect(db.engine)
        if not _table_exists(inspector, table):
            continue
        if 'user_id' not in {column['name'] for column in inspector.get_columns(table)}:
            continue
        create_sql = _migration_table_sql(db, table)
        definitions = []
        removed = 0
        identifier = r'(?:"user_id"|`user_id`|\[user_id\]|user_id)'
        for definition in _sqlite_table_definitions(create_sql):
            if re.match(rf'^{identifier}\s', definition, re.IGNORECASE):
                removed += 1
                continue
            if re.match(
                rf'^(?:CONSTRAINT\s+\S+\s+)?FOREIGN\s+KEY\s*\(\s*{identifier}\s*\)',
                definition, re.IGNORECASE,
            ):
                continue
            if re.search(r'\buser_id\b', definition, re.IGNORECASE):
                raise RuntimeError(f'Cannot safely remove {table}.user_id from a mixed constraint')
            definitions.append(definition)
        if removed != 1:
            raise RuntimeError(f'Could not safely identify {table}.user_id definition')
        replacement = f'_{table}_single_user_new'
        new_sql = (
            f'CREATE TABLE "{replacement}" (\n' + ',\n'.join(definitions)
            + ')' + create_sql[create_sql.rindex(')') + 1:]
        )
        removed_indexes = []
        for index in inspector.get_indexes(table):
            if 'user_id' in index['column_names']:
                if index['column_names'] != ['user_id'] or index['unique']:
                    raise RuntimeError(f'Cannot safely remove mixed ownership index on {table}')
                removed_indexes.append(index['name'])
        _rebuild_sqlite_table(
            db, table, new_sql, replacement, 'single-user',
            omitted_columns=('user_id',), omitted_indexes=tuple(removed_indexes),
        )
        print(f"  Dropped column: {table}.user_id")


def _migrate_msx_task_hva_column(db, inspector):
    """Repair legacy task classification after a verified, WAL-aware backup.

    Rename untouched schemas in place. Partially migrated schemas already have
    authoritative HVA values, so remove only their obsolete required column.
    """
    from app.services.migration_backups import create_migration_backup

    if 'msx_tasks' not in inspector.get_table_names():
        return

    columns = {column['name'] for column in inspector.get_columns('msx_tasks')}
    if 'is_hok' not in columns:
        if 'is_hva' not in columns:
            _add_column_if_not_exists(
                db, inspector, 'msx_tasks', 'is_hva', 'BOOLEAN NOT NULL DEFAULT 0',
            )
        return
    if db.engine.dialect.name != 'sqlite':
        raise RuntimeError('Task classification migration requires SQLite')

    db.session.commit()
    connection = db.engine.raw_connection()
    raw = connection.driver_connection
    backup_path = None
    try:
        backup_path = create_migration_backup(raw, 'task-hva')
        print(f"  Task classification backup: {backup_path or 'isolated in-memory copy'}")

        raw.execute('BEGIN IMMEDIATE')
        # Web and worker can start together; recheck after taking the write lock.
        locked_columns = {row[1] for row in raw.execute('PRAGMA table_info(msx_tasks)')}
        if 'is_hok' in locked_columns:
            if 'is_hva' in locked_columns:
                raw.execute('ALTER TABLE msx_tasks DROP COLUMN is_hok')
            else:
                raw.execute('ALTER TABLE msx_tasks RENAME COLUMN is_hok TO is_hva')
        if raw.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
            raise RuntimeError('Task classification migration failed integrity verification')
        raw.commit()
        inspector.clear_cache()
        db.session.expire_all()
        print("  Repaired MSX task classification schema, preserving task records")
    except Exception as error:
        raw.rollback()
        raise RuntimeError(
            f'Task classification migration failed; rolled back. Backup: {backup_path or "memory"}'
        ) from error
    finally:
        connection.close()


def _reconcile_msx_task_hva_flags(db, inspector):
    """Keep persisted HVA flags aligned with the current task category policy."""
    if 'msx_tasks' not in inspector.get_table_names():
        return

    from app.services.msx_api import HVA_TASK_CATEGORIES

    category_values = ', '.join(
        str(category) for category in sorted(HVA_TASK_CATEGORIES)
    )
    result = db.session.execute(text(
        "UPDATE msx_tasks "
        f"SET is_hva = CASE WHEN task_category IN ({category_values}) "
        "THEN 1 ELSE 0 END "
        f"WHERE is_hva != CASE WHEN task_category IN ({category_values}) "
        "THEN 1 ELSE 0 END"
    ))
    db.session.commit()
    if result.rowcount:
        print(f"  Reconciled HVA classification for {result.rowcount} MSX tasks")


def _migrate_customer_favicon_columns(db, inspector):
    """Add website and favicon_b64 columns to customers table for favicon support."""
    if 'customers' not in inspector.get_table_names():
        return
    _add_column_if_not_exists(db, inspector, 'customers', 'website', 'VARCHAR(500)')
    _add_column_if_not_exists(db, inspector, 'customers', 'favicon_b64', 'TEXT')


def _migrate_notes_nullable_customer(db, inspector):
    """Allow general notes without discarding any historical note columns or links."""
    _make_column_nullable(db, inspector, 'notes', 'customer_id')


def _rename_calllog_columns(db, inspector):
    """
    Rename columns from old call_log naming to new note naming.

    Uses ALTER TABLE RENAME COLUMN (requires SQLite 3.25+, Python 3.13
    ships with 3.46+). Idempotent: only renames if old column exists and
    new column does not.
    """
    renames = [
        # Association tables: call_log_id -> note_id
        ('notes_topics', 'call_log_id', 'note_id'),
        ('notes_partners', 'call_log_id', 'note_id'),
        ('notes_milestones', 'call_log_id', 'note_id'),
        # FK columns in other tables
        ('msx_tasks', 'call_log_id', 'note_id'),
        ('revenue_engagements', 'call_log_id', 'note_id'),
        # Renamed value columns
        ('connect_exports', 'call_log_count', 'note_count'),
        # Customer "notes" text column -> "overview" (avoids collision with Note relationship)
        ('customers', 'notes', 'overview'),
    ]

    for table, old_col, new_col in renames:
        if not _table_exists(inspector, table):
            continue
        if _column_exists(inspector, table, old_col) and not _column_exists(inspector, table, new_col):
            with db.engine.connect() as conn:
                conn.execute(text(
                    f"ALTER TABLE [{table}] RENAME COLUMN [{old_col}] TO [{new_col}]"
                ))
                conn.commit()
            print(f"  Renamed column '{table}.{old_col}' -> '{new_col}'")


def _rename_overview_to_account_context(db, inspector):
    """Rename customers.overview -> account_context for clarity."""
    if not _table_exists(inspector, 'customers'):
        return
    if _column_exists(inspector, 'customers', 'overview') and not _column_exists(inspector, 'customers', 'account_context'):
        with db.engine.connect() as conn:
            conn.execute(text(
                "ALTER TABLE [customers] RENAME COLUMN [overview] TO [account_context]"
            ))
            conn.commit()
        print("  Renamed column 'customers.overview' -> 'account_context'")


def _rename_partner_notes_to_overview(db, inspector):
    """Rename partners.notes -> overview to avoid conflict with notes relationship."""
    if not _table_exists(inspector, 'partners'):
        return
    if _column_exists(inspector, 'partners', 'notes') and not _column_exists(inspector, 'partners', 'overview'):
        with db.engine.connect() as conn:
            conn.execute(text(
                "ALTER TABLE [partners] RENAME COLUMN [notes] TO [overview]"
            ))
            conn.commit()
        print("  Renamed column 'partners.notes' -> 'overview'")


def _migrate_partner_favicon_columns(db, inspector):
    """Add website and favicon_b64 columns to partners table for favicon support."""
    if not _table_exists(inspector, 'partners'):
        return
    _add_column_if_not_exists(db, inspector, 'partners', 'website', 'VARCHAR(255)')
    _add_column_if_not_exists(db, inspector, 'partners', 'favicon_b64', 'TEXT')


def _seed_note_templates(db, inspector):
    """Seed built-in note templates if the table is empty."""
    if not _table_exists(inspector, 'note_templates'):
        return

    with db.engine.connect() as conn:
        count = conn.execute(text("SELECT COUNT(*) FROM note_templates")).scalar()
        if count > 0:
            return  # Already has templates

        templates = [
            (
                'Standard Call Log',
                '<h2>Attendees</h2><ul><li><br></li></ul>'
                '<h2>Discussion Points</h2><ul><li><br></li></ul>'
                '<h2>Action Items</h2><ul><li><br></li></ul>'
                '<h2>Next Steps</h2><ul><li><br></li></ul>',
            ),
            (
                'Quick Check-In',
                '<h2>Summary</h2><p><br></p>'
                '<h2>Follow-up</h2><ul><li><br></li></ul>',
            ),
            (
                'Technical Deep Dive',
                '<h2>Architecture Discussed</h2><p><br></p>'
                '<h2>Challenges</h2><ul><li><br></li></ul>'
                '<h2>Recommendations</h2><ul><li><br></li></ul>'
                '<h2>Resources Shared</h2><ul><li><br></li></ul>',
            ),
        ]

        for name, content in templates:
            conn.execute(text(
                "INSERT INTO note_templates (name, content, is_builtin, created_at, updated_at) "
                "VALUES (:name, :content, 1, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)"
            ), {"name": name, "content": content})
        conn.commit()
        print(f"  Seeded {len(templates)} built-in note templates")


def _migrate_opportunity_details_columns(db, inspector):
    """Add MSX detail columns to opportunities table (cache-on-read pattern)."""
    if not _table_exists(inspector, 'opportunities'):
        return

    columns = [
        ('statecode', 'INTEGER'),
        ('state', 'VARCHAR(50)'),
        ('status_reason', 'VARCHAR(100)'),
        ('estimated_value', 'FLOAT'),
        ('estimated_close_date', 'VARCHAR(30)'),
        ('msx_created_on', 'DATETIME'),
        ('msx_closed_on', 'DATETIME'),
        ('owner_name', 'VARCHAR(200)'),
        ('compete_threat', 'VARCHAR(100)'),
        ('customer_need', 'TEXT'),
        ('description', 'TEXT'),
        ('msx_url', 'VARCHAR(500)'),
        ('cached_comments_json', 'TEXT'),
        ('details_fetched_at', 'DATETIME'),
    ]
    for col_name, col_def in columns:
        _add_column_if_not_exists(db, inspector, 'opportunities', col_name, col_def)

    # Migration: Add FY transition columns to user_preferences
    _add_column_if_not_exists(db, inspector, 'user_preferences', 'fy_transition_active', 'BOOLEAN DEFAULT 0 NOT NULL')
    _add_column_if_not_exists(db, inspector, 'user_preferences', 'fy_transition_label', 'VARCHAR(10)')
    _add_column_if_not_exists(db, inspector, 'user_preferences', 'fy_transition_started', 'DATETIME')
    _add_column_if_not_exists(db, inspector, 'user_preferences', 'fy_sync_complete', 'BOOLEAN DEFAULT 0 NOT NULL')
    _add_column_if_not_exists(db, inspector, 'user_preferences', 'fy_last_completed', 'VARCHAR(10)')


def _migrate_csam_support(db, inspector):
    """Add customer_csams table, customers_csams M2M table, and csam_id FK to customers.

    The customer_csams table stores CSAM records from MSX. The customers_csams
    table is the M2M association showing which CSAMs MSX lists for each customer.
    The csam_id FK on customers is the user's chosen primary CSAM.
    """
    # customer_csams table (created by db.create_all() but we guard for safety)
    if not _table_exists(inspector, 'customer_csams'):
        with db.engine.connect() as conn:
            conn.execute(text("""
                CREATE TABLE customer_csams (
                    id INTEGER PRIMARY KEY,
                    name VARCHAR(200) NOT NULL,
                    alias VARCHAR(100),
                    created_at DATETIME NOT NULL DEFAULT (CURRENT_TIMESTAMP)
                )
            """))
            conn.commit()
        print("  Created table 'customer_csams'")

    # customers_csams M2M association table
    if not _table_exists(inspector, 'customers_csams'):
        with db.engine.connect() as conn:
            conn.execute(text("""
                CREATE TABLE customers_csams (
                    customer_id INTEGER NOT NULL REFERENCES customers(id),
                    csam_id INTEGER NOT NULL REFERENCES customer_csams(id),
                    PRIMARY KEY (customer_id, csam_id)
                )
            """))
            conn.commit()
        print("  Created table 'customers_csams'")

    # csam_id FK on customers
    _add_column_if_not_exists(db, inspector, 'customers', 'csam_id',
                              'INTEGER REFERENCES customer_csams(id) ON DELETE SET NULL')


def _migrate_se_territories(db, inspector):
    """Create solution_engineers_territories M2M table for DSS territory linking."""
    if not _table_exists(inspector, 'solution_engineers_territories'):
        with db.engine.connect() as conn:
            conn.execute(text("""
                CREATE TABLE solution_engineers_territories (
                    solution_engineer_id INTEGER NOT NULL REFERENCES solution_engineers(id),
                    territory_id INTEGER NOT NULL REFERENCES territories(id),
                    PRIMARY KEY (solution_engineer_id, territory_id)
                )
            """))
            conn.commit()
        print("  Created table 'solution_engineers_territories'")


def _migrate_legacy_revenue_parents(db) -> None:
    """Repair missing revenue FK parent names without changing IDs, rows or constraints."""
    import re

    legacy_parents = {
        ('customer_id', '_old_customers'): 'customers',
        ('last_import_id', '_old_revenue_imports'): 'revenue_imports',
        ('note_id', 'call_logs_backup'): 'notes',
        ('note_id', '_old_call_logs'): 'notes',
    }
    # Repair the legacy child first so analysis rebuilds can validate inbound links.
    tables = ('revenue_engagements', 'customer_revenue_data',
              'product_revenue_data', 'revenue_analyses')
    for table in tables:
        inspector = inspect(db.engine)
        existing = set(inspector.get_table_names())
        if table not in existing:
            continue
        repairs = {
            fk['referred_table']: legacy_parents[
                (fk['constrained_columns'][0], fk['referred_table'])
            ]
            for fk in inspector.get_foreign_keys(table)
            if len(fk['constrained_columns']) == 1
            and fk['referred_columns'] == ['id']
            and (fk['constrained_columns'][0], fk['referred_table']) in legacy_parents
            and fk['referred_table'] not in existing
        }
        if not repairs:
            continue
        if any(parent not in existing for parent in repairs.values()):
            raise RuntimeError(f'Cannot repair {table}: canonical revenue parent is missing')
        with db.engine.connect() as connection:
            new_sql = connection.execute(text(
                'SELECT sql FROM sqlite_master WHERE type=:kind AND name=:table',
            ), {'kind': 'table', 'table': table}).scalar_one()
        for old_parent, canonical_parent in repairs.items():
            new_sql, count = re.subn(
                rf'(\bREFERENCES\s+)(?:"{old_parent}"|{old_parent})(?=\s*\()',
                rf'\1"{canonical_parent}"', new_sql, flags=re.IGNORECASE,
            )
            if count != 1:
                raise RuntimeError(f'Could not safely repair {table} parent {old_parent}')
        replacement = f'_{table}_parents_new'
        new_sql, count = re.subn(
            rf'^(CREATE TABLE\s+)(?:"{table}"|{table})',
            rf'\1"{replacement}"', new_sql, count=1, flags=re.IGNORECASE,
        )
        if count != 1:
            raise RuntimeError(f'Could not safely prepare legacy revenue table {table}')
        _rebuild_sqlite_table(db, table, new_sql, replacement, 'revenue-parents')
        print(f"  Repaired legacy foreign-key parents for '{table}'")


def _cleanup_total_revenue_rows(db, existing_tables):
    """Remove 'Total' summary rows that were imported from spreadsheets.

    Deletes from customer_revenue_data, product_revenue_data, and revenue_analyses
    where customer_name is 'Total'. Idempotent - safe to run multiple times.
    """
    tables_to_clean = [
        'customer_revenue_data',
        'product_revenue_data',
        'revenue_analyses',
    ]
    for table in tables_to_clean:
        if table not in existing_tables:
            continue
        with db.engine.connect() as conn:
            result = conn.execute(
                text(f"DELETE FROM {table} WHERE LOWER(customer_name) = 'total'")
            )
            conn.commit()
            if result.rowcount > 0:
                print(f"  Cleaned {result.rowcount} 'Total' summary rows from {table}")


def _parse_historical_acr(value: object) -> int | None:
    """Parse a historical monthly amount without silently discarding unrecognized text."""
    import re
    from decimal import Decimal, localcontext

    if value is None:
        return None
    cleaned = re.sub(r'[$,\s]', '', str(value))
    match = re.fullmatch(r'([+-]?\d+(?:\.\d+)?)([kK]?)(?:/(?:mo|month))?', cleaned,
                         re.IGNORECASE)
    if not match:
        raise RuntimeError('Unrecognized historical estimated ACR; original values preserved')
    with localcontext() as context:
        context.prec = max(len(match[1]) + 3, context.prec)
        parsed = int(Decimal(match[1]) * (1000 if match[2] else 1))
    if not -(2 ** 63) <= parsed < 2 ** 63:
        raise RuntimeError('Historical estimated ACR exceeds SQLite integer range')
    return parsed


def _migrate_estimated_acr_to_int(db, inspector):
    """Convert amounts transactionally, preserving schema and interrupted-migration evidence."""
    import re

    inspector.clear_cache()
    if not _table_exists(inspector, 'engagements'):
        return

    # Check if column already has INTEGER affinity
    columns = {c['name']: c for c in inspector.get_columns('engagements')}
    col = columns.get('estimated_acr')
    old_column = columns.get('_estimated_acr_old')
    if not col and not old_column:
        return

    col_type = str(col['type']).upper() if col else ''
    if 'INT' in col_type and not old_column:
        return  # Already migrated
    if old_column and '_estimated_acr_original' in columns:
        raise RuntimeError('Conflicting estimated ACR recovery archives; nothing overwritten')

    source = '_estimated_acr_old' if old_column else 'estimated_acr'
    with db.engine.connect() as connection:
        rows = connection.execute(text(
            f'SELECT {"estimated_acr" if col else "NULL"}, "{source}" FROM engagements',
        )).fetchall()
    for current, original in rows:
        parsed = _parse_historical_acr(original)
        if old_column and current is not None and current != parsed:
            raise RuntimeError('Conflicting interrupted estimated ACR values; nothing overwritten')
    create_sql = _migration_table_sql(db, 'engagements')
    if not col:
        position = create_sql.index('(') + 1
        create_sql = create_sql[:position] + 'estimated_acr INTEGER,\n' + create_sql[position:]
    elif 'INT' not in col_type:
        create_sql, count = re.subn(
            r'((?:"estimated_acr"|estimated_acr)\s+)'
            r'(?:VARCHAR(?:\(\d+\))?|TEXT|FLOAT|REAL)(?=\s|,|\))',
            r'\1INTEGER', create_sql, count=1, flags=re.IGNORECASE,
        )
        if count != 1:
            raise RuntimeError('Could not safely convert the historical estimated ACR type')
    new_sql = _replacement_table_sql(create_sql, 'engagements', '_engagements_acr_new')
    expression = f'_salesbuddy_historical_acr("{source}")'
    _rebuild_sqlite_table(
        db, 'engagements', new_sql, '_engagements_acr_new', 'estimated-acr',
        expressions={'estimated_acr': expression},
        sql_functions={'_salesbuddy_historical_acr': _parse_historical_acr},
        renamed_columns=(
            {'_estimated_acr_old': '_estimated_acr_original'} if old_column else None
        ),
    )
    inspector.clear_cache()
    db.session.expire_all()
    print('  Converted estimated ACR while preserving engagement data and links')


def _migrate_engagement_contacts(db, inspector):
    """Create engagement_contacts table and migrate key_individuals text data.

    Moves existing key_individuals text into technical_problem (with separator)
    so the data is preserved. The engagement_contacts table replaces it with
    a many-to-many contact association.
    """
    # Step 1: Create the table if it doesn't exist (db.create_all handles this
    # for new installs, but existing DBs need the explicit CREATE)
    if 'engagement_contacts' not in inspector.get_table_names():
        db.session.execute(db.text('''
            CREATE TABLE engagement_contacts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                engagement_id INTEGER NOT NULL REFERENCES engagements(id),
                customer_contact_id INTEGER REFERENCES customer_contacts(id),
                partner_contact_id INTEGER REFERENCES partner_contacts(id),
                solution_engineer_id INTEGER REFERENCES solution_engineers(id),
                seller_id INTEGER REFERENCES sellers(id),
                internal_contact_id INTEGER REFERENCES internal_contacts(id),
                external_name VARCHAR(200),
                external_email VARCHAR(255),
                created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        '''))
        db.session.execute(db.text(
            'CREATE INDEX idx_engagement_contacts_engagement_id '
            'ON engagement_contacts(engagement_id)'
        ))
        db.session.commit()
        print("  Created engagement_contacts table")

    # Step 2: Migrate existing key_individuals text into technical_problem
    if not _table_exists(inspector, 'engagements'):
        return
    if not _column_exists(inspector, 'engagements', 'key_individuals'):
        return

    rows = db.session.execute(db.text(
        "SELECT id, key_individuals, technical_problem FROM engagements "
        "WHERE key_individuals IS NOT NULL AND key_individuals != ''"
    )).fetchall()

    if rows:
        migrated = 0
        for row in rows:
            eng_id, ki_text, tp_text = row
            # Append key_individuals to technical_problem with separator
            if tp_text:
                new_tp = f"{tp_text}\n\n--saved individuals--\n{ki_text}"
            else:
                new_tp = f"--saved individuals--\n{ki_text}"
            db.session.execute(db.text(
                "UPDATE engagements SET technical_problem = :tp, key_individuals = NULL "
                "WHERE id = :id"
            ), {"tp": new_tp, "id": eng_id})
            migrated += 1
        db.session.commit()
        print(f"  Migrated {migrated} key_individuals values into technical_problem")

    # Step 3: Clear ai_key_individuals (feature removed)
    if _column_exists(inspector, 'engagements', 'ai_key_individuals'):
        result = db.session.execute(db.text(
            "UPDATE engagements SET ai_key_individuals = NULL "
            "WHERE ai_key_individuals IS NOT NULL"
        ))
        if result.rowcount > 0:
            db.session.commit()
            print(f"  Cleared {result.rowcount} ai_key_individuals values")


def _rename_churn_risk_to_declining(db):
    """Rename CHURN_RISK category to DECLINING in revenue_analyses."""
    tables_cols = [
        ('revenue_analyses', 'category'),
    ]
    for table, col in tables_cols:
        result = db.session.execute(db.text(
            f"UPDATE {table} SET {col} = 'DECLINING' WHERE {col} = 'CHURN_RISK'"
        ))
        if result.rowcount > 0:
            print(f"  Renamed {result.rowcount} CHURN_RISK -> DECLINING in {table}.{col}")
    db.session.commit()


def _migrate_alignment_tables(db, inspector):
    """Create alignment_territories and alignment_selections tables.

    Backs the custom alignment sync feature: a cached territory universe for the
    picker (alignment_territories) and the user's declared territory selections
    (alignment_selections), plus an override flag on user_preferences that makes
    the account sync use the declared territories instead of msp_accountteams.
    Created by db.create_all() too, but guarded here for safety and to keep the
    schema explicit. Idempotent.
    """
    # Override flag: when on, the account sync uses the declared alignment.
    _add_column_if_not_exists(
        db, inspector, 'user_preferences', 'alignment_override_active',
        'BOOLEAN NOT NULL DEFAULT 0',
    )

    if not _table_exists(inspector, 'alignment_territories'):
        with db.engine.connect() as conn:
            conn.execute(text("""
                CREATE TABLE alignment_territories (
                    id INTEGER PRIMARY KEY,
                    msx_territory_id VARCHAR(100) NOT NULL UNIQUE,
                    name VARCHAR(200) NOT NULL,
                    atu VARCHAR(200),
                    last_probed_at DATETIME NOT NULL DEFAULT (CURRENT_TIMESTAMP)
                )
            """))
            conn.commit()
        print("  Created table 'alignment_territories'")

    if not _table_exists(inspector, 'alignment_selections'):
        with db.engine.connect() as conn:
            conn.execute(text("""
                CREATE TABLE alignment_selections (
                    id INTEGER PRIMARY KEY,
                    fy_label VARCHAR(10) NOT NULL,
                    msx_territory_id VARCHAR(100) NOT NULL,
                    territory_name VARCHAR(200) NOT NULL,
                    active BOOLEAN NOT NULL DEFAULT 1,
                    created_at DATETIME NOT NULL DEFAULT (CURRENT_TIMESTAMP),
                    updated_at DATETIME NOT NULL DEFAULT (CURRENT_TIMESTAMP),
                    CONSTRAINT uq_alignment_selection
                        UNIQUE (fy_label, msx_territory_id)
                )
            """))
            conn.commit()
        print("  Created table 'alignment_selections'")
    else:
        cols = {c['name'] for c in inspector.get_columns('alignment_selections')}
        if 'seller_msx_user_id' in cols:
            with db.engine.connect() as connection:
                duplicate = connection.execute(text(
                    'SELECT 1 FROM alignment_selections GROUP BY fy_label, msx_territory_id '
                    'HAVING COUNT(*)>1 LIMIT 1',
                )).first()
            if duplicate:
                raise RuntimeError(
                    'Conflicting historical territory selections require review; '
                    'all original selections are preserved',
                )
            for column in ('seller_msx_user_id', 'seller_name'):
                _make_column_nullable(db, inspector, 'alignment_selections', column)
            inspector.clear_cache()
            uniques = (
                inspector.get_unique_constraints('alignment_selections')
                + inspector.get_indexes('alignment_selections')
            )
            if not any(item.get('unique', True)
                       and item['column_names'] == ['fy_label', 'msx_territory_id']
                       for item in uniques):
                with db.engine.begin() as connection:
                    connection.execute(text(
                        'CREATE UNIQUE INDEX uq_alignment_territory_migration '
                        'ON alignment_selections(fy_label,msx_territory_id)',
                    ))
            print('  Preserved legacy alignment selections and optional seller metadata')


def _migrate_u2c_official_import(db, inspector):
    """Add the columns that back importing the official MSXi U2C snapshot.

    ``u2c_snapshots.source`` records where a snapshot came from ('local' for
    one derived from our synced milestones, 'msxi' for the official report
    pull).  The item columns carry the MSXi identifiers and the report's own
    view of each milestone so attainment still works for milestones that
    aren't in our local cache.  Idempotent.
    """
    if _table_exists(inspector, 'u2c_snapshots'):
        _add_column_if_not_exists(
            db, inspector, 'u2c_snapshots', 'source',
            "VARCHAR(20) NOT NULL DEFAULT 'local'",
        )

    if _table_exists(inspector, 'u2c_snapshot_items'):
        _add_column_if_not_exists(
            db, inspector, 'u2c_snapshot_items', 'opportunity_number', 'VARCHAR(50)')
        _add_column_if_not_exists(
            db, inspector, 'u2c_snapshot_items', 'owner_alias', 'VARCHAR(100)')
        _add_column_if_not_exists(
            db, inspector, 'u2c_snapshot_items', 'msxi_commitment', 'VARCHAR(50)')
        _add_column_if_not_exists(
            db, inspector, 'u2c_snapshot_items', 'msxi_status', 'VARCHAR(50)')
        _add_column_if_not_exists(
            db, inspector, 'u2c_snapshot_items', 'msxi_converted_acr', 'FLOAT')


def _migrate_u2c_version_history(db, inspector):
    """Add the columns backing the automated daily U2C refresh.

    ``msxi_version`` records which MSXi weekly "Snapshot Version" the stored
    items came from, ``content_fingerprint`` lets a refresh skip the write when
    MSXi hasn't published a new load, and ``is_final`` marks a quarter that has
    rolled over and can never change again.

    Also drops any locally-built snapshots.  Local and official snapshots aren't
    comparable numbers, and MSXi will not serve a past quarter again, so the
    local ones are removed rather than left to sit alongside official data
    pretending to be the same measurement.

    The ``u2c_snapshot_versions`` and ``u2c_snapshot_version_items`` tables are
    created by ``db.create_all()``.
    Idempotent.
    """
    if not _table_exists(inspector, 'u2c_snapshots'):
        return

    _add_column_if_not_exists(
        db, inspector, 'u2c_snapshots', 'msxi_version', 'VARCHAR(20)')
    _add_column_if_not_exists(
        db, inspector, 'u2c_snapshots', 'last_refreshed_at', 'DATETIME')
    _add_column_if_not_exists(
        db, inspector, 'u2c_snapshots', 'content_fingerprint', 'VARCHAR(64)')
    _add_column_if_not_exists(
        db, inspector, 'u2c_snapshots', 'is_final',
        'BOOLEAN NOT NULL DEFAULT 0')

    # The weekly trend needs to know which milestones were committed each week,
    # not just MSXi's converted-pipeline measure - a milestone can convert for
    # more than it started at, so that measure doesn't reconcile with the
    # report's "Committed ACR" card.
    if _table_exists(inspector, 'u2c_snapshot_versions'):
        _add_column_if_not_exists(
            db, inspector, 'u2c_snapshot_versions', 'total_committed_acr',
            'FLOAT NOT NULL DEFAULT 0')
    if _table_exists(inspector, 'u2c_snapshot_version_items'):
        _add_column_if_not_exists(
            db, inspector, 'u2c_snapshot_version_items', 'commitment',
            'VARCHAR(50)')
        _add_column_if_not_exists(
            db, inspector, 'u2c_snapshot_version_items', 'status',
            'VARCHAR(50)')

    _drop_local_u2c_snapshots(db)


def _drop_local_u2c_snapshots(db):
    """Remove locally-built U2C snapshots. One-time, idempotent."""
    from sqlalchemy import text

    rows = db.session.execute(
        text("SELECT id FROM u2c_snapshots WHERE source = 'local'")
    ).fetchall()
    if not rows:
        return

    ids = [r[0] for r in rows]
    placeholders = ','.join(str(int(i)) for i in ids)
    db.session.execute(text(
        f"DELETE FROM u2c_snapshot_items WHERE snapshot_id IN ({placeholders})"
    ))
    db.session.execute(text(
        f"DELETE FROM u2c_snapshots WHERE id IN ({placeholders})"
    ))
    db.session.commit()
    print(f"  Removed {len(ids)} locally-built U2C snapshot(s) - "
          "the official MSXi baseline replaces them")
