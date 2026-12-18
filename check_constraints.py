"""Проверка реальных CHECK PostgreSQL; тестовые изменения откатываются."""
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from db import engine
from models import User, Product


def main():
    if not __debug__:
        raise RuntimeError("Для проверки ограничений запустите Python без -O.")
    for model, field, constraint in (
        (User, User.balance, "ck_users_balance_nonnegative"),
        (Product, Product.stock, "ck_products_stock_nonnegative"),
    ):
        with engine.connect() as conn:
            row = conn.execute(select(model.id, field).order_by(model.id)).first()
            if row is None:
                raise RuntimeError("Сначала заполните учебную базу через setup.py")
            row_id, before = row
            # SELECT уже открыл транзакцию. Закрываем её перед пробной записью.
            conn.rollback()
            transaction = conn.begin()
            try:
                conn.execute(update(model).where(model.id == row_id).values({field.key: -1}))
            except IntegrityError as exc:
                # Проверяем код CHECK violation и имя именно нашего ограничения.
                assert exc.orig.pgcode == "23514", exc.orig.pgcode
                assert exc.orig.diag.constraint_name == constraint
            else:
                raise AssertionError(f"База допустила отрицательное значение: {constraint}")
            finally:
                transaction.rollback()  # Даже без CHECK тест не сохранит значение -1.
            # После rollback соединение снова пригодно для чтения.
            after = conn.scalar(select(field).where(model.id == row_id))
            assert after == before, (before, after)
            conn.rollback()
            transaction = conn.begin()
            try:
                # Ноль допустим, когда продана последняя единица или потрачен весь баланс.
                conn.execute(update(model).where(model.id == row_id).values({field.key: 0}))
                assert conn.scalar(select(field).where(model.id == row_id)) == 0
            finally:
                transaction.rollback()  # Ноль допустим, но тест не меняет данные.
            assert conn.scalar(select(field).where(model.id == row_id)) == before
            print(f"PASS {constraint}: -1 rejected, rollback preserved {before}, 0 accepted")


if __name__ == "__main__":
    main()
