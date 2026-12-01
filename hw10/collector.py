"""Сборщик ошибок для пакетной обработки."""

from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory


class ErrorCollector:
    """Собирает ошибки пакетной обработки, чтобы сообщить о них в конце."""

    def __init__(self, *exc_types):
        if not exc_types:
            exc_types = (Exception,)
        self._exc_types = exc_types
        self.errors = []

    @contextmanager
    def catch(self, item):
        """Ловит свои исключения в блоке with и запоминает их вместе с item."""
        # Чужие исключения не ловятся и идут дальше.
        try:
            yield
        except self._exc_types as e:
            e.add_note(f'при обработке {item!r}')
            self.errors.append((item, e))

    def __bool__(self):
        return bool(self.errors)

    def raise_if_any(self, message='Во время обработки возникли ошибки'):
        """Бросает группу собранных ошибок, если они были."""
        if self.errors:
            raise ExceptionGroup(message, [error for _, error in self.errors])


def parse_line(text):
    """Собирает из строки файла словарь с одной продажей."""
    day, category, product, qty, price = text.split(',')
    qty = int(qty)
    price = float(price)
    return dict(date=day, category=category, product=product,
                qty=qty, price=price)


def read_sales(path, collector):
    """Читает продажи по строкам. Битые строки складывает в коллектор."""
    with open(path, encoding='utf-8') as file:
        header_found = False
        for number, line in enumerate(file, 1):
            text = line.rstrip('\r\n')
            if not text.strip() or text.lstrip().startswith('#'):
                continue
            if not header_found:
                header_found = True
                continue
            # yield стоит вне блока catch, чтобы коллектор не принял
            # за ошибку строки исключение из кода, который читает генератор.
            row = None
            with collector.catch(number):
                row = parse_line(text)
            if row is not None:
                yield row


# Сравнение двух подходов.
# Со списком errors функция сама решает, что делать с ошибками, и знает
# только один формат записи: номер строки и текст. Вызывающий код должен
# помнить, что список надо передать, а потом еще и проверить его сам.
# С коллектором функция только показывает, какой участок кода охранять.
# Что случилось, рассказывают сами объекты исключений: у каждого есть тип,
# сообщение, трейсбек и заметка с номером строки. Один коллектор можно
# разделить между несколькими функциями, а в конце один раз вызвать
# raise_if_any() и разобрать ошибки через except*.


SAMPLE = '''# выгрузка продаж
date,category,product,qty,price

2026-10-01,books,Dune,2,500
2026-10-01,food,tea,3,120.5
2026-10-02,books,Solaris,1,450
# комментарий посреди файла
2026-10-02,food,coffee,много,300
2026-10-02,toys,ball,4,250
2026-10-03,food,tea,10,120.5
2026-10-03,books,Dune
'''


if __name__ == '__main__':
    def process(x):
        if x < 0:
            raise ValueError(f'отрицательное число {x}')
        if x == 0:
            raise ZeroDivisionError('деление на ноль')
        return 10 / x

    collector = ErrorCollector(ValueError, ZeroDivisionError)
    results = []
    for x in [5, -1, 2, 0, -7]:
        with collector.catch(x):
            results.append(process(x))

    assert results == [2.0, 5.0] and bool(collector)
    assert [item for item, _ in collector.errors] == [-1, 0, -7]
    assert collector.errors[0][1].__notes__ == ['при обработке -1']

    try:
        with ErrorCollector(ValueError).catch('x'):
            raise TypeError('не наш тип')
        assert False
    except TypeError:
        pass

    got = {}
    try:
        collector.raise_if_any()
    except* ValueError as eg:
        got['value'] = len(eg.exceptions)
    except* ZeroDivisionError as eg:
        got['zero'] = len(eg.exceptions)
    assert got == {'value': 2, 'zero': 1}

    ErrorCollector().raise_if_any()          # ошибок нет, ничего не происходит

    # Свои проверки.

    # Без аргументов коллектор ловит любую ошибку Exception.
    default = ErrorCollector()
    assert not default
    with default.catch(1):
        raise KeyError('ключ')
    assert default and isinstance(default.errors[0][1], KeyError)

    # Ловятся и наследники указанного типа: KeyError это LookupError.
    lookup = ErrorCollector(LookupError)
    with lookup.catch('a'):
        raise KeyError('a')
    assert len(lookup.errors) == 1

    # После ошибки остаток блока не выполняется, а код после блока идет дальше.
    steps = []

    def step(name, fail=False):
        steps.append(name)
        if fail:
            raise ValueError('упали')

    with ErrorCollector(ValueError).catch(0):
        step('начали')
        step('упали', fail=True)
        step('не дошли')
    step('продолжили')
    assert steps == ['начали', 'упали', 'продолжили']

    # В группу можно передать свое сообщение, а заметки у ошибок сохраняются.
    try:
        lookup.raise_if_any(message='Ошибки поиска')
        assert False
    except ExceptionGroup as eg:
        assert eg.message == 'Ошибки поиска'
        assert eg.exceptions[0].__notes__ == ["при обработке 'a'"]
    # Ошибки после raise_if_any остаются в коллекторе.
    assert len(lookup.errors) == 1

    # То же самое на read_sales из ДЗ к лекциям 6-7.
    temp = TemporaryDirectory()
    path = Path(temp.name) / 'sales_sample.csv'
    path.write_text(SAMPLE, encoding='utf-8')

    collector = ErrorCollector(ValueError)
    rows = list(read_sales(path, collector))
    assert len(rows) == 5
    second = rows[1]
    assert second['date'] == '2026-10-01' and second['product'] == 'tea'
    assert second['category'] == 'food' and second['qty'] == 3
    assert second['price'] == 120.5
    assert [number for number, _ in collector.errors] == [8, 11]
    assert collector.errors[0][1].__notes__ == ['при обработке 8']

    try:
        collector.raise_if_any('Битые строки в выгрузке')
        assert False
    except ExceptionGroup as eg:
        assert len(eg.exceptions) == 2
        assert eg.message == 'Битые строки в выгрузке'

    temp.cleanup()
    print('Задание 4: все проверки пройдены')
