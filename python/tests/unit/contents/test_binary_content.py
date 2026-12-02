# Copyright (c) Microsoft. All rights reserved.


import tempfile
from pathlib import Path

import pytest
from numpy import array

from semantic_kernel.contents.binary_content import BinaryContent
from semantic_kernel.exceptions.content_exceptions import ContentInitializationError

test_cases = [
    pytest.param(BinaryContent(uri="http://test_uri"), id="uri"),
    pytest.param(BinaryContent(data=b"test_data", mime_type="image/jpeg", data_format="base64"), id="data"),
    pytest.param(BinaryContent(data="test_data", mime_type="image/jpeg"), id="data_str"),
    pytest.param(BinaryContent(uri="http://test_uri", data=b"test_data", mime_type="image/jpeg"), id="both"),
    pytest.param(BinaryContent(data_uri="data:image/jpeg;base64,dGVzdF9kYXRh"), id="data_uri"),
    pytest.param(BinaryContent(data_uri="data:image/jpeg;base64,dGVzdF9kYXRh"), id="data_uri_with_params"),
    pytest.param(
        BinaryContent(data_uri="data:image/jpeg;foo=bar;base64,dGVzdF9kYXRh", metadata={"bar": "baz"}),
        id="data_uri_with_params_and_metadata",
    ),
    pytest.param(
        BinaryContent(data=array([1, 2, 3]), mime_type="application/json", data_format="base64"), id="data_array"
    ),
]


def test_create_empty():
    binary = BinaryContent()
    assert binary.uri is None
    assert binary.data == b""
    assert binary.mime_type == "text/plain"
    assert binary.metadata == {}


def test_create_uri():
    binary = BinaryContent(uri="http://test_uri")
    assert str(binary.uri) == "http://test_uri/"


def test_create_data():
    binary = BinaryContent(data=b"test_data", mime_type="application/json")
    assert binary.mime_type == "application/json"
    assert binary.data == b"test_data"


def test_create_data_uri():
    binary = BinaryContent(data_uri="data:application/json;base64,dGVzdF9kYXRh")
    assert binary.mime_type == "application/json"
    assert binary.data.decode() == "test_data"


def test_create_data_uri_with_params():
    binary = BinaryContent(data_uri="data:image/jpeg;foo=bar;base64,dGVzdF9kYXRh")
    assert binary.metadata == {"foo": "bar"}


def test_create_data_uri_with_params_and_metadata():
    binary = BinaryContent(data_uri="data:image/jpeg;foo=bar;base64,dGVzdF9kYXRh", metadata={"bar": "baz"})
    assert binary.metadata == {"foo": "bar", "bar": "baz"}


def test_update_data():
    binary = BinaryContent()
    binary.data = b"test_data"
    binary.mime_type = "application/json"
    assert binary.mime_type == "application/json"
    assert binary.data == b"test_data"


def test_update_data_str():
    binary = BinaryContent()
    binary.data = "test_data"
    binary.mime_type = "application/json"
    assert binary.mime_type == "application/json"
    assert binary.data == b"test_data"


def test_update_existing_data():
    binary = BinaryContent(data_uri="data:image/jpeg;foo=bar;base64,dGVzdF9kYXRh", metadata={"bar": "baz"})
    assert binary._data_uri is not None
    binary._data_uri.data_format = None
    binary.data = "test_data"
    binary.data = b"test_data"
    assert binary.data == b"test_data"


def test_update_data_uri():
    binary = BinaryContent()
    binary.data_uri = "data:image/jpeg;foo=bar;base64,dGVzdF9kYXRh"
    assert binary.mime_type == "image/jpeg"
    assert binary.data.decode() == "test_data"
    assert binary.metadata == {"foo": "bar"}


def test_to_str_uri():
    binary = BinaryContent(uri="http://test_uri")
    assert str(binary) == "http://test_uri/"


def test_to_str_data():
    binary = BinaryContent(data=b"test_data", mime_type="image/jpeg", data_format="base64")
    assert str(binary) == "data:image/jpeg;base64,dGVzdF9kYXRh"


@pytest.mark.parametrize("binary", test_cases)
def test_element_roundtrip(binary):
    element = binary.to_element()
    new_image = BinaryContent.from_element(element)
    assert new_image == binary


@pytest.mark.parametrize("binary", test_cases)
def test_to_dict(binary):
    assert binary.to_dict() == {"type": "binary", "binary": {"uri": str(binary)}}


def test_can_read_with_data():
    """Test can_read property returns True when data is available."""
    binary = BinaryContent(data=b"test_data", mime_type="application/pdf")
    assert binary.can_read is True


def test_can_read_without_data():
    """Test can_read property returns False when no data is available."""
    binary = BinaryContent(uri="http://example.com/file.pdf")
    assert binary.can_read is False


def test_can_read_empty():
    """Test can_read property returns False for empty BinaryContent."""
    binary = BinaryContent()
    assert binary.can_read is False


def test_from_file_success():
    """Test from_file class method successfully creates BinaryContent from a file."""
    test_data = b"This is test file content"
    with tempfile.NamedTemporaryFile(delete=False) as temp_file:
        temp_file.write(test_data)
        temp_file_path = temp_file.name

    try:
        binary = BinaryContent.from_file(temp_file_path, mime_type="application/pdf")
        assert binary.data == test_data
        assert binary.mime_type == "application/pdf"
        assert binary.uri == temp_file_path
        assert binary.can_read is True
        # Verify data_string works (should be base64 encoded)
        assert binary.data_string == "VGhpcyBpcyB0ZXN0IGZpbGUgY29udGVudA=="
    finally:
        Path(temp_file_path).unlink()


def test_from_file_with_path_object():
    """Test from_file class method works with Path objects."""
    test_data = b"Path object test content"
    with tempfile.NamedTemporaryFile(delete=False) as temp_file:
        temp_file.write(test_data)
        temp_path = Path(temp_file.name)

    try:
        binary = BinaryContent.from_file(temp_path, mime_type="text/plain")
        assert binary.data == test_data
        assert binary.mime_type == "text/plain"
        assert binary.uri == str(temp_path)
        # Verify data_string works (should be base64 encoded)
        assert binary.data_string == "UGF0aCBvYmplY3QgdGVzdCBjb250ZW50"
    finally:
        temp_path.unlink()


def test_from_file_binary_data():
    """Test from_file handles binary data correctly without encoding errors."""
    # Test with actual binary PDF-like data
    test_data = b"%PDF-1.4\n%\xf6\xe4\xfc\xdf\n1 0 obj\n<<\n/Type /Catalog"
    with tempfile.NamedTemporaryFile(delete=False, suffix=".pdf") as temp_file:
        temp_file.write(test_data)
        temp_file_path = temp_file.name

    try:
        binary = BinaryContent.from_file(temp_file_path, mime_type="application/pdf")
        assert binary.data == test_data
        assert binary.mime_type == "application/pdf"
        assert binary.can_read is True
        # Should not raise Unicode decode error
        data_string = binary.data_string
        assert isinstance(data_string, str)
        assert len(data_string) > 0
    finally:
        Path(temp_file_path).unlink()


def test_from_file_nonexistent():
    """Test from_file raises FileNotFoundError for nonexistent files."""
    with pytest.raises(FileNotFoundError, match="File not found"):
        BinaryContent.from_file("/nonexistent/file.pdf")


def test_from_file_directory():
    """Test from_file raises ContentInitializationError for directories."""
    with (
        tempfile.TemporaryDirectory() as temp_dir,
        pytest.raises(ContentInitializationError, match="Path is not a file"),
    ):
        BinaryContent.from_file(temp_dir)


def test_write_to_file_default_no_overwrite():
    """Test write_to_file does not overwrite existing files by default."""
    test_data = b"new data"
    binary = BinaryContent(data=test_data, mime_type="text/plain")

    with tempfile.NamedTemporaryFile(delete=False) as temp_file:
        temp_file.write(b"old data")
        temp_file_path = temp_file.name

    try:
        with pytest.raises(FileExistsError, match="File already exists and overwrite is disabled"):
            binary.write_to_file(temp_file_path)
        # Verify original file was not modified
        assert Path(temp_file_path).read_bytes() == b"old data"
    finally:
        Path(temp_file_path).unlink()


def test_write_to_file_overwrite_true():
    """Test write_to_file with overwrite=True overwrites existing files."""
    test_data = b"new data"
    binary = BinaryContent(data=test_data, mime_type="text/plain")

    with tempfile.NamedTemporaryFile(delete=False) as temp_file:
        temp_file.write(b"old data")
        temp_file_path = temp_file.name

    try:
        binary.write_to_file(temp_file_path, overwrite=True)
        assert Path(temp_file_path).read_bytes() == test_data
    finally:
        Path(temp_file_path).unlink()


def test_write_to_file_overwrite_false_existing_file():
    """Test write_to_file with overwrite=False raises FileExistsError for existing files."""
    test_data = b"new data"
    binary = BinaryContent(data=test_data, mime_type="text/plain")

    with tempfile.NamedTemporaryFile(delete=False) as temp_file:
        temp_file.write(b"old data")
        temp_file_path = temp_file.name

    try:
        with pytest.raises(FileExistsError, match="File already exists and overwrite is disabled"):
            binary.write_to_file(temp_file_path, overwrite=False)
        # Verify original file was not modified
        assert Path(temp_file_path).read_bytes() == b"old data"
    finally:
        Path(temp_file_path).unlink()


def test_write_to_file_overwrite_false_new_file():
    """Test write_to_file with overwrite=False succeeds for new files."""
    test_data = b"test data"
    binary = BinaryContent(data=test_data, mime_type="text/plain")

    with tempfile.TemporaryDirectory() as temp_dir:
        temp_file_path = Path(temp_dir) / "new_file.txt"
        binary.write_to_file(temp_file_path, overwrite=False)
        assert temp_file_path.read_bytes() == test_data


def test_binary_content_raw_bytes_without_data_format():
    """Test BinaryContent with raw non-UTF8 bytes doesn't raise UnicodeDecodeError."""
    raw_bytes = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"
    content = BinaryContent(data=raw_bytes, mime_type="application/octet-stream")
    assert content.data_uri == "data:application/octet-stream;base64,iVBORw0KGgoAAAANSUhEUg=="
    assert content.data_string == "iVBORw0KGgoAAAANSUhEUg=="
    assert str(content) == "data:application/octet-stream;base64,iVBORw0KGgoAAAANSUhEUg=="
    element = content.to_element()
    assert element.text == "data:application/octet-stream;base64,iVBORw0KGgoAAAANSUhEUg=="


def test_audio_content_raw_bytes_without_data_format():
    """Test AudioContent with raw non-UTF8 bytes doesn't raise UnicodeDecodeError."""
    from semantic_kernel.contents.audio_content import AudioContent

    raw_audio = b"ID3\x03\x00\x00\x00\x00\x00\xff\xfb"
    audio = AudioContent(data=raw_audio, mime_type="audio/mp3")
    assert audio.data_uri.startswith("data:audio/mp3;base64,")
    assert str(audio).startswith("data:audio/mp3;base64,")
    element = audio.to_element()
    assert element.text.startswith("data:audio/mp3;base64,")


def test_binary_content_xml_unsafe_payload_prompt_roundtrip():
    """Test BinaryContent with control characters (e.g. b'\\x00\\x01') emits valid XML prompt."""
    from semantic_kernel.contents.chat_history import ChatHistory
    from semantic_kernel.contents.chat_message_content import ChatMessageContent

    raw_payload = b"\x00\x01\x02"
    content = BinaryContent(data=raw_payload, mime_type="application/octet-stream")
    assert content.data_uri == "data:application/octet-stream;base64,AAEC"

    msg = ChatMessageContent(role="user", items=[content])
    rendered = msg.to_prompt()
    assert "data:application/octet-stream;base64,AAEC" in rendered

    # Verify XML is well-formed and does not trigger ParseError in from_rendered_prompt
    history = ChatHistory.from_rendered_prompt(rendered)
    assert len(history.messages) == 1
    assert "data:application/octet-stream;base64,AAEC" in str(history.messages[0])


def test_binary_content_raw_bytes_then_plain_text_assignment():
    """Test assigning string to BinaryContent after initialization with raw bytes."""
    content = BinaryContent(data=b"\xff")
    assert content.data_uri == "data:text/plain;base64,/w=="

    # Update with plain string; must not fail with base64 decode error
    content.data = "plain text"
    assert content.data == b"plain text"
    assert content.data_uri == "data:text/plain;,plain text"


def test_audio_and_binary_content_raw_utf8_bytes_encoded_as_base64():
    """Test raw binary bytes that happen to be valid UTF-8 still encode as base64, while string updates stay plain."""
    from semantic_kernel.contents.audio_content import AudioContent

    audio = AudioContent(data=b"audio data", mime_type="audio/wav")
    assert audio.data_string == "YXVkaW8gZGF0YQ=="
    assert audio.data_uri == "data:audio/wav;base64,YXVkaW8gZGF0YQ=="

    audio.data = "plain text"
    assert audio.data == b"plain text"
    assert audio.data_string == "plain text"
    assert audio.data_uri == "data:audio/wav;,plain text"

    content = BinaryContent(data=b"valid utf8 bytes", mime_type="application/octet-stream")
    assert content.data_string == "dmFsaWQgdXRmOCBieXRlcw=="
    assert content.data_uri == "data:application/octet-stream;base64,dmFsaWQgdXRmOCBieXRlcw=="
