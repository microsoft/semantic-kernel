# Copyright (c) Microsoft. All rights reserved.

import datetime
import locale
from unittest import mock

from pytest import mark, raises, skip

import semantic_kernel as sk
from semantic_kernel.core_plugins.time_plugin import TimePlugin
from semantic_kernel.exceptions.function_exceptions import FunctionExecutionException

test_mock_now = datetime.datetime(2031, 1, 12, 12, 24, 56, tzinfo=datetime.UTC)
test_mock_today = datetime.date(2031, 1, 12)


def test_can_be_instantiated():
    assert TimePlugin()


def test_can_be_imported():
    kernel = sk.Kernel()
    kernel.add_plugin(TimePlugin(), "time")
    assert kernel.get_plugin(plugin_name="time") is not None
    assert kernel.get_plugin(plugin_name="time").name == "time"
    assert kernel.get_function(plugin_name="time", function_name="now") is not None


def test_today():
    plugin = TimePlugin()

    with mock.patch("datetime.datetime", wraps=datetime.datetime) as dt:
        dt.now.return_value = test_mock_now
        assert plugin.today() == "Sunday, 12 January, 2031"


def test_date():
    plugin = TimePlugin()

    with mock.patch("datetime.datetime", wraps=datetime.datetime) as dt:
        dt.now.return_value = test_mock_now
        assert plugin.date() == "Sunday, 12 January, 2031"


def test_isodate():
    plugin = TimePlugin()

    with mock.patch("datetime.date", wraps=datetime.date) as dt:
        dt.today.return_value = test_mock_today
        assert plugin.iso_date() == "2031-01-12"


def test_now():
    plugin = TimePlugin()

    with mock.patch("datetime.datetime", wraps=datetime.datetime) as dt:
        dt.now.return_value = test_mock_now
        assert plugin.now() == "Sunday, January 12, 2031 12:24 PM"


def test_days_ago():
    plugin = TimePlugin()

    with mock.patch("datetime.date", wraps=datetime.date) as dt:
        dt.today.return_value = test_mock_today
        assert plugin.days_ago(1) == "Saturday, 11 January, 2031"


def test_date_matching_last_day_name():
    plugin = TimePlugin()

    with mock.patch("datetime.date", wraps=datetime.date) as dt:
        dt.today.return_value = test_mock_today
        assert plugin.date_matching_last_day_name("Friday") == "Friday, 10 January, 2031"


@mark.parametrize("day_name", ["friday", "FRIDAY", " Friday "])
def test_date_matching_last_day_name_ignores_case_and_whitespace(day_name: str):
    plugin = TimePlugin()

    with mock.patch("datetime.date", wraps=datetime.date) as dt:
        dt.today.return_value = test_mock_today
        assert plugin.date_matching_last_day_name(day_name) == "Friday, 10 January, 2031"


def test_date_matching_last_day_name_does_not_depend_on_locale():
    plugin = TimePlugin()
    original_locale = locale.setlocale(locale.LC_TIME)
    for german_locale in ("de_DE.UTF-8", "de_DE", "German_Germany.1252"):
        try:
            locale.setlocale(locale.LC_TIME, german_locale)
            break
        except locale.Error:
            continue
    else:
        skip("No German locale available")

    try:
        with mock.patch("datetime.date", wraps=datetime.date) as dt:
            dt.today.return_value = test_mock_today
            result = plugin.date_matching_last_day_name("Friday")
        assert result == datetime.date(2031, 1, 10).strftime("%A, %d %B, %Y")
    finally:
        locale.setlocale(locale.LC_TIME, original_locale)


def test_date_matching_last_day_name_fail():
    plugin = TimePlugin()

    with mock.patch("datetime.date", wraps=datetime.date) as dt:
        dt.today.return_value = test_mock_today
        with raises(FunctionExecutionException):
            plugin.date_matching_last_day_name("Non-existing-day")


def test_utc_now():
    plugin = TimePlugin()

    with mock.patch("datetime.datetime", wraps=datetime.datetime) as dt:
        dt.utcnow.return_value = test_mock_now
        assert plugin.utc_now() == "Sunday, January 12, 2031 12:24 PM"


def test_time():
    plugin = TimePlugin()

    with mock.patch("datetime.datetime", wraps=datetime.datetime) as dt:
        dt.now.return_value = test_mock_now
        assert plugin.time() == "12:24:56 PM"


def test_year():
    plugin = TimePlugin()

    with mock.patch("datetime.datetime", wraps=datetime.datetime) as dt:
        dt.now.return_value = test_mock_now
        assert plugin.year() == "2031"


def test_month():
    plugin = TimePlugin()

    with mock.patch("datetime.datetime", wraps=datetime.datetime) as dt:
        dt.now.return_value = test_mock_now
        assert plugin.month() == "January"


def test_month_number():
    plugin = TimePlugin()

    with mock.patch("datetime.datetime", wraps=datetime.datetime) as dt:
        dt.now.return_value = test_mock_now
        assert plugin.month_number() == "01"


def test_day():
    plugin = TimePlugin()

    with mock.patch("datetime.datetime", wraps=datetime.datetime) as dt:
        dt.now.return_value = test_mock_now
        assert plugin.day() == "12"


def test_day_of_week():
    plugin = TimePlugin()

    with mock.patch("datetime.datetime", wraps=datetime.datetime) as dt:
        dt.now.return_value = test_mock_now
        assert plugin.day_of_week() == "Sunday"


def test_hour():
    plugin = TimePlugin()

    with mock.patch("datetime.datetime", wraps=datetime.datetime) as dt:
        dt.now.return_value = test_mock_now
        assert plugin.hour() == "12 PM"


def test_hour_number():
    plugin = TimePlugin()

    with mock.patch("datetime.datetime", wraps=datetime.datetime) as dt:
        dt.now.return_value = test_mock_now
        assert plugin.hour_number() == "12"


def test_minute():
    plugin = TimePlugin()

    with mock.patch("datetime.datetime", wraps=datetime.datetime) as dt:
        dt.now.return_value = test_mock_now
        assert plugin.minute() == "24"


def test_second():
    plugin = TimePlugin()

    with mock.patch("datetime.datetime", wraps=datetime.datetime) as dt:
        dt.now.return_value = test_mock_now
        assert plugin.second() == "56"


def test_time_zone_offset():
    plugin = TimePlugin()

    with mock.patch("datetime.datetime", wraps=datetime.datetime) as dt:
        dt.now.return_value = test_mock_now
        # The plugin reports the local zone, so the mocked UTC instant is
        # converted to local time before formatting.
        assert plugin.time_zone_offset() == test_mock_now.astimezone().strftime("%z")


def test_time_zone_name():
    plugin = TimePlugin()

    with mock.patch("datetime.datetime", wraps=datetime.datetime) as dt:
        dt.now.return_value = test_mock_now
        # The plugin reports the local zone, so the mocked UTC instant is
        # converted to local time before formatting.
        assert plugin.time_zone_name() == test_mock_now.astimezone().strftime("%Z")


def test_time_zone_offset_without_mock():
    # Regression test: without mocking datetime.now to an aware value, the
    # offset must still be the local zone offset, not an empty string.
    plugin = TimePlugin()

    expected = datetime.datetime.now().astimezone().strftime("%z")
    result = plugin.time_zone_offset()
    assert result != ""
    assert result == expected


def test_time_zone_name_without_mock():
    # Regression test: without mocking datetime.now to an aware value, the
    # zone name must still be the local zone name, not an empty string.
    plugin = TimePlugin()

    expected = datetime.datetime.now().astimezone().strftime("%Z")
    result = plugin.time_zone_name()
    assert result != ""
    assert result == expected
