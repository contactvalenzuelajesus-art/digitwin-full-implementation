"""Initial DigiTwin schema.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-20 00:00:00
"""
from __future__ import annotations

from alembic import op

revision = "0001_initial_schema"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE EXTENSION IF NOT EXISTS pgcrypto;

        CREATE TABLE IF NOT EXISTS users (
          id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
          external_id TEXT UNIQUE,
          email TEXT UNIQUE NOT NULL,
          display_name TEXT,
          locale TEXT NOT NULL DEFAULT 'es-MX',
          timezone TEXT NOT NULL DEFAULT 'America/Mexico_City',
          plan TEXT NOT NULL DEFAULT 'free' CHECK (plan IN ('free','pro','ultra')),
          created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
          updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
        );

        CREATE TABLE IF NOT EXISTS agents (
          id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
          user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
          kind TEXT NOT NULL,
          name TEXT NOT NULL,
          instructions TEXT,
          permissions JSONB NOT NULL DEFAULT '{}'::jsonb,
          enabled BOOLEAN NOT NULL DEFAULT TRUE,
          created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        CREATE INDEX IF NOT EXISTS agents_user_idx ON agents(user_id);

        CREATE TABLE IF NOT EXISTS conversations (
          id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
          user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
          channel TEXT NOT NULL CHECK (channel IN ('android','whatsapp','web')),
          created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
          last_message_at TIMESTAMPTZ
        );
        CREATE INDEX IF NOT EXISTS conversations_user_idx ON conversations(user_id);

        CREATE TABLE IF NOT EXISTS messages (
          id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
          conversation_id UUID NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
          role TEXT NOT NULL CHECK (role IN ('user','assistant','tool','system')),
          content TEXT NOT NULL,
          modality TEXT NOT NULL DEFAULT 'text' CHECK (modality IN ('text','voice','image','pdf','other')),
          metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
          created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        CREATE INDEX IF NOT EXISTS messages_conversation_idx ON messages(conversation_id, created_at);

        CREATE TABLE IF NOT EXISTS tasks (
          id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
          user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
          agent_id UUID REFERENCES agents(id) ON DELETE SET NULL,
          conversation_id UUID REFERENCES conversations(id) ON DELETE SET NULL,
          title TEXT NOT NULL,
          payload JSONB NOT NULL DEFAULT '{}'::jsonb,
          status TEXT NOT NULL DEFAULT 'pending'
            CHECK (status IN ('pending','processing','waiting_for_approval','waiting_for_external','completed','failed','cancelled')),
          requires_approval BOOLEAN NOT NULL DEFAULT FALSE,
          approved_at TIMESTAMPTZ,
          approved_by UUID REFERENCES users(id) ON DELETE SET NULL,
          started_at TIMESTAMPTZ,
          finished_at TIMESTAMPTZ,
          error TEXT,
          created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
          updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        CREATE INDEX IF NOT EXISTS tasks_user_status_idx ON tasks(user_id, status);
        CREATE INDEX IF NOT EXISTS tasks_status_idx ON tasks(status);
        CREATE INDEX IF NOT EXISTS tasks_due_pending_idx ON tasks(created_at)
          WHERE status = 'pending' AND requires_approval = FALSE;

        CREATE TABLE IF NOT EXISTS task_steps (
          id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
          task_id UUID NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
          step_index INT NOT NULL,
          action TEXT NOT NULL,
          input JSONB NOT NULL DEFAULT '{}'::jsonb,
          output JSONB NOT NULL DEFAULT '{}'::jsonb,
          status TEXT NOT NULL CHECK (status IN ('ok','failed','skipped')),
          started_at TIMESTAMPTZ NOT NULL DEFAULT now(),
          finished_at TIMESTAMPTZ,
          UNIQUE (task_id, step_index)
        );

        CREATE TABLE IF NOT EXISTS radar_watches (
          id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
          user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
          kind TEXT NOT NULL,
          target JSONB NOT NULL,
          trigger_rule JSONB NOT NULL,
          cadence_cron TEXT NOT NULL DEFAULT '*/5 * * * *',
          next_run_at TIMESTAMPTZ,
          last_run_at TIMESTAMPTZ,
          last_result JSONB,
          active BOOLEAN NOT NULL DEFAULT TRUE,
          created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        CREATE INDEX IF NOT EXISTS radar_watches_due_idx ON radar_watches(active, next_run_at);

        CREATE TABLE IF NOT EXISTS contributions (
          id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
          contributor_id UUID REFERENCES users(id) ON DELETE SET NULL,
          kind TEXT NOT NULL,
          payload JSONB NOT NULL,
          status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','approved','rejected')),
          moderation_notes TEXT,
          reviewed_at TIMESTAMPTZ,
          created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        CREATE INDEX IF NOT EXISTS contributions_status_idx ON contributions(status);

        CREATE TABLE IF NOT EXISTS audit_log (
          id BIGSERIAL PRIMARY KEY,
          user_id UUID REFERENCES users(id) ON DELETE SET NULL,
          event TEXT NOT NULL,
          detail JSONB NOT NULL DEFAULT '{}'::jsonb,
          created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        CREATE INDEX IF NOT EXISTS audit_log_user_idx ON audit_log(user_id, created_at);

        CREATE OR REPLACE FUNCTION set_updated_at() RETURNS TRIGGER AS $$
        BEGIN
          NEW.updated_at = now();
          RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;

        DROP TRIGGER IF EXISTS users_updated ON users;
        CREATE TRIGGER users_updated BEFORE UPDATE ON users FOR EACH ROW EXECUTE FUNCTION set_updated_at();

        DROP TRIGGER IF EXISTS tasks_updated ON tasks;
        CREATE TRIGGER tasks_updated BEFORE UPDATE ON tasks FOR EACH ROW EXECUTE FUNCTION set_updated_at();
        """
    )


def downgrade() -> None:
    op.execute(
        """
        DROP TRIGGER IF EXISTS tasks_updated ON tasks;
        DROP TRIGGER IF EXISTS users_updated ON users;
        DROP FUNCTION IF EXISTS set_updated_at();
        DROP TABLE IF EXISTS audit_log;
        DROP TABLE IF EXISTS contributions;
        DROP TABLE IF EXISTS radar_watches;
        DROP TABLE IF EXISTS task_steps;
        DROP TABLE IF EXISTS tasks;
        DROP TABLE IF EXISTS messages;
        DROP TABLE IF EXISTS conversations;
        DROP TABLE IF EXISTS agents;
        DROP TABLE IF EXISTS users;
        """
    )
