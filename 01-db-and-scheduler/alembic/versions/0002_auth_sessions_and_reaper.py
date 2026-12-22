"""Add per-user auth columns, refresh_sessions, and stuck-task reaper fields.

Revision ID: 0002_auth_sessions_and_reaper
Revises: 0001_initial_schema
Create Date: 2026-12-20 00:05:00
"""
from __future__ import annotations

from alembic import op

revision = "0002_auth_sessions_and_reaper"
down_revision = "0001_initial_schema"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE users
          ADD COLUMN IF NOT EXISTS password_hash TEXT,
          ADD COLUMN IF NOT EXISTS auth_provider TEXT NOT NULL DEFAULT 'local',
          ADD COLUMN IF NOT EXISTS email_verified BOOLEAN NOT NULL DEFAULT FALSE;

        CREATE TABLE IF NOT EXISTS refresh_sessions (
          id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
          user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
          token_hash TEXT UNIQUE NOT NULL,
          expires_at TIMESTAMPTZ NOT NULL,
          revoked_at TIMESTAMPTZ,
          created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        CREATE INDEX IF NOT EXISTS refresh_sessions_user_idx ON refresh_sessions(user_id);
        CREATE INDEX IF NOT EXISTS refresh_sessions_expires_idx ON refresh_sessions(expires_at)
          WHERE revoked_at IS NULL;

        ALTER TABLE tasks
          ADD COLUMN IF NOT EXISTS attempt_count INT NOT NULL DEFAULT 0,
          ADD COLUMN IF NOT EXISTS max_attempts INT NOT NULL DEFAULT 3,
          ADD COLUMN IF NOT EXISTS reaped_at TIMESTAMPTZ;

        CREATE INDEX IF NOT EXISTS tasks_stuck_processing_idx ON tasks(started_at)
          WHERE status = 'processing';
        """
    )


def downgrade() -> None:
    op.execute(
        """
        DROP INDEX IF EXISTS tasks_stuck_processing_idx;
        ALTER TABLE tasks
          DROP COLUMN IF EXISTS reaped_at,
          DROP COLUMN IF EXISTS max_attempts,
          DROP COLUMN IF EXISTS attempt_count;

        DROP TABLE IF EXISTS refresh_sessions;

        ALTER TABLE users
          DROP COLUMN IF EXISTS email_verified,
          DROP COLUMN IF EXISTS auth_provider,
          DROP COLUMN IF EXISTS password_hash;
        """
    )
