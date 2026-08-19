"""baseline schema

Revision ID: 32ca5d605d80
Revises: 
Create Date: 2026-08-12 15:48:12.127892
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = '32ca5d605d80'
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table('api_usage_ledger',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('occurred_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('workspace_id', sa.UUID(), nullable=False),
    sa.Column('social_account_id', sa.UUID(), nullable=True),
    sa.Column('platform', sa.Enum('facebook', 'instagram', 'threads', 'linkedin', 'x', 'youtube', 'tiktok', 'pinterest', 'reddit', name='platform', native_enum=False, length=40), nullable=False),
    sa.Column('operation', sa.String(length=80), nullable=False),
    sa.Column('units', sa.Integer(), nullable=False),
    sa.Column('monetary_cost_usd', sa.Numeric(precision=12, scale=6), nullable=False),
    sa.Column('billing_period', sa.String(length=7), nullable=False),
    sa.Column('metadata_json', postgresql.JSONB(astext_type=sa.Text()), server_default='{}', nullable=False),
    sa.PrimaryKeyConstraint('id', 'occurred_at', name=op.f('pk_api_usage_ledger'))
    )
    op.create_index('ix_api_usage_ledger_occurred_at_brin', 'api_usage_ledger', ['occurred_at'], unique=False, postgresql_using='brin')
    op.create_index('ix_api_usage_ledger_workspace_id_platform_billing_period', 'api_usage_ledger', ['workspace_id', 'platform', 'billing_period'], unique=False)
    op.create_table('users',
    sa.Column('email', sa.String(length=320), nullable=False),
    sa.Column('full_name', sa.String(length=160), nullable=False),
    sa.Column('password_hash', sa.String(length=255), nullable=False),
    sa.Column('avatar_url', sa.Text(), nullable=True),
    sa.Column('timezone', sa.String(length=64), nullable=False),
    sa.Column('is_active', sa.Boolean(), server_default='true', nullable=False),
    sa.Column('is_superuser', sa.Boolean(), server_default='false', nullable=False),
    sa.Column('last_login_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('failed_login_count', sa.Integer(), server_default='0', nullable=False),
    sa.Column('locked_until', sa.DateTime(timezone=True), nullable=True),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_users')),
    sa.UniqueConstraint('email', name=op.f('uq_users_email'))
    )
    op.create_index(op.f('ix_users_deleted_at'), 'users', ['deleted_at'], unique=False)
    op.create_index('ix_users_email_active', 'users', ['email', 'is_active'], unique=False)
    op.create_table('webhook_events',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('received_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('platform', sa.Enum('facebook', 'instagram', 'threads', 'linkedin', 'x', 'youtube', 'tiktok', 'pinterest', 'reddit', name='platform', native_enum=False, length=40), nullable=False),
    sa.Column('external_event_id', sa.String(length=200), nullable=False),
    sa.Column('topic', sa.String(length=80), nullable=False),
    sa.Column('signature_valid', sa.Boolean(), nullable=False),
    sa.Column('payload', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('processed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('process_error', sa.Text(), nullable=True),
    sa.PrimaryKeyConstraint('id', 'received_at', name=op.f('pk_webhook_events')),
    sa.UniqueConstraint('platform', 'external_event_id', name='uq_webhook_events_platform_external_event_id')
    )
    op.create_index('ix_webhook_events_received_at_brin', 'webhook_events', ['received_at'], unique=False, postgresql_using='brin')
    op.create_index('ix_webhook_events_unprocessed', 'webhook_events', ['received_at'], unique=False, postgresql_where='processed_at IS NULL')
    op.create_table('workspaces',
    sa.Column('name', sa.String(length=160), nullable=False),
    sa.Column('slug', sa.String(length=80), nullable=False),
    sa.Column('timezone', sa.String(length=64), nullable=False),
    sa.Column('brand_voice', sa.Text(), nullable=True),
    sa.Column('settings', postgresql.JSONB(astext_type=sa.Text()), server_default='{}', nullable=False),
    sa.Column('approval_required', sa.Boolean(), server_default='false', nullable=False),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_workspaces')),
    sa.UniqueConstraint('slug', name=op.f('uq_workspaces_slug'))
    )
    op.create_index(op.f('ix_workspaces_deleted_at'), 'workspaces', ['deleted_at'], unique=False)
    op.create_table('ai_generations',
    sa.Column('workspace_id', sa.UUID(), nullable=False),
    sa.Column('user_id', sa.UUID(), nullable=True),
    sa.Column('kind', sa.Enum('caption', 'rewrite', 'hashtags', 'alt_text', 'reply_draft', 'classify', 'ideas', name='ai_kind', native_enum=False, length=40), nullable=False),
    sa.Column('provider', sa.String(length=40), nullable=False),
    sa.Column('model', sa.String(length=80), nullable=False),
    sa.Column('prompt_hash', sa.String(length=64), nullable=False),
    sa.Column('input_tokens', sa.Integer(), nullable=False),
    sa.Column('output_tokens', sa.Integer(), nullable=False),
    sa.Column('cost_usd', sa.Numeric(precision=12, scale=6), nullable=False),
    sa.Column('latency_ms', sa.Integer(), nullable=True),
    sa.Column('was_cached', sa.Boolean(), nullable=False),
    sa.Column('billing_period', sa.String(length=7), nullable=False),
    sa.Column('output', postgresql.JSONB(astext_type=sa.Text()), server_default='{}', nullable=False),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_ai_generations_user_id_users'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], name=op.f('fk_ai_generations_workspace_id_workspaces'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_ai_generations'))
    )
    op.create_index('ix_ai_generations_workspace_id_billing_period', 'ai_generations', ['workspace_id', 'billing_period'], unique=False)
    op.create_index('ix_ai_generations_workspace_id_prompt_hash', 'ai_generations', ['workspace_id', 'prompt_hash'], unique=False)
    op.create_table('audit_logs',
    sa.Column('workspace_id', sa.UUID(), nullable=True),
    sa.Column('actor_id', sa.UUID(), nullable=True),
    sa.Column('actor_label', sa.String(length=160), nullable=False),
    sa.Column('action', sa.String(length=80), nullable=False),
    sa.Column('entity_type', sa.String(length=60), nullable=False),
    sa.Column('entity_id', sa.String(length=64), nullable=True),
    sa.Column('changes', postgresql.JSONB(astext_type=sa.Text()), server_default='{}', nullable=False),
    sa.Column('ip_address', sa.String(length=64), nullable=True),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['actor_id'], ['users.id'], name=op.f('fk_audit_logs_actor_id_users'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], name=op.f('fk_audit_logs_workspace_id_workspaces'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_audit_logs'))
    )
    op.create_index('ix_audit_logs_entity_type_entity_id', 'audit_logs', ['entity_type', 'entity_id'], unique=False)
    op.create_index('ix_audit_logs_workspace_id_created_at', 'audit_logs', ['workspace_id', 'created_at'], unique=False)
    op.create_table('automations',
    sa.Column('workspace_id', sa.UUID(), nullable=False),
    sa.Column('name', sa.String(length=160), nullable=False),
    sa.Column('description', sa.Text(), nullable=True),
    sa.Column('trigger', sa.Enum('comment_created', 'dm_received', 'mention_created', 'story_reply', 'follower_gained', 'post_published', 'post_failed', 'schedule', 'webhook', 'sheet_row_added', 'manual', name='automation_trigger', native_enum=False, length=40), nullable=False),
    sa.Column('platforms', sa.ARRAY(sa.String(length=30)), server_default='{}', nullable=False),
    sa.Column('social_account_ids', sa.ARRAY(sa.UUID()), server_default='{}', nullable=False),
    sa.Column('graph', postgresql.JSONB(astext_type=sa.Text()), server_default='{}', nullable=False),
    sa.Column('is_enabled', sa.Boolean(), server_default='false', nullable=False),
    sa.Column('dry_run', sa.Boolean(), server_default='true', nullable=False),
    sa.Column('version', sa.Integer(), server_default='1', nullable=False),
    sa.Column('cooldown_seconds', sa.Integer(), server_default='300', nullable=False),
    sa.Column('max_runs_per_contact_per_day', sa.Integer(), server_default='3', nullable=False),
    sa.Column('max_runs_per_day', sa.Integer(), server_default='500', nullable=False),
    sa.Column('business_hours', postgresql.JSONB(astext_type=sa.Text()), server_default='{}', nullable=False),
    sa.Column('halted_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('halted_reason', sa.Text(), nullable=True),
    sa.Column('last_run_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('run_count', sa.Integer(), server_default='0', nullable=False),
    sa.Column('created_by_id', sa.UUID(), nullable=True),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['created_by_id'], ['users.id'], name=op.f('fk_automations_created_by_id_users'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], name=op.f('fk_automations_workspace_id_workspaces'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_automations')),
    sa.UniqueConstraint('workspace_id', 'name', name='uq_automations_workspace_id_name')
    )
    op.create_index('ix_automations_trigger_enabled', 'automations', ['trigger', 'is_enabled'], unique=False, postgresql_where='is_enabled')
    op.create_table('campaigns',
    sa.Column('workspace_id', sa.UUID(), nullable=False),
    sa.Column('name', sa.String(length=160), nullable=False),
    sa.Column('description', sa.Text(), nullable=True),
    sa.Column('color_slot', sa.Integer(), nullable=False),
    sa.Column('starts_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('ends_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], name=op.f('fk_campaigns_workspace_id_workspaces'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_campaigns')),
    sa.UniqueConstraint('workspace_id', 'name', name='uq_campaigns_workspace_id_name')
    )
    op.create_table('canned_replies',
    sa.Column('workspace_id', sa.UUID(), nullable=False),
    sa.Column('shortcut', sa.String(length=60), nullable=False),
    sa.Column('title', sa.String(length=160), nullable=False),
    sa.Column('body', sa.Text(), nullable=False),
    sa.Column('usage_count', sa.Integer(), server_default='0', nullable=False),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], name=op.f('fk_canned_replies_workspace_id_workspaces'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_canned_replies')),
    sa.UniqueConstraint('workspace_id', 'shortcut', name='uq_canned_replies_workspace_id_shortcut')
    )
    op.create_table('google_connections',
    sa.Column('workspace_id', sa.UUID(), nullable=False),
    sa.Column('email', sa.String(length=320), nullable=False),
    sa.Column('access_token_encrypted', sa.Text(), nullable=True),
    sa.Column('refresh_token_encrypted', sa.Text(), nullable=False),
    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('granted_scopes', sa.ARRAY(sa.String(length=160)), server_default='{}', nullable=False),
    sa.Column('key_fingerprint', sa.String(length=16), nullable=False),
    sa.Column('connected_by_id', sa.UUID(), nullable=True),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['connected_by_id'], ['users.id'], name=op.f('fk_google_connections_connected_by_id_users'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], name=op.f('fk_google_connections_workspace_id_workspaces'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_google_connections')),
    sa.UniqueConstraint('workspace_id', name=op.f('uq_google_connections_workspace_id'))
    )
    op.create_table('invitations',
    sa.Column('workspace_id', sa.UUID(), nullable=False),
    sa.Column('email', sa.String(length=320), nullable=False),
    sa.Column('role', sa.Enum('owner', 'admin', 'editor', 'approver', 'viewer', name='workspace_role', native_enum=False, length=40), nullable=False),
    sa.Column('token_hash', sa.String(length=64), nullable=False),
    sa.Column('invited_by_id', sa.UUID(), nullable=True),
    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('accepted_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('revoked_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['invited_by_id'], ['users.id'], name=op.f('fk_invitations_invited_by_id_users'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], name=op.f('fk_invitations_workspace_id_workspaces'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_invitations')),
    sa.UniqueConstraint('token_hash', name=op.f('uq_invitations_token_hash'))
    )
    op.create_index('ix_invitations_workspace_id_email', 'invitations', ['workspace_id', 'email'], unique=False)
    op.create_table('media_folders',
    sa.Column('workspace_id', sa.UUID(), nullable=False),
    sa.Column('parent_id', sa.UUID(), nullable=True),
    sa.Column('name', sa.String(length=160), nullable=False),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['parent_id'], ['media_folders.id'], name=op.f('fk_media_folders_parent_id_media_folders'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], name=op.f('fk_media_folders_workspace_id_workspaces'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_media_folders')),
    sa.UniqueConstraint('workspace_id', 'parent_id', 'name', name='uq_media_folders_workspace_id_parent_id_name')
    )
    op.create_table('notifications',
    sa.Column('workspace_id', sa.UUID(), nullable=False),
    sa.Column('user_id', sa.UUID(), nullable=True),
    sa.Column('kind', sa.Enum('publish_failed', 'account_degraded', 'approval_requested', 'approval_decided', 'quota_warning', 'budget_warning', 'automation_halted', 'mention_received', name='notification_kind', native_enum=False, length=40), nullable=False),
    sa.Column('title', sa.String(length=200), nullable=False),
    sa.Column('body', sa.Text(), nullable=True),
    sa.Column('link', sa.String(length=400), nullable=True),
    sa.Column('severity', sa.String(length=20), nullable=False),
    sa.Column('read_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('dedupe_key', sa.String(length=160), nullable=True),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_notifications_user_id_users'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], name=op.f('fk_notifications_workspace_id_workspaces'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_notifications')),
    sa.UniqueConstraint('workspace_id', 'dedupe_key', name='uq_notifications_workspace_id_dedupe_key')
    )
    op.create_index('ix_notifications_unread', 'notifications', ['workspace_id', 'created_at'], unique=False, postgresql_where='read_at IS NULL')
    op.create_index('ix_notifications_workspace_id_user_id_created_at', 'notifications', ['workspace_id', 'user_id', 'created_at'], unique=False)
    op.create_table('schedules',
    sa.Column('workspace_id', sa.UUID(), nullable=False),
    sa.Column('name', sa.String(length=160), nullable=False),
    sa.Column('kind', sa.Enum('metrics_poll', 'sheet_sync', 'automation', 'recurring_post', name='schedule_kind', native_enum=False, length=40), nullable=False),
    sa.Column('cron_expression', sa.String(length=120), nullable=False),
    sa.Column('timezone', sa.String(length=64), nullable=False),
    sa.Column('payload', postgresql.JSONB(astext_type=sa.Text()), server_default='{}', nullable=False),
    sa.Column('is_enabled', sa.Boolean(), server_default='true', nullable=False),
    sa.Column('next_run_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('last_run_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('last_status', sa.String(length=40), nullable=True),
    sa.Column('failure_count', sa.Integer(), server_default='0', nullable=False),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], name=op.f('fk_schedules_workspace_id_workspaces'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_schedules')),
    sa.UniqueConstraint('workspace_id', 'name', name='uq_schedules_workspace_id_name')
    )
    op.create_index('ix_schedules_next_run_at', 'schedules', ['next_run_at'], unique=False, postgresql_where='is_enabled')
    op.create_table('settings',
    sa.Column('workspace_id', sa.UUID(), nullable=False),
    sa.Column('key', sa.String(length=120), nullable=False),
    sa.Column('value', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('is_secret', sa.Boolean(), server_default='false', nullable=False),
    sa.Column('secret_fingerprint', sa.String(length=16), nullable=True),
    sa.Column('updated_by_id', sa.UUID(), nullable=True),
    sa.Column('version', sa.Integer(), server_default='1', nullable=False),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['updated_by_id'], ['users.id'], name=op.f('fk_settings_updated_by_id_users'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], name=op.f('fk_settings_workspace_id_workspaces'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_settings')),
    sa.UniqueConstraint('workspace_id', 'key', name='uq_settings_workspace_id_key')
    )
    op.create_table('sheet_bindings',
    sa.Column('workspace_id', sa.UUID(), nullable=False),
    sa.Column('name', sa.String(length=160), nullable=False),
    sa.Column('spreadsheet_id', sa.String(length=120), nullable=False),
    sa.Column('sheet_name', sa.String(length=120), nullable=False),
    sa.Column('header_row', sa.Integer(), nullable=False),
    sa.Column('column_map', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('default_account_ids', postgresql.JSONB(astext_type=sa.Text()), server_default='{}', nullable=False),
    sa.Column('mode', sa.Enum('import_once', 'continuous', name='sheet_sync_mode', native_enum=False, length=40), nullable=False),
    sa.Column('last_row_synced', sa.Integer(), nullable=False),
    sa.Column('last_synced_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('last_error', sa.Text(), nullable=True),
    sa.Column('is_enabled', sa.Boolean(), server_default='true', nullable=False),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], name=op.f('fk_sheet_bindings_workspace_id_workspaces'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_sheet_bindings')),
    sa.UniqueConstraint('workspace_id', 'spreadsheet_id', 'sheet_name', name='uq_sheet_bindings_workspace_id_spreadsheet_id_sheet_name')
    )
    op.create_table('social_accounts',
    sa.Column('workspace_id', sa.UUID(), nullable=False),
    sa.Column('platform', sa.Enum('facebook', 'instagram', 'threads', 'linkedin', 'x', 'youtube', 'tiktok', 'pinterest', 'reddit', name='platform', native_enum=False, length=40), nullable=False),
    sa.Column('external_id', sa.String(length=160), nullable=False),
    sa.Column('handle', sa.String(length=160), nullable=False),
    sa.Column('display_name', sa.String(length=200), nullable=False),
    sa.Column('avatar_url', sa.Text(), nullable=True),
    sa.Column('profile_url', sa.Text(), nullable=True),
    sa.Column('granted_scopes', sa.ARRAY(sa.String(length=120)), server_default='{}', nullable=False),
    sa.Column('missing_scopes', sa.ARRAY(sa.String(length=120)), server_default='{}', nullable=False),
    sa.Column('health', sa.Enum('healthy', 'degraded', 'needs_reconnect', 'revoked', 'disabled', name='account_health', native_enum=False, length=40), server_default='healthy', nullable=False),
    sa.Column('health_detail', sa.Text(), nullable=True),
    sa.Column('is_mock', sa.Boolean(), server_default='false', nullable=False),
    sa.Column('is_enabled', sa.Boolean(), server_default='true', nullable=False),
    sa.Column('connected_by_id', sa.UUID(), nullable=True),
    sa.Column('last_validated_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('last_metrics_sync_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('last_inbox_sync_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('inbox_cursor', sa.String(length=400), nullable=True),
    sa.Column('metadata_json', postgresql.JSONB(astext_type=sa.Text()), server_default='{}', nullable=False),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['connected_by_id'], ['users.id'], name=op.f('fk_social_accounts_connected_by_id_users'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], name=op.f('fk_social_accounts_workspace_id_workspaces'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_social_accounts')),
    sa.UniqueConstraint('workspace_id', 'platform', 'external_id', name='uq_social_accounts_workspace_id_platform_external_id')
    )
    op.create_index('ix_social_accounts_health_enabled', 'social_accounts', ['health', 'is_enabled'], unique=False, postgresql_where='is_enabled')
    op.create_index('ix_social_accounts_workspace_id_platform', 'social_accounts', ['workspace_id', 'platform'], unique=False)
    op.create_table('user_sessions',
    sa.Column('user_id', sa.UUID(), nullable=False),
    sa.Column('token_hash', sa.String(length=64), nullable=False),
    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('revoked_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('last_seen_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('ip_address', sa.String(length=64), nullable=True),
    sa.Column('user_agent', sa.String(length=400), nullable=True),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_user_sessions_user_id_users'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_user_sessions')),
    sa.UniqueConstraint('token_hash', name=op.f('uq_user_sessions_token_hash'))
    )
    op.create_index('ix_user_sessions_user_id_expires_at', 'user_sessions', ['user_id', 'expires_at'], unique=False)
    op.create_table('workspace_members',
    sa.Column('workspace_id', sa.UUID(), nullable=False),
    sa.Column('user_id', sa.UUID(), nullable=False),
    sa.Column('role', sa.Enum('owner', 'admin', 'editor', 'approver', 'viewer', name='workspace_role', native_enum=False, length=40), nullable=False),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_workspace_members_user_id_users'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], name=op.f('fk_workspace_members_workspace_id_workspaces'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_workspace_members')),
    sa.UniqueConstraint('workspace_id', 'user_id', name='uq_workspace_members_workspace_id_user_id')
    )
    op.create_index('ix_workspace_members_user_id_workspace_id', 'workspace_members', ['user_id', 'workspace_id'], unique=False)
    op.create_table('account_metric_snapshots',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('captured_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('social_account_id', sa.UUID(), nullable=False),
    sa.Column('workspace_id', sa.UUID(), nullable=False),
    sa.Column('platform', sa.Enum('facebook', 'instagram', 'threads', 'linkedin', 'x', 'youtube', 'tiktok', 'pinterest', 'reddit', name='platform', native_enum=False, length=40), nullable=False),
    sa.Column('followers', sa.BigInteger(), nullable=False),
    sa.Column('following', sa.BigInteger(), nullable=False),
    sa.Column('profile_views', sa.BigInteger(), nullable=False),
    sa.Column('impressions', sa.BigInteger(), nullable=False),
    sa.Column('reach', sa.BigInteger(), nullable=False),
    sa.Column('raw', postgresql.JSONB(astext_type=sa.Text()), server_default='{}', nullable=False),
    sa.ForeignKeyConstraint(['social_account_id'], ['social_accounts.id'], name=op.f('fk_account_metric_snapshots_social_account_id_social_accounts'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', 'captured_at', name=op.f('pk_account_metric_snapshots')),
    sa.UniqueConstraint('social_account_id', 'captured_at', name='uq_account_metric_snapshots_social_account_id_captured_at')
    )
    op.create_index('ix_account_metric_snapshots_captured_at_brin', 'account_metric_snapshots', ['captured_at'], unique=False, postgresql_using='brin')
    op.create_table('automation_cooldowns',
    sa.Column('automation_id', sa.UUID(), nullable=False),
    sa.Column('platform', sa.Enum('facebook', 'instagram', 'threads', 'linkedin', 'x', 'youtube', 'tiktok', 'pinterest', 'reddit', name='platform', native_enum=False, length=40), nullable=False),
    sa.Column('contact_external_id', sa.String(length=200), nullable=False),
    sa.Column('last_run_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('runs_today', sa.Integer(), nullable=False),
    sa.Column('day', sa.String(length=10), nullable=False),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['automation_id'], ['automations.id'], name=op.f('fk_automation_cooldowns_automation_id_automations'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_automation_cooldowns')),
    sa.UniqueConstraint('automation_id', 'contact_external_id', name='uq_automation_cooldowns_automation_id_contact_external_id')
    )
    op.create_table('media_assets',
    sa.Column('workspace_id', sa.UUID(), nullable=False),
    sa.Column('folder_id', sa.UUID(), nullable=True),
    sa.Column('source', sa.Enum('upload', 'drive', 'url', 'generated', name='media_source', native_enum=False, length=40), nullable=False),
    sa.Column('kind', sa.Enum('image', 'video', 'document', name='media_kind', native_enum=False, length=40), nullable=False),
    sa.Column('filename', sa.String(length=320), nullable=False),
    sa.Column('storage_key', sa.String(length=400), nullable=False),
    sa.Column('mime_type', sa.String(length=120), nullable=False),
    sa.Column('byte_size', sa.BigInteger(), nullable=False),
    sa.Column('checksum_sha256', sa.String(length=64), nullable=False),
    sa.Column('width', sa.Integer(), nullable=True),
    sa.Column('height', sa.Integer(), nullable=True),
    sa.Column('duration_ms', sa.Integer(), nullable=True),
    sa.Column('aspect_ratio', sa.Numeric(precision=8, scale=4), nullable=True),
    sa.Column('video_codec', sa.String(length=40), nullable=True),
    sa.Column('audio_codec', sa.String(length=40), nullable=True),
    sa.Column('frame_rate', sa.Numeric(precision=6, scale=2), nullable=True),
    sa.Column('alt_text', sa.Text(), nullable=True),
    sa.Column('tags', sa.ARRAY(sa.String(length=60)), server_default='{}', nullable=False),
    sa.Column('drive_file_id', sa.String(length=200), nullable=True),
    sa.Column('public_url', sa.Text(), nullable=True),
    sa.Column('public_url_expires_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('usage_count', sa.Integer(), server_default='0', nullable=False),
    sa.Column('uploaded_by_id', sa.UUID(), nullable=True),
    sa.Column('probe_json', postgresql.JSONB(astext_type=sa.Text()), server_default='{}', nullable=False),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['folder_id'], ['media_folders.id'], name=op.f('fk_media_assets_folder_id_media_folders'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['uploaded_by_id'], ['users.id'], name=op.f('fk_media_assets_uploaded_by_id_users'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], name=op.f('fk_media_assets_workspace_id_workspaces'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_media_assets')),
    sa.UniqueConstraint('workspace_id', 'checksum_sha256', name='uq_media_assets_workspace_id_checksum_sha256')
    )
    op.create_index(op.f('ix_media_assets_deleted_at'), 'media_assets', ['deleted_at'], unique=False)
    op.create_index('ix_media_assets_drive_file_id', 'media_assets', ['drive_file_id'], unique=False, postgresql_where='drive_file_id IS NOT NULL')
    op.create_index('ix_media_assets_workspace_id_created_at', 'media_assets', ['workspace_id', 'created_at'], unique=False, postgresql_where='deleted_at IS NULL')
    op.create_index('ix_media_assets_workspace_id_kind', 'media_assets', ['workspace_id', 'kind'], unique=False)
    op.create_table('metric_rollups_daily',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('workspace_id', sa.UUID(), nullable=False),
    sa.Column('social_account_id', sa.UUID(), nullable=False),
    sa.Column('platform', sa.Enum('facebook', 'instagram', 'threads', 'linkedin', 'x', 'youtube', 'tiktok', 'pinterest', 'reddit', name='platform', native_enum=False, length=40), nullable=False),
    sa.Column('day', sa.Date(), nullable=False),
    sa.Column('posts_published', sa.Integer(), nullable=False),
    sa.Column('posts_failed', sa.Integer(), nullable=False),
    sa.Column('impressions', sa.BigInteger(), nullable=False),
    sa.Column('reach', sa.BigInteger(), nullable=False),
    sa.Column('likes', sa.BigInteger(), nullable=False),
    sa.Column('comments', sa.BigInteger(), nullable=False),
    sa.Column('shares', sa.BigInteger(), nullable=False),
    sa.Column('saves', sa.BigInteger(), nullable=False),
    sa.Column('clicks', sa.BigInteger(), nullable=False),
    sa.Column('video_views', sa.BigInteger(), nullable=False),
    sa.Column('followers', sa.BigInteger(), nullable=False),
    sa.Column('follower_delta', sa.BigInteger(), nullable=False),
    sa.Column('engagement_rate', sa.Numeric(precision=9, scale=6), nullable=False),
    sa.Column('refreshed_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['social_account_id'], ['social_accounts.id'], name=op.f('fk_metric_rollups_daily_social_account_id_social_accounts'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_metric_rollups_daily')),
    sa.UniqueConstraint('social_account_id', 'day', name='uq_metric_rollups_daily_social_account_id_day')
    )
    op.create_index('ix_metric_rollups_daily_workspace_id_day', 'metric_rollups_daily', ['workspace_id', 'day'], unique=False)
    op.create_index('ix_metric_rollups_daily_workspace_id_platform_day', 'metric_rollups_daily', ['workspace_id', 'platform', 'day'], unique=False)
    op.create_table('oauth_tokens',
    sa.Column('social_account_id', sa.UUID(), nullable=False),
    sa.Column('access_token_encrypted', sa.Text(), nullable=False),
    sa.Column('refresh_token_encrypted', sa.Text(), nullable=True),
    sa.Column('token_type', sa.String(length=40), nullable=False),
    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('refresh_expires_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('last_refreshed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('refresh_failures', sa.Integer(), server_default='0', nullable=False),
    sa.Column('key_fingerprint', sa.String(length=16), nullable=False),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['social_account_id'], ['social_accounts.id'], name=op.f('fk_oauth_tokens_social_account_id_social_accounts'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_oauth_tokens')),
    sa.UniqueConstraint('social_account_id', name=op.f('uq_oauth_tokens_social_account_id'))
    )
    op.create_index('ix_oauth_tokens_expires_at', 'oauth_tokens', ['expires_at'], unique=False, postgresql_where='expires_at IS NOT NULL')
    op.create_table('platform_targets',
    sa.Column('social_account_id', sa.UUID(), nullable=False),
    sa.Column('kind', sa.String(length=40), nullable=False),
    sa.Column('external_id', sa.String(length=200), nullable=False),
    sa.Column('name', sa.String(length=240), nullable=False),
    sa.Column('is_default', sa.Boolean(), server_default='false', nullable=False),
    sa.Column('metadata_json', postgresql.JSONB(astext_type=sa.Text()), server_default='{}', nullable=False),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['social_account_id'], ['social_accounts.id'], name=op.f('fk_platform_targets_social_account_id_social_accounts'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_platform_targets')),
    sa.UniqueConstraint('social_account_id', 'kind', 'external_id', name='uq_platform_targets_social_account_id_kind_external_id')
    )
    op.create_table('posts',
    sa.Column('workspace_id', sa.UUID(), nullable=False),
    sa.Column('campaign_id', sa.UUID(), nullable=True),
    sa.Column('title', sa.String(length=240), nullable=False),
    sa.Column('master_body', sa.Text(), nullable=False),
    sa.Column('status', sa.Enum('draft', 'in_review', 'changes_requested', 'approved', 'scheduled', 'publishing', 'published', 'partially_failed', 'failed', 'cancelled', name='post_status', native_enum=False, length=40), server_default='draft', nullable=False),
    sa.Column('timezone', sa.String(length=64), nullable=False),
    sa.Column('scheduled_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('published_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('tags', sa.ARRAY(sa.String(length=60)), server_default='{}', nullable=False),
    sa.Column('created_by_id', sa.UUID(), nullable=True),
    sa.Column('approved_by_id', sa.UUID(), nullable=True),
    sa.Column('approved_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('source', sa.String(length=40), nullable=False),
    sa.Column('source_ref', sa.String(length=200), nullable=True),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('version', sa.Integer(), server_default='1', nullable=False),
    sa.ForeignKeyConstraint(['approved_by_id'], ['users.id'], name=op.f('fk_posts_approved_by_id_users'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['campaign_id'], ['campaigns.id'], name=op.f('fk_posts_campaign_id_campaigns'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['created_by_id'], ['users.id'], name=op.f('fk_posts_created_by_id_users'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], name=op.f('fk_posts_workspace_id_workspaces'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_posts'))
    )
    op.create_index('ix_posts_campaign_id', 'posts', ['campaign_id'], unique=False, postgresql_where='campaign_id IS NOT NULL')
    op.create_index(op.f('ix_posts_deleted_at'), 'posts', ['deleted_at'], unique=False)
    op.create_index('ix_posts_workspace_id_created_at_id', 'posts', ['workspace_id', 'created_at', 'id'], unique=False, postgresql_where='deleted_at IS NULL')
    op.create_index('ix_posts_workspace_id_status_scheduled_at', 'posts', ['workspace_id', 'status', 'scheduled_at'], unique=False, postgresql_where='deleted_at IS NULL')
    op.create_table('queue_slots',
    sa.Column('workspace_id', sa.UUID(), nullable=False),
    sa.Column('social_account_id', sa.UUID(), nullable=False),
    sa.Column('weekday', sa.Integer(), nullable=False),
    sa.Column('minute_of_day', sa.Integer(), nullable=False),
    sa.Column('is_enabled', sa.Boolean(), server_default='true', nullable=False),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['social_account_id'], ['social_accounts.id'], name=op.f('fk_queue_slots_social_account_id_social_accounts'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], name=op.f('fk_queue_slots_workspace_id_workspaces'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_queue_slots')),
    sa.UniqueConstraint('social_account_id', 'weekday', 'minute_of_day', name='uq_queue_slots_social_account_id_weekday_minute_of_day')
    )
    op.create_table('rate_limit_state',
    sa.Column('social_account_id', sa.UUID(), nullable=False),
    sa.Column('bucket', sa.String(length=60), nullable=False),
    sa.Column('used', sa.BigInteger(), nullable=False),
    sa.Column('quota', sa.BigInteger(), nullable=True),
    sa.Column('window_resets_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('observed_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('detail', postgresql.JSONB(astext_type=sa.Text()), server_default='{}', nullable=False),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['social_account_id'], ['social_accounts.id'], name=op.f('fk_rate_limit_state_social_account_id_social_accounts'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_rate_limit_state')),
    sa.UniqueConstraint('social_account_id', 'bucket', name='uq_rate_limit_state_social_account_id_bucket')
    )
    op.create_table('approvals',
    sa.Column('post_id', sa.UUID(), nullable=False),
    sa.Column('actor_id', sa.UUID(), nullable=True),
    sa.Column('action', sa.Enum('submitted', 'approved', 'rejected', 'changes_requested', 'comment', name='approval_action', native_enum=False, length=40), nullable=False),
    sa.Column('comment', sa.Text(), nullable=True),
    sa.Column('post_version', sa.Integer(), nullable=True),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['actor_id'], ['users.id'], name=op.f('fk_approvals_actor_id_users'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['post_id'], ['posts.id'], name=op.f('fk_approvals_post_id_posts'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_approvals'))
    )
    op.create_index('ix_approvals_post_id_created_at', 'approvals', ['post_id', 'created_at'], unique=False)
    op.create_table('post_targets',
    sa.Column('post_id', sa.UUID(), nullable=False),
    sa.Column('workspace_id', sa.UUID(), nullable=False),
    sa.Column('social_account_id', sa.UUID(), nullable=False),
    sa.Column('platform', sa.Enum('facebook', 'instagram', 'threads', 'linkedin', 'x', 'youtube', 'tiktok', 'pinterest', 'reddit', name='platform', native_enum=False, length=40), nullable=False),
    sa.Column('platform_target_id', sa.UUID(), nullable=True),
    sa.Column('body', sa.Text(), nullable=False),
    sa.Column('body_is_overridden', sa.Boolean(), server_default='false', nullable=False),
    sa.Column('variant', sa.String(length=40), nullable=True),
    sa.Column('platform_options', postgresql.JSONB(astext_type=sa.Text()), server_default='{}', nullable=False),
    sa.Column('status', sa.Enum('draft', 'scheduled', 'publishing', 'published', 'failed', 'deferred', 'cancelled', name='target_status', native_enum=False, length=40), server_default='draft', nullable=False),
    sa.Column('scheduled_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('published_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('external_post_id', sa.String(length=200), nullable=True),
    sa.Column('permalink', sa.Text(), nullable=True),
    sa.Column('idempotency_key', sa.UUID(), nullable=False),
    sa.Column('attempt_count', sa.Integer(), server_default='0', nullable=False),
    sa.Column('next_attempt_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('last_error_class', sa.Enum('auth_expired', 'rate_limited', 'quota_exhausted', 'validation_failed', 'media_processing', 'transient', 'duplicate_content', 'permission_denied', 'unknown', name='error_class', native_enum=False, length=40), nullable=True),
    sa.Column('last_error_message', sa.Text(), nullable=True),
    sa.Column('defer_reason', sa.Text(), nullable=True),
    sa.Column('claimed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('claim_id', sa.UUID(), nullable=True),
    sa.Column('preflight_json', postgresql.JSONB(astext_type=sa.Text()), server_default='{}', nullable=False),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['platform_target_id'], ['platform_targets.id'], name=op.f('fk_post_targets_platform_target_id_platform_targets'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['post_id'], ['posts.id'], name=op.f('fk_post_targets_post_id_posts'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['social_account_id'], ['social_accounts.id'], name=op.f('fk_post_targets_social_account_id_social_accounts'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], name=op.f('fk_post_targets_workspace_id_workspaces'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_post_targets')),
    sa.UniqueConstraint('idempotency_key', name=op.f('uq_post_targets_idempotency_key')),
    sa.UniqueConstraint('social_account_id', 'external_post_id', name='uq_post_targets_social_account_id_external_post_id')
    )
    op.create_index('ix_post_targets_due', 'post_targets', ['status', 'scheduled_at'], unique=False, postgresql_where="status = 'scheduled'")
    op.create_index('ix_post_targets_lease', 'post_targets', ['status', 'claimed_at'], unique=False, postgresql_where="status = 'publishing'")
    op.create_index('ix_post_targets_post_id', 'post_targets', ['post_id'], unique=False)
    op.create_index('ix_post_targets_social_account_id_status', 'post_targets', ['social_account_id', 'status'], unique=False)
    op.create_index('ix_post_targets_workspace_id_platform_published_at', 'post_targets', ['workspace_id', 'platform', 'published_at'], unique=False)
    op.create_table('post_versions',
    sa.Column('post_id', sa.UUID(), nullable=False),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('snapshot', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('author_id', sa.UUID(), nullable=True),
    sa.Column('summary', sa.String(length=240), nullable=True),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['author_id'], ['users.id'], name=op.f('fk_post_versions_author_id_users'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['post_id'], ['posts.id'], name=op.f('fk_post_versions_post_id_posts'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_post_versions')),
    sa.UniqueConstraint('post_id', 'version', name='uq_post_versions_post_id_version')
    )
    op.create_table('conversations',
    sa.Column('workspace_id', sa.UUID(), nullable=False),
    sa.Column('social_account_id', sa.UUID(), nullable=False),
    sa.Column('platform', sa.Enum('facebook', 'instagram', 'threads', 'linkedin', 'x', 'youtube', 'tiktok', 'pinterest', 'reddit', name='platform', native_enum=False, length=40), nullable=False),
    sa.Column('kind', sa.Enum('comment', 'dm', 'mention', 'story_reply', 'review', name='conversation_kind', native_enum=False, length=40), nullable=False),
    sa.Column('external_thread_id', sa.String(length=200), nullable=False),
    sa.Column('post_target_id', sa.UUID(), nullable=True),
    sa.Column('participant_external_id', sa.String(length=200), nullable=False),
    sa.Column('participant_handle', sa.String(length=200), nullable=True),
    sa.Column('participant_name', sa.String(length=240), nullable=True),
    sa.Column('participant_avatar_url', sa.Text(), nullable=True),
    sa.Column('status', sa.Enum('open', 'snoozed', 'closed', 'spam', name='conversation_status', native_enum=False, length=40), server_default='open', nullable=False),
    sa.Column('sentiment', sa.Enum('positive', 'neutral', 'negative', 'unknown', name='sentiment', native_enum=False, length=40), server_default='unknown', nullable=False),
    sa.Column('intent', sa.String(length=60), nullable=True),
    sa.Column('tags', sa.ARRAY(sa.String(length=60)), server_default='{}', nullable=False),
    sa.Column('assigned_to_id', sa.UUID(), nullable=True),
    sa.Column('window_expires_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('snoozed_until', sa.DateTime(timezone=True), nullable=True),
    sa.Column('last_message_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('last_inbound_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('first_response_seconds', sa.Integer(), nullable=True),
    sa.Column('unread_count', sa.Integer(), server_default='0', nullable=False),
    sa.Column('automated_message_count', sa.Integer(), server_default='0', nullable=False),
    sa.Column('private_reply_sent', sa.Boolean(), server_default='false', nullable=False),
    sa.Column('metadata_json', postgresql.JSONB(astext_type=sa.Text()), server_default='{}', nullable=False),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['assigned_to_id'], ['users.id'], name=op.f('fk_conversations_assigned_to_id_users'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['post_target_id'], ['post_targets.id'], name=op.f('fk_conversations_post_target_id_post_targets'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['social_account_id'], ['social_accounts.id'], name=op.f('fk_conversations_social_account_id_social_accounts'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], name=op.f('fk_conversations_workspace_id_workspaces'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_conversations')),
    sa.UniqueConstraint('social_account_id', 'kind', 'external_thread_id', name='uq_conversations_social_account_id_kind_external_thread_id')
    )
    op.create_index('ix_conversations_assigned_to_id', 'conversations', ['assigned_to_id'], unique=False, postgresql_where='assigned_to_id IS NOT NULL')
    op.create_index('ix_conversations_post_target_id', 'conversations', ['post_target_id'], unique=False, postgresql_where='post_target_id IS NOT NULL')
    op.create_index('ix_conversations_window_expires_at', 'conversations', ['window_expires_at'], unique=False, postgresql_where='window_expires_at IS NOT NULL')
    op.create_index('ix_conversations_workspace_id_status_last_message_at', 'conversations', ['workspace_id', 'status', 'last_message_at'], unique=False)
    op.create_table('metric_snapshots',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('captured_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('post_target_id', sa.UUID(), nullable=False),
    sa.Column('workspace_id', sa.UUID(), nullable=False),
    sa.Column('social_account_id', sa.UUID(), nullable=False),
    sa.Column('platform', sa.Enum('facebook', 'instagram', 'threads', 'linkedin', 'x', 'youtube', 'tiktok', 'pinterest', 'reddit', name='platform', native_enum=False, length=40), nullable=False),
    sa.Column('impressions', sa.BigInteger(), nullable=False),
    sa.Column('reach', sa.BigInteger(), nullable=False),
    sa.Column('likes', sa.BigInteger(), nullable=False),
    sa.Column('comments', sa.BigInteger(), nullable=False),
    sa.Column('shares', sa.BigInteger(), nullable=False),
    sa.Column('saves', sa.BigInteger(), nullable=False),
    sa.Column('clicks', sa.BigInteger(), nullable=False),
    sa.Column('video_views', sa.BigInteger(), nullable=False),
    sa.Column('watch_time_ms', sa.BigInteger(), nullable=False),
    sa.Column('engagement_rate', sa.Numeric(precision=9, scale=6), nullable=False),
    sa.Column('hours_since_publish', sa.Integer(), nullable=False),
    sa.Column('raw', postgresql.JSONB(astext_type=sa.Text()), server_default='{}', nullable=False),
    sa.ForeignKeyConstraint(['post_target_id'], ['post_targets.id'], name=op.f('fk_metric_snapshots_post_target_id_post_targets'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', 'captured_at', name=op.f('pk_metric_snapshots')),
    sa.UniqueConstraint('post_target_id', 'captured_at', name='uq_metric_snapshots_post_target_id_captured_at')
    )
    op.create_index('ix_metric_snapshots_captured_at_brin', 'metric_snapshots', ['captured_at'], unique=False, postgresql_using='brin')
    op.create_index('ix_metric_snapshots_post_target_id_captured_at', 'metric_snapshots', ['post_target_id', 'captured_at'], unique=False)
    op.create_index('ix_metric_snapshots_workspace_id_platform_captured_at', 'metric_snapshots', ['workspace_id', 'platform', 'captured_at'], unique=False)
    op.create_table('post_media',
    sa.Column('post_target_id', sa.UUID(), nullable=False),
    sa.Column('media_asset_id', sa.UUID(), nullable=False),
    sa.Column('position', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['media_asset_id'], ['media_assets.id'], name=op.f('fk_post_media_media_asset_id_media_assets'), ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['post_target_id'], ['post_targets.id'], name=op.f('fk_post_media_post_target_id_post_targets'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('post_target_id', 'media_asset_id', name=op.f('pk_post_media'))
    )
    op.create_index('ix_post_media_post_target_id_position', 'post_media', ['post_target_id', 'position'], unique=False)
    op.create_table('publish_attempts',
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('post_target_id', sa.UUID(), nullable=False),
    sa.Column('workspace_id', sa.UUID(), nullable=False),
    sa.Column('platform', sa.Enum('facebook', 'instagram', 'threads', 'linkedin', 'x', 'youtube', 'tiktok', 'pinterest', 'reddit', name='platform', native_enum=False, length=40), nullable=False),
    sa.Column('attempt_no', sa.Integer(), nullable=False),
    sa.Column('step', sa.String(length=60), nullable=False),
    sa.Column('succeeded', sa.Boolean(), nullable=False),
    sa.Column('http_status', sa.Integer(), nullable=True),
    sa.Column('error_class', sa.Enum('auth_expired', 'rate_limited', 'quota_exhausted', 'validation_failed', 'media_processing', 'transient', 'duplicate_content', 'permission_denied', 'unknown', name='error_class', native_enum=False, length=40), nullable=True),
    sa.Column('error_code', sa.String(length=80), nullable=True),
    sa.Column('error_message', sa.Text(), nullable=True),
    sa.Column('latency_ms', sa.Integer(), nullable=True),
    sa.Column('request_snapshot', postgresql.JSONB(astext_type=sa.Text()), server_default='{}', nullable=False),
    sa.Column('response_snapshot', postgresql.JSONB(astext_type=sa.Text()), server_default='{}', nullable=False),
    sa.Column('retry_after_seconds', sa.Integer(), nullable=True),
    sa.ForeignKeyConstraint(['post_target_id'], ['post_targets.id'], name=op.f('fk_publish_attempts_post_target_id_post_targets'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', 'created_at', name=op.f('pk_publish_attempts'))
    )
    op.create_index('ix_publish_attempts_created_at_brin', 'publish_attempts', ['created_at'], unique=False, postgresql_using='brin')
    op.create_index('ix_publish_attempts_post_target_id_created_at', 'publish_attempts', ['post_target_id', 'created_at'], unique=False)
    op.create_index('ix_publish_attempts_workspace_id_error_class', 'publish_attempts', ['workspace_id', 'error_class'], unique=False, postgresql_where='error_class IS NOT NULL')
    op.create_table('automation_runs',
    sa.Column('automation_id', sa.UUID(), nullable=False),
    sa.Column('workspace_id', sa.UUID(), nullable=False),
    sa.Column('automation_version', sa.Integer(), nullable=False),
    sa.Column('conversation_id', sa.UUID(), nullable=True),
    sa.Column('contact_external_id', sa.String(length=200), nullable=True),
    sa.Column('status', sa.Enum('running', 'completed', 'failed', 'halted', 'skipped', name='automation_run_status', native_enum=False, length=40), nullable=False),
    sa.Column('was_dry_run', sa.Boolean(), nullable=False),
    sa.Column('trigger_payload', postgresql.JSONB(astext_type=sa.Text()), server_default='{}', nullable=False),
    sa.Column('node_trace', postgresql.JSONB(astext_type=sa.Text()), server_default='[]', nullable=False),
    sa.Column('halt_reason', sa.Text(), nullable=True),
    sa.Column('started_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('duration_ms', sa.Integer(), nullable=True),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['automation_id'], ['automations.id'], name=op.f('fk_automation_runs_automation_id_automations'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['conversation_id'], ['conversations.id'], name=op.f('fk_automation_runs_conversation_id_conversations'), ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_automation_runs'))
    )
    op.create_index('ix_automation_runs_automation_id_created_at', 'automation_runs', ['automation_id', 'created_at'], unique=False)
    op.create_index('ix_automation_runs_contact_external_id_created_at', 'automation_runs', ['contact_external_id', 'created_at'], unique=False, postgresql_where='contact_external_id IS NOT NULL')
    op.create_index('ix_automation_runs_workspace_id_status', 'automation_runs', ['workspace_id', 'status'], unique=False)
    op.create_table('private_reply_ledger',
    sa.Column('workspace_id', sa.UUID(), nullable=False),
    sa.Column('platform', sa.Enum('facebook', 'instagram', 'threads', 'linkedin', 'x', 'youtube', 'tiktok', 'pinterest', 'reddit', name='platform', native_enum=False, length=40), nullable=False),
    sa.Column('comment_external_id', sa.String(length=200), nullable=False),
    sa.Column('conversation_id', sa.UUID(), nullable=True),
    sa.Column('succeeded', sa.Boolean(), nullable=False),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['conversation_id'], ['conversations.id'], name=op.f('fk_private_reply_ledger_conversation_id_conversations'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['workspace_id'], ['workspaces.id'], name=op.f('fk_private_reply_ledger_workspace_id_workspaces'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_private_reply_ledger')),
    sa.UniqueConstraint('platform', 'comment_external_id', name='uq_private_reply_ledger_platform_comment_external_id')
    )
    op.create_table('messages',
    sa.Column('conversation_id', sa.UUID(), nullable=False),
    sa.Column('workspace_id', sa.UUID(), nullable=False),
    sa.Column('external_id', sa.String(length=200), nullable=True),
    sa.Column('direction', sa.Enum('inbound', 'outbound', name='message_direction', native_enum=False, length=40), nullable=False),
    sa.Column('sent_by', sa.Enum('human', 'automation', 'ai', 'contact', name='sent_by', native_enum=False, length=40), nullable=False),
    sa.Column('author_id', sa.UUID(), nullable=True),
    sa.Column('automation_run_id', sa.UUID(), nullable=True),
    sa.Column('body', sa.Text(), nullable=False),
    sa.Column('media_urls', sa.ARRAY(sa.Text()), server_default='{}', nullable=False),
    sa.Column('sent_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('delivery_status', sa.String(length=40), nullable=False),
    sa.Column('is_draft', sa.Boolean(), server_default='false', nullable=False),
    sa.Column('draft_reason', sa.String(length=160), nullable=True),
    sa.Column('metadata_json', postgresql.JSONB(astext_type=sa.Text()), server_default='{}', nullable=False),
    sa.Column('id', sa.UUID(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
    sa.ForeignKeyConstraint(['author_id'], ['users.id'], name=op.f('fk_messages_author_id_users'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['automation_run_id'], ['automation_runs.id'], name=op.f('fk_messages_automation_run_id_automation_runs'), ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['conversation_id'], ['conversations.id'], name=op.f('fk_messages_conversation_id_conversations'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_messages')),
    sa.UniqueConstraint('conversation_id', 'external_id', name='uq_messages_conversation_id_external_id')
    )
    op.create_index('ix_messages_conversation_id_sent_at', 'messages', ['conversation_id', 'sent_at'], unique=False)
    op.create_index('ix_messages_workspace_id_sent_by_sent_at', 'messages', ['workspace_id', 'sent_by', 'sent_at'], unique=False)


def downgrade() -> None:
    op.drop_index('ix_messages_workspace_id_sent_by_sent_at', table_name='messages')
    op.drop_index('ix_messages_conversation_id_sent_at', table_name='messages')
    op.drop_table('messages')
    op.drop_table('private_reply_ledger')
    op.drop_index('ix_automation_runs_workspace_id_status', table_name='automation_runs')
    op.drop_index('ix_automation_runs_contact_external_id_created_at', table_name='automation_runs', postgresql_where='contact_external_id IS NOT NULL')
    op.drop_index('ix_automation_runs_automation_id_created_at', table_name='automation_runs')
    op.drop_table('automation_runs')
    op.drop_index('ix_publish_attempts_workspace_id_error_class', table_name='publish_attempts', postgresql_where='error_class IS NOT NULL')
    op.drop_index('ix_publish_attempts_post_target_id_created_at', table_name='publish_attempts')
    op.drop_index('ix_publish_attempts_created_at_brin', table_name='publish_attempts', postgresql_using='brin')
    op.drop_table('publish_attempts')
    op.drop_index('ix_post_media_post_target_id_position', table_name='post_media')
    op.drop_table('post_media')
    op.drop_index('ix_metric_snapshots_workspace_id_platform_captured_at', table_name='metric_snapshots')
    op.drop_index('ix_metric_snapshots_post_target_id_captured_at', table_name='metric_snapshots')
    op.drop_index('ix_metric_snapshots_captured_at_brin', table_name='metric_snapshots', postgresql_using='brin')
    op.drop_table('metric_snapshots')
    op.drop_index('ix_conversations_workspace_id_status_last_message_at', table_name='conversations')
    op.drop_index('ix_conversations_window_expires_at', table_name='conversations', postgresql_where='window_expires_at IS NOT NULL')
    op.drop_index('ix_conversations_post_target_id', table_name='conversations', postgresql_where='post_target_id IS NOT NULL')
    op.drop_index('ix_conversations_assigned_to_id', table_name='conversations', postgresql_where='assigned_to_id IS NOT NULL')
    op.drop_table('conversations')
    op.drop_table('post_versions')
    op.drop_index('ix_post_targets_workspace_id_platform_published_at', table_name='post_targets')
    op.drop_index('ix_post_targets_social_account_id_status', table_name='post_targets')
    op.drop_index('ix_post_targets_post_id', table_name='post_targets')
    op.drop_index('ix_post_targets_lease', table_name='post_targets', postgresql_where="status = 'publishing'")
    op.drop_index('ix_post_targets_due', table_name='post_targets', postgresql_where="status = 'scheduled'")
    op.drop_table('post_targets')
    op.drop_index('ix_approvals_post_id_created_at', table_name='approvals')
    op.drop_table('approvals')
    op.drop_table('rate_limit_state')
    op.drop_table('queue_slots')
    op.drop_index('ix_posts_workspace_id_status_scheduled_at', table_name='posts', postgresql_where='deleted_at IS NULL')
    op.drop_index('ix_posts_workspace_id_created_at_id', table_name='posts', postgresql_where='deleted_at IS NULL')
    op.drop_index(op.f('ix_posts_deleted_at'), table_name='posts')
    op.drop_index('ix_posts_campaign_id', table_name='posts', postgresql_where='campaign_id IS NOT NULL')
    op.drop_table('posts')
    op.drop_table('platform_targets')
    op.drop_index('ix_oauth_tokens_expires_at', table_name='oauth_tokens', postgresql_where='expires_at IS NOT NULL')
    op.drop_table('oauth_tokens')
    op.drop_index('ix_metric_rollups_daily_workspace_id_platform_day', table_name='metric_rollups_daily')
    op.drop_index('ix_metric_rollups_daily_workspace_id_day', table_name='metric_rollups_daily')
    op.drop_table('metric_rollups_daily')
    op.drop_index('ix_media_assets_workspace_id_kind', table_name='media_assets')
    op.drop_index('ix_media_assets_workspace_id_created_at', table_name='media_assets', postgresql_where='deleted_at IS NULL')
    op.drop_index('ix_media_assets_drive_file_id', table_name='media_assets', postgresql_where='drive_file_id IS NOT NULL')
    op.drop_index(op.f('ix_media_assets_deleted_at'), table_name='media_assets')
    op.drop_table('media_assets')
    op.drop_table('automation_cooldowns')
    op.drop_index('ix_account_metric_snapshots_captured_at_brin', table_name='account_metric_snapshots', postgresql_using='brin')
    op.drop_table('account_metric_snapshots')
    op.drop_index('ix_workspace_members_user_id_workspace_id', table_name='workspace_members')
    op.drop_table('workspace_members')
    op.drop_index('ix_user_sessions_user_id_expires_at', table_name='user_sessions')
    op.drop_table('user_sessions')
    op.drop_index('ix_social_accounts_workspace_id_platform', table_name='social_accounts')
    op.drop_index('ix_social_accounts_health_enabled', table_name='social_accounts', postgresql_where='is_enabled')
    op.drop_table('social_accounts')
    op.drop_table('sheet_bindings')
    op.drop_table('settings')
    op.drop_index('ix_schedules_next_run_at', table_name='schedules', postgresql_where='is_enabled')
    op.drop_table('schedules')
    op.drop_index('ix_notifications_workspace_id_user_id_created_at', table_name='notifications')
    op.drop_index('ix_notifications_unread', table_name='notifications', postgresql_where='read_at IS NULL')
    op.drop_table('notifications')
    op.drop_table('media_folders')
    op.drop_index('ix_invitations_workspace_id_email', table_name='invitations')
    op.drop_table('invitations')
    op.drop_table('google_connections')
    op.drop_table('canned_replies')
    op.drop_table('campaigns')
    op.drop_index('ix_automations_trigger_enabled', table_name='automations', postgresql_where='is_enabled')
    op.drop_table('automations')
    op.drop_index('ix_audit_logs_workspace_id_created_at', table_name='audit_logs')
    op.drop_index('ix_audit_logs_entity_type_entity_id', table_name='audit_logs')
    op.drop_table('audit_logs')
    op.drop_index('ix_ai_generations_workspace_id_prompt_hash', table_name='ai_generations')
    op.drop_index('ix_ai_generations_workspace_id_billing_period', table_name='ai_generations')
    op.drop_table('ai_generations')
    op.drop_index(op.f('ix_workspaces_deleted_at'), table_name='workspaces')
    op.drop_table('workspaces')
    op.drop_index('ix_webhook_events_unprocessed', table_name='webhook_events', postgresql_where='processed_at IS NULL')
    op.drop_index('ix_webhook_events_received_at_brin', table_name='webhook_events', postgresql_using='brin')
    op.drop_table('webhook_events')
    op.drop_index('ix_users_email_active', table_name='users')
    op.drop_index(op.f('ix_users_deleted_at'), table_name='users')
    op.drop_table('users')
    op.drop_index('ix_api_usage_ledger_workspace_id_platform_billing_period', table_name='api_usage_ledger')
    op.drop_index('ix_api_usage_ledger_occurred_at_brin', table_name='api_usage_ledger', postgresql_using='brin')
    op.drop_table('api_usage_ledger')
