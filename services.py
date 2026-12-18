"""Оформление заказа в одной транзакции с защитой баланса и склада."""
from sqlalchemy import select
from models import User, Product, Order

class OutOfStockError(Exception): pass
class InsufficientFundsError(Exception): pass

def create_order(session, user_id, product_id):
    # При нормальном выходе — commit, при исключении — rollback всех изменений.
    with session.begin():
        # Общий порядок захвата: сначала товар, затем пользователь.
        product = session.scalar(select(Product).where(Product.id == product_id)
                                 .with_for_update().execution_options(populate_existing=True))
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
