"""protect order data

Revision ID: lab4_checks
Revises:
Create Date: 2026-12-19 00:14:42.768275

"""
from alembic import op


# revision identifiers, used by Alembic.
revision = 'lab4_checks'
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    # CHECK проверяет значение строки. Два заказа при балансе 40 он не обнаружит.
    op.create_check_constraint("ck_users_balance_nonnegative", "users", "balance >= 0")
    op.create_check_constraint("ck_products_stock_nonnegative", "products", "stock >= 0")


def downgrade() -> None:
    # Откат снимает только эти ограничения, таблицы и записи остаются.
    op.drop_constraint("ck_products_stock_nonnegative", "products", type_="check")
    op.drop_constraint("ck_users_balance_nonnegative", "users", type_="check")
