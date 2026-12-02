# Copyright (c) Microsoft. All rights reserved.

from typing import Any

import numpy as np
import pytest

from semantic_kernel.contents.utils.data_uri import DataUri
from semantic_kernel.exceptions.content_exceptions import ContentInitializationError


@pytest.mark.parametrize(
    "uri, data_bytes, data_str, mime_type, parameters, data_format",
    [
        pytest.param(
            "data:image/jpeg;base64,dGVzdF9kYXRh",
            b"test_data",
            "dGVzdF9kYXRh",
            "image/jpeg",
            {},
            "base64",
            id="basic_image",
        ),
        pytest.param(
            "data:text/plain;,test_data",
            b"test_data",
            "test_data",
            "text/plain",
            {},
            None,
            id="basic_text",
        ),
        pytest.param(
            "data:application/octet-stream;base64,AQIDBA==",
            b"\x01\x02\x03\x04",
            "AQIDBA==",
            "application/octet-stream",
            {},
            "base64",
            id="basic_binary",
        ),
        pytest.param(
            "data:text/plain;base64,U29t\r\nZQ==\t",
            b"Some",
            "U29tZQ==",
            "text/plain",
            {},
            "base64",
            id="strip_whitespace",
        ),
        pytest.param(
            "data:application/octet-stream;utf8,01-02-03-04",
            b"01-02-03-04",
            "01-02-03-04",
            "application/octet-stream",
            {},
            "utf8",
            id="utf8",
        ),
        pytest.param(
            "data:text/plain;key=value;base64,U29t\r\nZQ==\t",
            b"Some",
            "U29tZQ==",
            "text/plain",
            {"key": "value"},
            "base64",
            id="with_params",
        ),
    ],
)
def test_data_uri_from_data_uri_str(
    uri: str,
    data_bytes: bytes | None,
    data_str: str | None,
    mime_type: str | None,
    parameters: dict[str, str],
    data_format: str | None,
):
    data_uri = DataUri.from_data_uri(uri)
    assert data_uri.data_bytes == data_bytes
    assert data_uri.mime_type == mime_type
    assert data_uri.parameters == parameters
    assert data_uri.data_format == data_format
    assert data_uri._data_str() == data_str


@pytest.mark.parametrize(
    "uri, exception",
    [
        pytest.param("", ContentInitializationError, id="empty"),
        pytest.param("data", ContentInitializationError, id="missing_colon"),
        pytest.param("data:", ContentInitializationError, id="missing_comma"),
        pytest.param("data:something,", ContentInitializationError, id="mime_type_without_subtype"),
        pytest.param("data:something;else,data", ContentInitializationError, id="mime_type_without_subtype2"),
        pytest.param("data:image/jpeg;base64,dGVzdF9kYXRh;foo=bar", ContentInitializationError, id="wrong_order"),
        pytest.param("data:text/plain;test_data", ContentInitializationError, id="missing_comma"),
        pytest.param(
            "data:text/plain;base64,something!",
            ContentInitializationError,
            id="invalid_char",
        ),
        pytest.param(
            "data:text/plain;base64,U29",
            ContentInitializationError,
            id="missing_padding",
        ),
    ],
)
def test_data_uri_from_data_uri_fail(uri: str, exception: type[Exception]):
    with pytest.raises(exception):
        DataUri.from_data_uri(uri)


def test_data_uri_to_string_with_extra_metadata():
    uri = DataUri.from_data_uri("data:image/jpeg;base64,dGVzdF9kYXRh")
    assert uri.to_string(metadata={"foo": "bar"}) == "data:image/jpeg;foo=bar;base64,dGVzdF9kYXRh"


def test_default_mime_type():
    uri = DataUri.from_data_uri("data:;base64,dGVzdF9kYXRh", default_mime_type="image/jpeg")
    assert uri.mime_type == "image/jpeg"


@pytest.mark.parametrize(
    "fields, uri",
    [
        pytest.param(
            {
                "data_bytes": b"test_data",
                "mime_type": "image/jpeg",
                "data_format": "base64",
            },
            "data:image/jpeg;base64,dGVzdF9kYXRh",
            id="basic_image",
        ),
        pytest.param(
            {"data_str": "test_data", "mime_type": "text/plain"}, "data:text/plain;,test_data", id="basic_text"
        ),
        pytest.param(
            {
                "data_bytes": b"\x01\x02\x03\x04",
                "mime_type": "application/octet-stream",
                "data_format": "base64",
            },
            "data:application/octet-stream;base64,AQIDBA==",
            id="basic_binary",
        ),
        pytest.param(
            {
                "data_str": "test_data/r/t",
                "mime_type": "image/jpeg",
            },
            "data:image/jpeg;,test_data/r/t",
            id="whitespace_not_base64",
        ),
        pytest.param(
            {
                "data_bytes": b"test_data",
                "mime_type": "image/jpeg",
                "data_format": "base64",
                "parameters": None,
            },
            "data:image/jpeg;base64,dGVzdF9kYXRh",
            id="param_none",
        ),
        pytest.param(
            {
                "data_bytes": b"test_data",
                "mime_type": "image/jpeg",
                "data_format": "base64",
                "parameters": [],
            },
            "data:image/jpeg;base64,dGVzdF9kYXRh",
            id="param_empty_list",
        ),
        pytest.param(
            {
                "data_bytes": b"test_data",
                "mime_type": "image/jpeg",
                "data_format": "base64",
                "parameters": [""],
            },
            "data:image/jpeg;base64,dGVzdF9kYXRh",
            id="param_empty_list",
        ),
        pytest.param(
            {
                "data_bytes": b"test_data",
                "mime_type": "image/jpeg",
                "data_format": "base64",
                "parameters": {},
            },
            "data:image/jpeg;base64,dGVzdF9kYXRh",
            id="param_empty_dict",
        ),
        pytest.param(
            {
                "data_bytes": b"test_data",
                "mime_type": "image/jpeg",
                "data_format": "base64",
                "parameters": {"foo": "bar"},
            },
            "data:image/jpeg;base64,dGVzdF9kYXRh",
            id="param_dict",
        ),
    ],
)
def test_data_uri_from_fields(fields: dict[str, Any], uri: str):
    data_uri = DataUri(**fields)
    assert data_uri.to_string() == uri


@pytest.mark.parametrize(
    "fields",
    [
        pytest.param(
            {
                "data_str": "test_data/r/t",
                "mime_type": "image/jpeg",
                "data_format": "base64",
            },
            id="whitespace",
        ),
        pytest.param(
            {
                "data_str": "test_data/r/t",
                "mime_type": "image/jpeg",
                "data_format": "base64",
                "parameters": ["foo"],
            },
            id="invalid_params",
        ),
    ],
)
def test_data_uri_from_fields_fail(fields: dict[str, Any]):
    with pytest.raises(ContentInitializationError):
        DataUri(**fields)


def test_eq():
    data_uri1 = DataUri.from_data_uri("data:image/jpeg;base64,dGVzdF9kYXRh")
    data_uri2 = DataUri.from_data_uri("data:image/jpeg;base64,dGVzdF9kYXRh")
    assert data_uri1 == data_uri2
    assert data_uri1 != "data:image/jpeg;base64,dGVzdF9kYXRh"
    assert data_uri1 != DataUri.from_data_uri("data:image/jpeg;base64,dGVzdF9kYXRi")


def test_array():
    arr = np.array([[1, 2], [3, 4]], dtype=np.uint8)
    data_uri = DataUri(data_array=arr, mime_type="application/octet-stream", data_format="base64")
    encoded = data_uri.to_string()
    assert data_uri.data_array is not None
    assert "data:application/octet-stream;base64," in encoded
    assert data_uri.data_array.tobytes() == b"\x01\x02\x03\x04"


@pytest.mark.parametrize(
    "data_bytes, data_str, data_array, data_format, expected_output",
    [
        pytest.param(
            b"test_data",
            None,
            None,
            "base64",
            "dGVzdF9kYXRh",
            id="bytes_base64",
        ),
        pytest.param(
            b"test_data",
            None,
            None,
            "plain",
            "test_data",
            id="bytes_non_base64",
        ),
        pytest.param(
            None,
            "dGVzdF9kYXRh",
            None,
            "base64",
            "dGVzdF9kYXRh",
            id="string_base64",
        ),
        pytest.param(
            None,
            "plain_data",
            None,
            None,
            "plain_data",
            id="string_non_base64",
        ),
        pytest.param(
            None,
            None,
            np.array([1, 2, 3], dtype=np.uint8),
            "base64",
            "AQID",
            id="array_base64",
        ),
        pytest.param(
            None,
            None,
            np.array([1, 2, 3], dtype=np.uint8),
            "plain",
            "\1\2\3",
            id="array_non_base64",
        ),
    ],
)
def test__data_str(data_bytes, data_str, data_array, data_format, expected_output):
    data_uri = DataUri(data_bytes=data_bytes, data_str=data_str, data_array=data_array, data_format=data_format)
    assert data_uri._data_str() == expected_output


def test_data_uri_raw_binary_bytes_auto_detects_base64():
    raw_binary = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"
    data_uri = DataUri(data_bytes=raw_binary, mime_type="image/png")
    assert data_uri.data_format is None
    assert data_uri._effective_data_format == "base64"
    assert data_uri._data_str() == "iVBORw0KGgoAAAANSUhEUg=="
    assert data_uri.to_string() == "data:image/png;base64,iVBORw0KGgoAAAANSUhEUg=="


def test_data_uri_raw_binary_array_auto_detects_base64():
    raw_arr = np.array([137, 80, 78, 71], dtype=np.uint8)
    data_uri = DataUri(data_array=raw_arr, mime_type="image/png")
    assert data_uri.data_format is None
    assert data_uri._effective_data_format == "base64"
    assert data_uri.to_string().startswith("data:image/png;base64,")


def test_data_uri_update_data_with_binary_bytes_auto_detects_base64():
    data_uri = DataUri(data_str="plain text", mime_type="text/plain")
    assert data_uri.data_format is None
    assert data_uri._effective_data_format is None
    # Update with binary bytes
    data_uri.update_data(b"\xff\xfb\x90\x44")
    assert data_uri.data_format is None
    assert data_uri._effective_data_format == "base64"
    assert data_uri.to_string().startswith("data:text/plain;base64,")


def test_data_uri_array_precedence_with_data_str():
    """Test that array precedence is preserved even if unused data_str is passed."""
    arr = np.array([255], dtype=np.uint8)
    data_uri = DataUri(data_array=arr, data_str="plain text", mime_type="application/octet-stream")
    assert data_uri.data_format is None
    assert data_uri._effective_data_format == "base64"
    assert data_uri.data_array is not None
    assert data_uri.to_string() == "data:application/octet-stream;base64,/w=="


def test_data_uri_xml_unsafe_control_bytes_selects_base64():
    """Test that UTF-8 decodable but XML-unsafe control characters select base64."""
    control_bytes = b"\x00\x01\x02"
    data_uri = DataUri(data_bytes=control_bytes, mime_type="application/octet-stream")
    assert data_uri.data_format is None
    assert data_uri._effective_data_format == "base64"
    assert data_uri.to_string() == "data:application/octet-stream;base64,AAEC"


def test_data_uri_string_assignment_after_binary_data():
    """Test that setting string data after binary data does not attempt base64 decode."""
    data_uri = DataUri(data_bytes=b"\xff", mime_type="text/plain")
    assert data_uri.data_format is None
    assert data_uri._effective_data_format == "base64"
    assert data_uri.to_string() == "data:text/plain;base64,/w=="

    # Setting string data should succeed as plain utf-8 and not raise binascii.Error
    data_uri.update_data("plain text")
    assert data_uri.data_bytes == b"plain text"
    assert data_uri.data_format is None
    assert data_uri._effective_data_format is None
    assert data_uri.to_string() == "data:text/plain;,plain text"


def test_data_uri_explicit_non_base64_format_with_binary_bytes_roundtrips():
    """Test that explicit non-base64 format with non-UTF-8 bytes emits base64 label and round-trips correctly."""
    data_uri = DataUri(data_bytes=b"\xff", mime_type="application/octet-stream", data_format="utf8")
    assert data_uri.data_format == "utf8"
    assert data_uri._effective_data_format == "base64"
    serialized = data_uri.to_string()
    assert serialized == "data:application/octet-stream;base64,/w=="

    # Verify round-trip restores the original byte b'\xff' rather than corrupted string
    roundtrip = DataUri.from_data_uri(serialized)
    assert roundtrip.data_bytes == b"\xff"


def test_data_uri_explicit_non_base64_format_with_binary_array_roundtrips():
    """Test that explicit non-base64 format with binary ndarray emits base64 label and round-trips correctly."""
    arr = np.array([255], dtype=np.uint8)
    data_uri = DataUri(data_array=arr, mime_type="application/octet-stream", data_format="utf8")
    assert data_uri.data_format == "utf8"
    assert data_uri._effective_data_format == "base64"
    serialized = data_uri.to_string()
    assert serialized == "data:application/octet-stream;base64,/w=="

    # Verify round-trip restores the original byte b'\xff'
    roundtrip = DataUri.from_data_uri(serialized)
    assert roundtrip.data_bytes == b"\xff"


def test_data_uri_raw_utf8_bytes_encoded_as_base64_preserving_string_updates():
    """Test raw bytes/ndarrays encode as base64 even when valid UTF-8, while preserving plain string updates."""
    data_uri = DataUri(data_bytes=b"audio data", mime_type="audio/wav")
    assert data_uri.data_format is None
    assert data_uri._effective_data_format == "base64"
    assert data_uri._data_str() == "YXVkaW8gZGF0YQ=="
    assert data_uri.to_string() == "data:audio/wav;base64,YXVkaW8gZGF0YQ=="

    # Subsequent plain string update preserves plain text output
    data_uri.update_data("plain text")
    assert data_uri.data_bytes == b"plain text"
    assert data_uri.data_format is None
    assert data_uri._effective_data_format is None
    assert data_uri._data_str() == "plain text"
    assert data_uri.to_string() == "data:audio/wav;,plain text"

    # Subsequent raw bytes update (even valid UTF-8) encodes as base64 again
    data_uri.update_data(b"more audio")
    assert data_uri.data_format is None
    assert data_uri._effective_data_format == "base64"
    assert data_uri._data_str() == "bW9yZSBhdWRpbw=="
    assert data_uri.to_string() == "data:audio/wav;base64,bW9yZSBhdWRpbw=="
