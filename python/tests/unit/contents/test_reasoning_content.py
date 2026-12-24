# Copyright (c) Microsoft. All rights reserved.

from xml.etree.ElementTree import Element  # nosec

import pytest

from semantic_kernel.contents.reasoning_content import ReasoningContent
from semantic_kernel.contents.streaming_reasoning_content import StreamingReasoningContent
from semantic_kernel.exceptions.content_exceptions import ContentAdditionException, ContentInitializationError


def test_reasoning_content_str():
    assert str(ReasoningContent(text="thinking")) == "thinking"
    assert str(ReasoningContent()) == ""


def test_reasoning_content_to_dict():
    assert ReasoningContent(text="thinking").to_dict() == {"type": "reasoning", "text": "thinking"}
    assert ReasoningContent().to_dict() == {"type": "reasoning", "text": ""}


def test_reasoning_content_xml_round_trip():
    element = ReasoningContent(text="thinking").to_element()

    assert element.tag == ReasoningContent.tag
    assert element.text == "thinking"
    assert ReasoningContent.from_element(element).text == "thinking"


def test_reasoning_content_from_element_without_text():
    element = Element(ReasoningContent.tag)

    assert ReasoningContent.from_element(element).text == ""


def test_reasoning_content_from_element_wrong_tag():
    with pytest.raises(ContentInitializationError, match="Element tag is not"):
        ReasoningContent.from_element(Element("other"))


def test_streaming_reasoning_content_bytes():
    assert bytes(StreamingReasoningContent(choice_index=0, text="thinking")) == b"thinking"
    assert bytes(StreamingReasoningContent(choice_index=0)) == b""


def test_streaming_reasoning_content_add_combines_text_and_metadata():
    chunk1 = StreamingReasoningContent(choice_index=0, text="Let me ", metadata={"id": "r1"})
    chunk2 = StreamingReasoningContent(choice_index=0, text="think.", metadata={"status": "done"})

    combined = chunk1 + chunk2

    assert isinstance(combined, StreamingReasoningContent)
    assert combined.text == "Let me think."
    assert combined.choice_index == 0
    assert combined.metadata == {"id": "r1", "status": "done"}
    assert chunk1.text == "Let me "


def test_streaming_reasoning_content_add_handles_missing_text():
    chunk1 = StreamingReasoningContent(choice_index=0)
    chunk2 = StreamingReasoningContent(choice_index=0, text="think.")

    assert (chunk1 + chunk2).text == "think."
    assert (chunk2 + chunk1).text == "think."


def test_streaming_reasoning_content_add_merges_inner_content():
    chunk1 = StreamingReasoningContent(choice_index=0, text="a", inner_content={"part": 1})
    chunk2 = StreamingReasoningContent(choice_index=0, text="b", inner_content={"part": 2})

    assert (chunk1 + chunk2).inner_content == [{"part": 1}, {"part": 2}]


def test_streaming_reasoning_content_add_non_streaming_reasoning_content():
    chunk = StreamingReasoningContent(choice_index=0, text="a")

    combined = chunk + ReasoningContent(text="b")

    assert isinstance(combined, StreamingReasoningContent)
    assert combined.text == "ab"


def test_streaming_reasoning_content_add_different_choice_index():
    chunk1 = StreamingReasoningContent(choice_index=0, text="a")
    chunk2 = StreamingReasoningContent(choice_index=1, text="b")

    with pytest.raises(ContentAdditionException, match="different choice_index"):
        chunk1 + chunk2


def test_streaming_reasoning_content_add_different_ai_model_id():
    chunk1 = StreamingReasoningContent(choice_index=0, text="a", ai_model_id="model-a")
    chunk2 = StreamingReasoningContent(choice_index=0, text="b", ai_model_id="model-b")

    with pytest.raises(ContentAdditionException, match="different ai_model_id"):
        chunk1 + chunk2
