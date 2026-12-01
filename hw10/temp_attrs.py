"""Временная подмена атрибутов объекта."""

from contextlib import contextmanager
import math


def _remember(obj, name):
    """Возвращает (был ли атрибут своим у объекта, его старое значение)."""
    if hasattr(obj, '__dict__'):
        own = vars(obj)
        return name in own, own.get(name)
    # У объекта со __slots__ словаря нет, значения лежат в слотах.
    # Прочитать пустой слот нельзя, поэтому просто проверяем, есть ли атрибут.
    return hasattr(obj, name), getattr(obj, name, None)


def _restore(obj, saved, changed):
    """Возвращает прежнее состояние атрибутам из списка changed."""
    for name in reversed(changed):
        was_own, old_value = saved[name]
        if was_own:
            setattr(obj, name, old_value)
        else:
            # Атрибута у объекта не было. Если записать в него старое значение,
            # оно затенит атрибут класса. Поэтому атрибут удаляем.
            delattr(obj, name)


# Почему внутри обязателен try/finally.
# Код после yield выполняется, только когда блок with закончился без ошибок.
# Если в теле блока возникло исключение, оно вбрасывается в генератор прямо
# в точку yield, и строчки после yield пропускаются: атрибуты остались бы
# подмененными. Блок finally выполняется всегда. Он же спасает второй случай:
# если один из setattr упал, до yield дело не доходит, а откатить
# уже измененные атрибуты все равно нужно.
@contextmanager
def temporary_attrs(obj, **changes):
    """На время блока with подменяет атрибуты объекта, потом все возвращает."""
    saved = {name: _remember(obj, name) for name in changes}
    changed = []
    try:
        for name, value in changes.items():
            setattr(obj, name, value)
            changed.append(name)
        yield obj
    finally:
        _restore(obj, saved, changed)


if __name__ == '__main__':
    class Settings:
        debug = False                  # атрибут класса

        def __init__(self):
            self.timeout = 10          # атрибут экземпляра

    s = Settings()
    with temporary_attrs(s, timeout=1, debug=True, region='eu') as obj:
        assert obj is s and (s.timeout, s.debug, s.region) == (1, True, 'eu')
    assert s.timeout == 10 and s.debug is False and not hasattr(s, 'region')
    assert 'debug' not in vars(s)       # атрибут снова берется из класса

    try:
        with temporary_attrs(s, timeout=0):
            raise RuntimeError('упали')
    except RuntimeError:
        pass
    assert s.timeout == 10

    class Slotted:
        __slots__ = ('a',)
        def __init__(self):
            self.a = 1

    sl = Slotted()
    try:
        with temporary_attrs(sl, a=2, b=3):     # b нельзя создать
            assert False, 'тело не должно выполниться'
    except AttributeError:
        pass
    assert sl.a == 1

    with temporary_attrs(math, pi=3):
        assert math.pi == 3
    assert math.pi != 3

    # Свои проверки.

    # Атрибут класса не меняется: у другого объекта он остается прежним.
    other = Settings()
    with temporary_attrs(s, debug=True):
        assert s.debug is True and other.debug is False
        assert Settings.debug is False
    assert s.debug is False and 'debug' not in vars(s)

    # Если значение меняют еще и внутри блока, вернется все равно прежнее.
    with temporary_attrs(s, timeout=1):
        s.timeout = 2
    assert s.timeout == 10

    # Прежнее значение None это значение, а не «атрибута не было».
    s.name = None
    with temporary_attrs(s, name='Anna'):
        assert s.name == 'Anna'
    assert s.name is None and 'name' in vars(s)
    del s.name

    # Атрибут экземпляра, который затеняет атрибут класса, возвращается на место.
    shadowed = Settings()
    shadowed.debug = True
    with temporary_attrs(shadowed, debug=False):
        assert shadowed.debug is False
    assert shadowed.debug is True and 'debug' in vars(shadowed)

    # У объекта со __slots__ пустой слот после блока снова пустой.
    class TwoSlots:
        __slots__ = ('a', 'b')

        def __init__(self):
            self.a = 1

    sl2 = TwoSlots()
    with temporary_attrs(sl2, a=5, b=6):
        assert (sl2.a, sl2.b) == (5, 6)
    assert sl2.a == 1 and not hasattr(sl2, 'b')

    # То же самое для объекта со __slots__, если в теле блока было исключение.
    try:
        with temporary_attrs(sl, a=7):
            raise ValueError('ой')
    except ValueError:
        pass
    assert sl.a == 1

    # Менеджер можно использовать много раз подряд.
    for value in (1, 2, 3):
        with temporary_attrs(s, timeout=value):
            assert s.timeout == value
        assert s.timeout == 10

    print('Задание 3: все проверки пройдены')
