import pytest

from scripts.concurrency import conflict, unsafe


def test_double_reservation_without_lock(database):
    unsafe(database)


@pytest.mark.parametrize("commit_first", [True, False])
@pytest.mark.parametrize("reverse", [True, False])
def test_one_courier_two_orders(database, commit_first, reverse):
    conflict(database, commit_first, reverse)


@pytest.mark.parametrize("commit_first", [True, False])
@pytest.mark.parametrize("reverse", [True, False])
def test_two_couriers_one_order(database, commit_first, reverse):
    conflict(database, commit_first, reverse, one_order=True)
