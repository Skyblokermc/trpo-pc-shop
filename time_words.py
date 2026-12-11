"""Вариант 17: перевод времени ЧЧ.ММ.СС в русские слова."""

import re

SMALL = (
    "ноль", "один", "два", "три", "четыре", "пять", "шесть", "семь",
    "восемь", "девять", "десять", "одиннадцать", "двенадцать",
    "тринадцать", "четырнадцать", "пятнадцать", "шестнадцать",
    "семнадцать", "восемнадцать", "девятнадцать",
)
TENS = ("", "", "двадцать", "тридцать", "сорок", "пятьдесят")


class InputError(ValueError):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def number_words(number, feminine=False):
    """Число от 0 до 59; женский род для минут и секунд."""
    if number < 20:
        if feminine and number in (1, 2):
            return ("одна", "две")[number - 1]
        return SMALL[number]
    tens, units = divmod(number, 10)
    return TENS[tens] + (
        " " + number_words(units, feminine) if units else ""
    )


def noun_form(number, forms):
    """Выбор: час/часа/часов; сначала исключения 11–14."""
    if 11 <= number % 100 <= 14:
        return forms[2]
    last = number % 10
    if last == 1:
        return forms[0]
    if 2 <= last <= 4:
        return forms[1]
    return forms[2]


def time_to_words(value):
    if not isinstance(value, str):
        raise InputError("INVALID_TYPE", "Поле time должно быть строкой.")
    if re.fullmatch(r"[0-9]{2}\.[0-9]{2}\.[0-9]{2}", value) is None:
        raise InputError("INVALID_FORMAT", "Введите время в формате ЧЧ.ММ.СС.")
    hours, minutes, seconds = map(int, value.split("."))
    if hours > 23 or minutes > 59 or seconds > 59:
        raise InputError(
            "OUT_OF_RANGE", "Часы: 00–23; минуты и секунды: 00–59."
        )
    parts = (
        (hours, False, ("час", "часа", "часов")),
        (minutes, True, ("минута", "минуты", "минут")),
        (seconds, True, ("секунда", "секунды", "секунд")),
    )
    return " ".join(
        number_words(n, feminine) + " " + noun_form(n, forms)
        for n, feminine, forms in parts
    )
