"""Запуск неизменённых стендов, проверка каждого прогона и миграций."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Barrier

from sqlalchemy import event, inspect, select, text, update
from db import engine, SessionLocal
from models import User, Product, Order
from services import create_order, InsufficientFundsError, OutOfStockError

ROOT = Path(__file__).resolve().parent
LOGS = ROOT / "results"


def guard():
    """Сбрасывать таблицы разрешено только в выделенной локальной базе."""
    # Параметры URL не должны перенаправлять подключение в другую базу.
    url = engine.url
    if not (url.get_backend_name() == "postgresql" and url.host == "127.0.0.1"
            and url.port == 55432 and url.database == "workshop" and url.username == "workshop" and not url.query):
        raise RuntimeError("Разрешена только выделенная база workshop на 127.0.0.1:55432")
    with engine.connect() as conn:
        if conn.scalar(text("select current_database()")) != "workshop":
            raise RuntimeError("Подключение к другой базе запрещено")
        print(conn.scalar(text("select version()")))


def run(*args, log=None):
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    result = subprocess.run([sys.executable, *args], cwd=ROOT, env=env,
                            capture_output=True, text=True, encoding="utf-8", timeout=120)
    if log:
        LOGS.mkdir(exist_ok=True)
        (LOGS / log).write_text(result.stdout + "\nSTDERR:\n" + result.stderr, encoding="utf-8")
    print(result.stdout, end="")
    if result.returncode or result.stderr:
        raise RuntimeError(f"Ошибка запуска {args}: {result.returncode}\n{result.stderr}")
    return result.stdout


def reset(stock=False):
    guard()
    run("setup_stock.py" if stock else "setup.py")


def original_bench(strategy, stock):
    os.environ["ORDER_STRATEGY"] = strategy
    reset(stock)
    name = "stock" if stock else "balance"
    output = run("race_stock.py" if stock else "race.py", log=f"{strategy}_{name}.log")
    pattern = r"прогон (\d+): успехов=(\d+) (?:stock|balance)=([\d.-]+) заказов=(\d+)"
    # Зелёная строка стенда возможна даже при нуле успехов. Проверяем каждый опыт.
    rows = re.findall(pattern, output)
    assert len(rows) == 10, rows
    for index, (trial, successes, value, orders) in enumerate(rows, 1):
        assert int(trial) == index
        assert successes == orders == "1", rows
        assert Decimal(value) == (0 if stock else Decimal("40.00")), rows
    return {"strategy": strategy, "scenario": name, "original_trials_passed": len(rows)}


def snapshot():
    with SessionLocal() as session:
        return ([tuple(r) for r in session.execute(select(User.id, User.balance).order_by(User.id))],
                [tuple(r) for r in session.execute(select(Product.id, Product.stock, Product.price))],
                [tuple(r) for r in session.execute(select(Order.user_id, Order.amount))])


def detailed_bench(strategy, stock):
    """Отдельная проверка отказа и баланса каждого покупателя во всех 10 опытах."""
    os.environ["ORDER_STRATEGY"] = strategy
    reset(stock)
    trials = []
    for _ in range(10):
        initial = Decimal("1000.00" if stock else "100.00")
        with SessionLocal.begin() as session:
            session.query(Order).delete()
            session.execute(update(User).values(balance=initial))
            session.execute(update(Product).values(stock=1 if stock else 100))
        # Два потока стартуют вместе, у каждого своя сессия и транзакция.
        barrier = Barrier(2)

        def buyer(uid):
            with SessionLocal() as session:
                barrier.wait(timeout=10)
                try:
                    create_order(session, uid, 1)
                    return uid, "ok"
                except (InsufficientFundsError, OutOfStockError) as exc:
                    return uid, type(exc).__name__

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(buyer, uid) for uid in ((1, 2) if stock else (1, 1))]
            outcomes = [future.result(timeout=30) for future in futures]
        expected_error = "OutOfStockError" if stock else "InsufficientFundsError"
        assert sorted(value for _, value in outcomes) == sorted(["ok", expected_error]), outcomes
        balances, products, orders = snapshot()
        assert len(orders) == 1
        # Деньги должны списаться только у владельца единственного заказа.
        winner = orders[0][0]
        assert (winner, "ok") in outcomes, (winner, outcomes)
        assert orders[0][1] == products[0][2] == Decimal("60.00")
        assert products[0][1] == (0 if stock else 99)
        for uid, balance in balances:
            assert balance == initial - (Decimal("60.00") if uid == winner else 0)
        trials.append({"outcomes": outcomes, "balances": balances, "stock": products[0][1]})
    LOGS.mkdir(exist_ok=True)
    (LOGS / f"{strategy}_{'stock' if stock else 'balance'}_details.json").write_text(
        json.dumps(trials, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print(f"PASS {strategy}: 10 detailed {'stock' if stock else 'balance'} trials")


def rollback_checks(strategy):
    os.environ["ORDER_STRATEGY"] = strategy
    reset()
    for uid, pid, error in ((999999, 1, LookupError), (1, 999999, LookupError)):
        before = snapshot()
        with SessionLocal() as session:
            try:
                create_order(session, uid, pid)
            except error:
                pass
            else:
                raise AssertionError("Ожидался LookupError")
        assert snapshot() == before
    with SessionLocal.begin() as session:
        session.get(User, 1).balance = Decimal("0.00")
    before = snapshot()
    with SessionLocal() as session:
        try:
            create_order(session, 1, 1)
        except InsufficientFundsError:
            pass
        else:
            raise AssertionError("Ожидался отказ; резерв товара должен откатиться")
    assert snapshot() == before
    reset()
    before = snapshot()

    # Искусственно прерываем INSERT и сравниваем состояние базы до и после ошибки.
    def fail_insert(conn, cursor, statement, parameters, context, executemany):
        if statement.lstrip().upper().startswith("INSERT INTO ORDERS"):
            raise RuntimeError("test: failure before order insertion")

    # В режиме locking ORM может отправить INSERT раньше UPDATE при flush.
    event.listen(engine, "before_cursor_execute", fail_insert)
    try:
        with SessionLocal() as session:
            try:
                create_order(session, 1, 1)
            except RuntimeError as exc:
                assert str(exc) == "test: failure before order insertion"
            else:
                raise AssertionError("Не сработал тестовый сбой")
    finally:
        event.remove(engine, "before_cursor_execute", fail_insert)
    assert snapshot() == before
    print(f"PASS {strategy}: missing entities, funds refusal, rollback after write failure")


def migrate():
    guard()
    expected = {"ck_users_balance_nonnegative", "ck_products_stock_nonnegative"}
    inspector = inspect(engine)
    actual = {c["name"] for table in ("users", "products")
              for c in inspector.get_check_constraints(table)}
    if not actual.intersection(expected):
        # setup удалил оба CHECK: проверяем также известную запись версии.
        with engine.connect() as conn:
            versions = (conn.execute(text("select version_num from alembic_version")).scalars().all()
                        if inspector.has_table("alembic_version") else [])
        if versions:
            assert versions == ["lab4_checks"], versions
            run("-m", "alembic", "stamp", "base")
    elif not expected.issubset(actual):
        raise RuntimeError("Частичная схема: автоматический stamp запрещён")
    run("-m", "alembic", "upgrade", "head")
    actual = {c["name"] for table in ("users", "products")
              for c in inspect(engine).get_check_constraints(table)}
    assert expected.issubset(actual), actual
    run("check_constraints.py", log="constraints.log")


def main():
    if not __debug__:
        raise RuntimeError("Проверки требуют включённых assert. Запустите без -O.")
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["check", "balance", "stock", "migrate", "all"])
    parser.add_argument("--strategy", choices=["locking", "atomic"], default="locking")
    args = parser.parse_args()
    guard()
    if args.action == "check":
        print(f"Python {sys.version}; connection OK")
    elif args.action in ("balance", "stock"):
        original_bench(args.strategy, args.action == "stock")
        detailed_bench(args.strategy, args.action == "stock")
        migrate()
    elif args.action == "migrate":
        migrate()
    else:
        summary = []
        for strategy in ("locking", "atomic"):
            for stock in (False, True):
                summary.append(original_bench(strategy, stock))
                detailed_bench(strategy, stock)
            rollback_checks(strategy)
        reset()
        migrate()
        run("-m", "alembic", "downgrade", "base")
        for table in ("users", "products"):
            assert not inspect(engine).get_check_constraints(table)
        migrate()
        (LOGS / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
        print("PASS: 40 original + 40 detailed trials, rollback, downgrade/upgrade, CHECK")


if __name__ == "__main__":
    main()
