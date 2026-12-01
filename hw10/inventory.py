"""Склад: иерархия исключений и транзакции."""


class InventoryError(Exception):
    """Общая ошибка для всего модуля склада."""


class UnknownItemError(InventoryError, LookupError):
    """Товара с таким артикулом нет на складе."""

    def __init__(self, sku):
        self.sku = sku
        super().__init__(f'Товар {sku!r} не найден на складе')


class InsufficientStockError(InventoryError):
    """Товар есть, но его меньше, чем просят."""

    def __init__(self, sku, requested, available):
        self.sku = sku
        self.requested = requested
        self.available = available
        message = f'Товара {sku!r} на складе {available}, а просят {requested}'
        super().__init__(message)

    @property
    def shortage(self):
        return self.requested - self.available


class InvalidQuantityError(InventoryError, ValueError):
    """Количество не является целым положительным числом."""


# UnknownItemError наследуется от LookupError, потому что это ошибка поиска:
# товар искали по артикулу и не нашли, как KeyError у словаря. Поэтому код,
# который ловит LookupError, поймает и ее.
# InsufficientStockError наследовать от LookupError не нужно: товар найден,
# просто его мало. Это нарушение правила склада, а не ошибка поиска.


def _check_quantity(qty):
    """Проверяет, что qty это целое положительное число."""
    # True формально считается int, поэтому bool отсекаем отдельно.
    if isinstance(qty, bool) or not isinstance(qty, int) or qty <= 0:
        message = f'Количество должно быть целым и положительным: {qty!r}'
        raise InvalidQuantityError(message)


# Каждый вызов inv.transaction() создает новый объект со своим снимком.
# Поэтому вложенные транзакции работают как нужно (задание 1*).
# У внутренней транзакции снимок свежее, чем у внешней. Если внутренняя упала
# и ошибку поймали внутри внешнего блока, восстанавливается ее снимок,
# то есть откатываются только ее изменения. Если упала внешняя,
# восстанавливается самый ранний снимок, то есть все изменения блока,
# включая успешные внутренние транзакции.
class _Transaction:
    """Контекст-менеджер, который возвращает Inventory.transaction()."""

    def __init__(self, inventory):
        self._inventory = inventory
        self._saved = {}

    def __enter__(self):
        # Снимок делается в момент входа в блок.
        self._saved = dict(self._inventory._stock)
        return self._inventory

    def __exit__(self, exc_type, exc_value, tb):
        # Смотрим на exc_type, а не ловим Exception: KeyboardInterrupt
        # и SystemExit тоже должны откатывать изменения.
        if exc_type is not None:
            stock = self._inventory._stock
            stock.clear()
            stock.update(self._saved)
        # False значит, что исключение идет дальше.
        return False


class Inventory:
    def __init__(self):
        self._stock = {}

    def add(self, sku, qty):
        _check_quantity(qty)
        self._stock[sku] = self._stock.get(sku, 0) + qty

    def remove(self, sku, qty):
        _check_quantity(qty)
        available = self.quantity(sku)
        if qty > available:
            raise InsufficientStockError(sku, qty, available)
        self._stock[sku] = available - qty

    def quantity(self, sku):
        try:
            return self._stock[sku]
        except KeyError:
            # from None: KeyError здесь внутренняя деталь, он только запутает.
            raise UnknownItemError(sku) from None

    def transaction(self):
        """Возвращает контекст-менеджер для блока with."""
        return _Transaction(self)


if __name__ == '__main__':
    inv = Inventory()
    inv.add('apple', 10)
    inv.add('pear', 3)
    inv.add('apple', 5)
    assert inv.quantity('apple') == 15

    for bad in (0, -1, 2.5, '3', True):
        try:
            inv.add('apple', bad)
            assert False, f'ожидали InvalidQuantityError для {bad!r}'
        except InvalidQuantityError as e:
            assert isinstance(e, ValueError) and isinstance(e, InventoryError)

    try:
        inv.remove('kiwi', 1)
        assert False
    except UnknownItemError as e:
        assert e.sku == 'kiwi' and isinstance(e, LookupError) and 'kiwi' in str(e)
        assert e.__suppress_context__ or e.__context__ is None

    try:
        inv.remove('pear', 5)
        assert False
    except InsufficientStockError as e:
        assert (e.sku, e.requested, e.available, e.shortage) == ('pear', 5, 3, 2)
    assert inv.quantity('pear') == 3

    with inv.transaction():
        inv.remove('apple', 5)
        inv.add('kiwi', 7)
    assert inv.quantity('apple') == 10 and inv.quantity('kiwi') == 7

    try:
        with inv.transaction():
            inv.remove('apple', 4)
            inv.add('plum', 2)
            inv.remove('pear', 100)
        assert False
    except InsufficientStockError:
        pass
    assert inv.quantity('apple') == 10 and inv.quantity('pear') == 3
    try:
        inv.quantity('plum')            # plum добавили внутри отмененной транзакции
        assert False
    except UnknownItemError:
        pass

    try:
        with inv.transaction():
            inv.remove('apple', 1)
            raise KeyboardInterrupt
    except KeyboardInterrupt:
        pass
    assert inv.quantity('apple') == 10

    # Свои проверки на граничные случаи.

    # Если списать весь остаток, товар никуда не пропадает:
    # он остается известным, просто остаток равен нулю.
    inv.remove('kiwi', 7)
    assert inv.quantity('kiwi') == 0
    try:
        inv.remove('kiwi', 1)
        assert False
    except InsufficientStockError as e:
        assert (e.requested, e.available, e.shortage) == (1, 0, 1)

    # quantity тоже бросает UnknownItemError без контекста KeyError.
    try:
        inv.quantity('plum')
        assert False
    except UnknownItemError as e:
        assert e.sku == 'plum' and e.__suppress_context__

    # remove проверяет количество так же, как add. Склад при этом не меняется.
    for bad in (0, False, None, 7.0):
        try:
            inv.remove('apple', bad)
            assert False, f'ожидали InvalidQuantityError для {bad!r}'
        except InvalidQuantityError as e:
            assert repr(bad) in str(e)
    assert inv.quantity('apple') == 10

    # Все три ошибки ловятся через InventoryError.
    assert issubclass(UnknownItemError, InventoryError)
    assert issubclass(InsufficientStockError, InventoryError)
    assert issubclass(InvalidQuantityError, InventoryError)

    # Блок with возвращает сам склад. Изменения успешной транзакции остаются.
    with inv.transaction() as current:
        assert current is inv
        inv.add('plum', 4)
    assert inv.quantity('plum') == 4

    # Задание 1*. Вложенные транзакции.
    with inv.transaction():
        inv.remove('apple', 1)
        try:
            with inv.transaction():
                inv.remove('apple', 2)
                inv.remove('pear', 100)
        except InsufficientStockError:
            pass
        assert inv.quantity('apple') == 9      # откатилось только -2
    assert inv.quantity('apple') == 9

    try:
        with inv.transaction():
            inv.remove('apple', 1)
            with inv.transaction():
                inv.remove('apple', 1)
            raise RuntimeError
    except RuntimeError:
        pass
    assert inv.quantity('apple') == 9          # откатилось все

    print('Задание 1: все проверки пройдены')
