"""Tasks can belong to a project, be a "have a look" check and link to a page; projects can show on the website.
Only adds columns; nothing existing is changed.

Revision ID: f0a1b2c3d4e5
Revises: e9f0a1b2c3d4
"""
from alembic import op
import sqlalchemy as sa

revision = 'f0a1b2c3d4e5'
down_revision = 'e9f0a1b2c3d4'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("tasks") as t:
        t.add_column(sa.Column("is_check", sa.Boolean, nullable=False, server_default=sa.false()))
        t.add_column(sa.Column("url", sa.String(300)))
        t.add_column(sa.Column("ext_key", sa.String(80)))
        t.add_column(sa.Column("project_id", sa.Integer))
        t.create_foreign_key("fk_tasks_project", "projects", ["project_id"], ["id"], ondelete="SET NULL")
        t.create_index("ix_tasks_ext_key", ["ext_key"], unique=True)
        t.create_index("ix_tasks_project_id", ["project_id"])
    with op.batch_alter_table("projects") as t:
        t.add_column(sa.Column("on_site", sa.Boolean, nullable=False, server_default=sa.false()))
        t.add_column(sa.Column("tag", sa.String(80)))
        t.add_column(sa.Column("picture", sa.String(200)))


def downgrade():
    with op.batch_alter_table("projects") as t:
        for c in ("picture", "tag", "on_site"):
            t.drop_column(c)
    with op.batch_alter_table("tasks") as t:
        t.drop_index("ix_tasks_project_id")
        t.drop_index("ix_tasks_ext_key")
        t.drop_constraint("fk_tasks_project", type_="foreignkey")
        for c in ("project_id", "ext_key", "url", "is_check"):
            t.drop_column(c)
