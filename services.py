"""Оформление заказа в одной транзакции с защитой баланса и склада."""
import os
from sqlalchemy import select, update
from models import User, Product, Order

class OutOfStockError(Exception): pass
class InsufficientFundsError(Exception): pass

def create_order(session, user_id, product_id):
    # Оба стенда вызывают эту функцию. Стратегию выбираем без изменения тестов.
    strategy = os.environ.get("ORDER_STRATEGY", "locking")
    if strategy not in ("locking", "atomic"):
        raise ValueError("ORDER_STRATEGY должен быть locking или atomic")
    # При нормальном выходе — commit, при исключении — rollback всех изменений.
    with session.begin():
        if strategy == "locking":
            _locking(session, user_id, product_id)
        else:
            _atomic(session, user_id, product_id)


def _locking(session, user_id, product_id):
    # Общий порядок захвата: сначала товар, затем пользователь.
    # Два разных покупателя конкурируют за один товар, поэтому блокируем его первым.
    # populate_existing обновляет объект, если сессия уже читала его до блокировки.
    product = session.scalar(select(Product).where(Product.id == product_id)
                             .with_for_update().execution_options(populate_existing=True))
    # Для покупок разных товаров с одного счёта нужна и блокировка пользователя.
    user = session.scalar(select(User).where(User.id == user_id)
                          .with_for_update().execution_options(populate_existing=True))
    if user is None:
        raise LookupError("Пользователь не найден")
    if product is None:
        raise LookupError("Товар не найден")
    price = product.price
    # После ожидания проверяем актуальные значения защищённых строк.
    if product.stock <= 0:
        raise OutOfStockError("Товара нет в наличии")
    if user.balance < price:
        raise InsufficientFundsError("Недостаточно средств")
    user.balance -= price
    product.stock -= 1
    # Заказ и оба списания фиксируются вместе; цена защищена блокировкой товара.
    session.add(Order(user_id=user_id, product_id=product_id, amount=price))


def _atomic(session, user_id, product_id):
    # Проверяем только наличие пользователя. Решение о списании примет UPDATE.
    if session.scalar(select(User.id).where(User.id == user_id)) is None:
        raise LookupError("Пользователь не найден")
    # Порядок захвата тот же: товар, затем пользователь. UPDATE тоже может ждать.
    # Остаток проверяется и уменьшается одной SQL-операцией.
    product = session.execute(
        update(Product).where(Product.id == product_id, Product.stock > 0)
        .values(stock=Product.stock - 1).returning(Product.price)
        .execution_options(synchronize_session=False)
    ).first()
    # Нет строки в RETURNING — различаем отсутствующий товар и пустой склад.
    if product is None:
        if session.scalar(select(Product.id).where(Product.id == product_id)) is None:
            raise LookupError("Товар не найден")
        raise OutOfStockError("Товара нет в наличии")
    # RETURNING берёт цену из обновлённой и заблокированной строки товара.
    price = product.price
    # После ожидания PostgreSQL при READ COMMITTED заново проверит balance >= price.
    # Например, после списания 60 из 100 второй запрос увидит 40 и получит отказ.
    debited = session.scalar(
        update(User).where(User.id == user_id, User.balance >= price)
        .values(balance=User.balance - price).returning(User.id)
        .execution_options(synchronize_session=False)
    )
    if debited is None:
        if session.scalar(select(User.id).where(User.id == user_id)) is None:
            raise LookupError("Пользователь не найден")
        # Исключение покидает session.begin(): резерв товара тоже откатывается.
        raise InsufficientFundsError("Недостаточно средств")
    session.add(Order(user_id=user_id, product_id=product_id, amount=price))
    # UPDATE обошёл кэш ORM. expire_all заставит сессию перечитать старые объекты.
    session.expire_all()
