"""TOTP factors, encrypted at rest."""
from alembic import op
import sqlalchemy as sa
revision='0002'
down_revision='0001'
branch_labels=None
depends_on=None
def upgrade():
    op.create_table('mfa_factors',sa.Column('user_id',sa.String(36),primary_key=True),sa.Column('encrypted_secret',sa.Text(),nullable=False),sa.Column('enabled',sa.Boolean(),nullable=False),sa.Column('last_counter',sa.Integer(),nullable=False),sa.Column('recovery_hashes',sa.Text(),nullable=False),sa.Column('enrollment_expires',sa.String(40),nullable=False))
def downgrade():op.drop_table('mfa_factors')
