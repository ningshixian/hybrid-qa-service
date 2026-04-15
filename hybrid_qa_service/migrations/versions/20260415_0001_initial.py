"""initial schema

Revision ID: 20260415_0001
Revises:
Create Date: 2026-04-15
"""

from alembic import op
import sqlalchemy as sa


revision = "20260415_0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "retrieval_documents",
        sa.Column("id", sa.String(length=128), primary_key=True),
        sa.Column("source_id", sa.String(length=128), nullable=False),
        sa.Column("source", sa.String(length=64), nullable=False),
        sa.Column("topic", sa.String(length=255), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("answer", sa.Text(), nullable=False),
        sa.Column("metadata", sa.JSON(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
    )
    op.create_index("ix_retrieval_documents_source_id", "retrieval_documents", ["source_id"])
    op.create_index("ix_retrieval_documents_source", "retrieval_documents", ["source"])
    op.create_index("ix_retrieval_documents_topic", "retrieval_documents", ["topic"])

    op.create_table(
        "document_answers",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("document_id", sa.String(length=128), sa.ForeignKey("retrieval_documents.id"), nullable=False),
        sa.Column("answer_text", sa.Text(), nullable=False),
        sa.Column("metadata", sa.JSON(), nullable=False),
    )

    op.create_table(
        "index_snapshots",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("version", sa.String(length=64), nullable=False, unique=True),
        sa.Column("dense_path", sa.String(length=255), nullable=False),
        sa.Column("sparse_path", sa.String(length=255), nullable=False),
        sa.Column("document_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )

    op.create_table(
        "sync_checkpoints",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("checkpoint_key", sa.String(length=64), nullable=False, unique=True),
        sa.Column("checkpoint_value", sa.String(length=255), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
    )

    op.create_table(
        "business_rules",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("name", sa.String(length=128), nullable=False, unique=True),
        sa.Column("rule_type", sa.String(length=64), nullable=False),
        sa.Column("priority", sa.Integer(), nullable=False, server_default="100"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("config", sa.JSON(), nullable=False),
    )

    op.create_table(
        "query_audit_logs",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("query", sa.Text(), nullable=False),
        sa.Column("mode", sa.String(length=32), nullable=False),
        sa.Column("top_k", sa.Integer(), nullable=False),
        sa.Column("filters", sa.JSON(), nullable=True),
        sa.Column("response", sa.JSON(), nullable=False),
        sa.Column("cache_hit", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("latency_ms", sa.Float(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("query_audit_logs")
    op.drop_table("business_rules")
    op.drop_table("sync_checkpoints")
    op.drop_table("index_snapshots")
    op.drop_table("document_answers")
    op.drop_index("ix_retrieval_documents_topic", table_name="retrieval_documents")
    op.drop_index("ix_retrieval_documents_source", table_name="retrieval_documents")
    op.drop_index("ix_retrieval_documents_source_id", table_name="retrieval_documents")
    op.drop_table("retrieval_documents")
