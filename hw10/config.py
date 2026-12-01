"""Загрузчик конфига с понятными ошибками."""

from errno import ENOENT
from pathlib import Path
from tempfile import TemporaryDirectory


class ConfigError(Exception):
    """Общая ошибка для всего, что связано с конфигом."""


# Ответы на вопросы к заданию 2.
# 1. Вариант from e нужен потому, что исходная FileNotFoundError это и есть
#    настоящая причина: система не нашла файл. По ней видно номер ошибки
#    и точное имя файла. Вариант from None прятал бы причину, как будто она
#    деталь реализации, а здесь это не так.
# 2. Если передать родителю два аргумента, super().__init__('Нет файла', path),
#    то str(e) выводит "[Errno Нет файла] nope.cfg". У OSError свой __str__,
#    и он считает первые два аргумента номером ошибки и описанием. Поэтому
#    я передаю три аргумента в том порядке, который OSError ждет: номер
#    ошибки, текст и имя файла. Тогда сообщение получается понятным:
#    "[Errno 2] Файл конфигурации не найден: 'nope.cfg'".
class ConfigNotFoundError(ConfigError, FileNotFoundError):
    """Файла с конфигом нет."""

    def __init__(self, path):
        super().__init__(ENOENT, 'Файл конфигурации не найден', str(path))


class ConfigSyntaxError(ConfigError):
    """Строка файла не похожа на пару ключ = значение."""

    def __init__(self, lineno, line):
        self.lineno = lineno
        self.line = line
        message = f'Строка {lineno} не похожа на "ключ = значение": {line!r}'
        super().__init__(message)


class MissingKeyError(ConfigError):
    """В файле нет ключа из схемы."""

    def __init__(self, key):
        self.key = key
        super().__init__(f'В конфиге нет ключа {key!r}')


class InvalidValueError(ConfigError, ValueError):
    """Значение не получается привести к нужному типу."""

    def __init__(self, key, value, expected):
        self.key = key
        self.value = value
        self.expected = expected
        message = f'{key!r}: {value!r} не приводится к {expected.__name__}'
        super().__init__(message)


# Для bool допустимы только эти слова, в любом регистре.
BOOL_VALUES = {
    'true': True, 'yes': True, '1': True,
    'false': False, 'no': False, '0': False,
}


def _convert(key, value, expected):
    """Приводит строку value к типу expected из схемы."""
    try:
        if expected is bool:
            # bool('false') в Python равно True, поэтому разбираем слова сами.
            if value.lower() not in BOOL_VALUES:
                raise ValueError('Допустимы только true/false, yes/no и 1/0')
            return BOOL_VALUES[value.lower()]
        return expected(value)
    except (ValueError, TypeError) as e:
        raise InvalidValueError(key, value, expected) from e


def _read_lines(path):
    """Открывает файл и возвращает список его строк."""
    try:
        file = open(path, encoding='utf-8')
    except FileNotFoundError as e:
        raise ConfigNotFoundError(path) from e
    with file:
        return file.read().splitlines()


def _check_config(lines, schema):
    """Проверяет весь файл. Возвращает готовый словарь и список всех ошибок."""
    errors = []
    pairs = {}
    for lineno, line in enumerate(lines, 1):
        text = line.strip()
        if not text or text.startswith('#'):
            continue
        key, eq, value = text.partition('=')
        key, value = key.strip(), value.strip()
        if not eq or not key:
            errors.append(ConfigSyntaxError(lineno, text))
        else:
            pairs[key] = value

    result = {}
    # Ключи проверяем в порядке схемы.
    for key, expected in schema.items():
        if key not in pairs:
            errors.append(MissingKeyError(key))
        else:
            try:
                result[key] = _convert(key, pairs[key], expected)
            except InvalidValueError as e:
                errors.append(e)
    return result, errors


def load_config(path, schema, strict=True):
    """Читает конфиг и приводит значения к типам из схемы."""
    result, errors = _check_config(_read_lines(path), schema)
    if not errors:
        return result
    if strict:
        # Первая ошибка в списке и есть первая найденная.
        raise errors[0]
    # Задание 2*. В мягком режиме возвращаем все ошибки одной группой.
    raise ExceptionGroup(f'В конфиге {path} несколько ошибок', errors)


GOOD = '''# сервер
host = localhost
port = 8080

debug = yes
timeout = 2.5
extra = ignored
'''

BAD = '''host = localhost
port = eighty
это не строка конфига
debug = maybe
'''

BAD_VALUES = '''host = localhost
port = eighty
debug = no
'''

NO_TIMEOUT = '''host = localhost
port = 80
debug = no
'''


if __name__ == '__main__':
    SCHEMA = {'host': str, 'port': int, 'debug': bool, 'timeout': float}

    # Примеры конфигов кладем во временную папку, чтобы не мусорить рядом.
    temp = TemporaryDirectory()
    folder = Path(temp.name)

    def make(name, text):
        """Создает файл с примером во временной папке и возвращает путь."""
        path = folder / name
        path.write_text(text, encoding='utf-8')
        return path

    good = make('good.cfg', GOOD)
    config = load_config(good, SCHEMA)
    assert config['host'] == 'localhost' and config['port'] == 8080
    assert config['debug'] is True and config['timeout'] == 2.5
    assert set(config) == set(SCHEMA)      # ключ extra игнорируется

    nope = folder / 'nope.cfg'
    try:
        load_config(nope, SCHEMA)
        assert False
    except ConfigNotFoundError as e:
        assert isinstance(e, FileNotFoundError) and isinstance(e, ConfigError)
        assert isinstance(e.__cause__, FileNotFoundError)
        assert 'nope.cfg' in str(e)

    try:
        load_config(make('bad.cfg', BAD), SCHEMA)
        assert False
    except ConfigSyntaxError as e:
        assert (e.lineno, e.line) == (3, 'это не строка конфига')

    try:
        load_config(make('bad2.cfg', BAD_VALUES), SCHEMA)
        assert False
    except InvalidValueError as e:
        assert (e.key, e.value, e.expected) == ('port', 'eighty', int)
        assert isinstance(e, ValueError)
        assert isinstance(e.__cause__, ValueError)

    try:
        load_config(make('bad3.cfg', NO_TIMEOUT), SCHEMA)
        assert False
    except MissingKeyError as e:
        assert e.key == 'timeout'

    # Свои проверки.

    # Сообщение об отсутствующем файле понятное, как в ответе на вопрос 2.
    try:
        load_config(nope, SCHEMA)
        assert False
    except ConfigNotFoundError as e:
        assert e.errno == 2 and e.filename == str(nope)
        expected = "[Errno 2] Файл конфигурации не найден: '" + str(nope) + "'"
        assert str(e) == expected

    # Для bool подходят все допустимые слова в любом регистре.
    bool_schema = {'debug': bool}
    for word in ('true', 'TRUE', 'Yes', '1'):
        config = load_config(make('bool.cfg', f'debug={word}\n'), bool_schema)
        assert config == {'debug': True}
    for word in ('false', 'No', 'NO', '0'):
        config = load_config(make('bool.cfg', f'debug={word}\n'), bool_schema)
        assert config == {'debug': False}

    # Неверное слово для bool дает InvalidValueError, а не случайное True.
    try:
        load_config(make('bool.cfg', 'debug = maybe\n'), {'debug': bool})
        assert False
    except InvalidValueError as e:
        assert (e.key, e.value, e.expected) == ('debug', 'maybe', bool)
        assert isinstance(e.__cause__, ValueError)

    # Пробелы по краям не важны, пустые строки и комментарии пропускаются.
    text = '  # комментарий  \n\n   host =   localhost   \n\nport=8080\n'
    config = load_config(make('spaces.cfg', text), {'host': str, 'port': int})
    assert config == {'host': 'localhost', 'port': 8080}

    # Пустой ключ это тоже ошибка синтаксиса.
    # Номер строки считается с начала файла, вместе с комментариями.
    text = '# шапка\n\n   = 10\n'
    try:
        load_config(make('syntax.cfg', text), {'host': int})
        assert False
    except ConfigSyntaxError as e:
        assert (e.lineno, e.line) == (3, '= 10')

    # Ключи проверяются по порядку схемы: сначала host, потом debug.
    try:
        load_config(make('order.cfg', 'port = 80\ndebug = maybe\n'), SCHEMA)
        assert False
    except MissingKeyError as e:
        assert e.key == 'host'

    # Для остальных типов значения приводятся конструктором типа.
    float_schema = {'timeout': float}
    try:
        load_config(make('float.cfg', 'timeout = abc\n'), float_schema)
        assert False
    except InvalidValueError as e:
        assert e.expected is float
    path = make('float.cfg', 'timeout = 1e-1\n')
    assert load_config(path, float_schema) == {'timeout': 0.1}

    # Задание 2*. Мягкий режим собирает все ошибки в одну группу.
    caught = []
    try:
        load_config(make('bad.cfg', BAD), SCHEMA, strict=False)
    except* ConfigSyntaxError as eg:
        caught.append(('syntax', [e.lineno for e in eg.exceptions]))
    except* InvalidValueError as eg:
        caught.append(('value', sorted(e.key for e in eg.exceptions)))
    except* MissingKeyError as eg:
        caught.append(('missing', [e.key for e in eg.exceptions]))
    assert sorted(caught) == [
        ('missing', ['timeout']), ('syntax', [3]), ('value', ['debug', 'port'])]

    # В группе лежат все четыре ошибки.
    try:
        load_config(make('bad.cfg', BAD), SCHEMA, strict=False)
        assert False
    except ExceptionGroup as eg:
        assert len(eg.exceptions) == 4
        assert 'bad.cfg' in eg.message

    # Хороший конфиг в мягком режиме просто читается, без всякой группы.
    soft = load_config(good, SCHEMA, strict=False)
    assert soft == load_config(good, SCHEMA)

    temp.cleanup()
    print('Задание 2: все проверки пройдены')
