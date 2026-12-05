"""Independent durable broker submission journal; no parent-transaction foreign keys."""
from alembic import op
import sqlalchemy as sa

revision = '0003'
down_revision = '0002'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('order_intents',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('account', sa.String(40), nullable=False),
        sa.Column('user_id', sa.String(36), nullable=False),
        sa.Column('session_id', sa.String(36), nullable=False),
        sa.Column('signal_id', sa.String(128), nullable=False),
        sa.Column('tag', sa.String(20), nullable=False, unique=True),
        sa.Column('request', sa.Text(), nullable=False),
        sa.Column('state', sa.String(40), nullable=False),
        sa.Column('broker_order_id', sa.String(64), nullable=False),
        sa.Column('filled_quantity', sa.Integer(), nullable=False),
        sa.Column('average_price', sa.String(64), nullable=False),
        sa.Column('broker_status', sa.String(40), nullable=False),
        sa.Column('stream_updated', sa.String(40), nullable=False),
        sa.Column('error', sa.Text(), nullable=False),
        sa.Column('created', sa.String(40), nullable=False),
        sa.Column('updated', sa.String(40), nullable=False),
        sa.UniqueConstraint('account', 'signal_id', name='uq_order_intent_signal'))
    for field in ('account', 'user_id', 'session_id'):
        op.create_index('ix_order_intents_' + field, 'order_intents', [field])
    op.create_table('order_intent_events',
        sa.Column('id', sa.String(36), primary_key=True),
        sa.Column('intent_id', sa.String(36), nullable=False),
        sa.Column('state', sa.String(40), nullable=False),
        sa.Column('detail', sa.Text(), nullable=False),
        sa.Column('created', sa.String(40), nullable=False))
    op.create_index('ix_order_intent_events_intent_id', 'order_intent_events', ['intent_id'])
    bind = op.get_bind()
    if bind.dialect.name == 'postgresql':
        op.execute("""
            DO $$
            BEGIN
                IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'execution_agent') THEN
                    GRANT SELECT, INSERT, UPDATE ON TABLE order_intents TO execution_agent;
                    GRANT SELECT, INSERT ON TABLE order_intent_events TO execution_agent;
                END IF;
            END
            $$;
        """)


def downgrade():
    raise RuntimeError('Order journals are financial audit data; destructive downgrade is not supported')
