# Copyright (c) Microsoft. All rights reserved.

import pytest

from semantic_kernel.contents.chat_message_content import ChatMessageContent
from semantic_kernel.contents.function_call_content import FunctionCallContent
from semantic_kernel.contents.function_result_content import FunctionResultContent
from semantic_kernel.contents.history_reducer.chat_history_reducer_utils import (
    SUMMARY_METADATA_KEY,
    contains_function_call_or_result,
    extract_range,
    get_call_result_pairs,
    locate_safe_reduction_index,
    locate_summarization_boundary,
)
from semantic_kernel.contents.text_content import TextContent
from semantic_kernel.contents.utils.author_role import AuthorRole


@pytest.fixture
def chat_messages_with_pairs():
    msgs = []

    # 1) Summary message at index 0 (system)
    msg_summary = ChatMessageContent(role=AuthorRole.SYSTEM, content="Summary so far.")
    msg_summary.metadata[SUMMARY_METADATA_KEY] = True
    msgs.append(msg_summary)

    # 2) Normal user message
    msgs.append(ChatMessageContent(role=AuthorRole.USER, content="User says hello."))

    # 3) Function call (call ID = "call1")
    msg_func_call_1 = ChatMessageContent(role=AuthorRole.ASSISTANT, content="Function call #1")
    func_call_content_1 = FunctionCallContent(id="call1", function_name="funcA", arguments={"param": "valA"})
    msg_func_call_1.items.append(func_call_content_1)
    msgs.append(msg_func_call_1)

    # 4) Function result for call1
    msg_func_result_1 = ChatMessageContent(role=AuthorRole.ASSISTANT, content="Result for call #1")
    func_result_content_1 = FunctionResultContent(id="call1", content="Function #1 result text")
    msg_func_result_1.items.append(func_result_content_1)
    msgs.append(msg_func_result_1)

    # 5) Another user message
    msgs.append(ChatMessageContent(role=AuthorRole.USER, content="Another user message."))

    # 6) Another function call (call ID = "call2")
    msg_func_call_2 = ChatMessageContent(role=AuthorRole.ASSISTANT, content="Function call #2")
    func_call_content_2 = FunctionCallContent(id="call2", function_name="funcB", arguments={"param": "valB"})
    msg_func_call_2.items.append(func_call_content_2)
    msgs.append(msg_func_call_2)

    # 7) Another user message (no result yet for "call2")
    msgs.append(ChatMessageContent(role=AuthorRole.USER, content="Wait, function result not yet?"))

    # 8) Unrelated function result (call ID = "callX" doesn't match any prior call)
    msg_func_result_x = ChatMessageContent(role=AuthorRole.ASSISTANT, content="Result for unknown call")
    func_result_content_x = FunctionResultContent(id="callX", content="No matching call.")
    msg_func_result_x.items.append(func_result_content_x)
    msgs.append(msg_func_result_x)

    # 9) Function result for call2
    msg_func_result_2 = ChatMessageContent(role=AuthorRole.ASSISTANT, content="Result for call #2")
    func_result_content_2 = FunctionResultContent(id="call2", content="Function #2 result text")
    msg_func_result_2.items.append(func_result_content_2)
    msgs.append(msg_func_result_2)

    return msgs


def test_get_call_result_pairs_fixture_has_pairs(chat_messages_with_pairs):
    """
    Since 'chat_messages_with_pairs' includes function calls with IDs,
    we expect pairs. Specifically:
      - (2,3) for call1
      - (5,8) for call2
    """
    pairs = get_call_result_pairs(chat_messages_with_pairs)
    assert (2, 3) in pairs, "Expected pair for (call1) in indexes (2,3)."
    assert (5, 8) in pairs, "Expected pair for (call2) in indexes (5,8)."
    assert len(pairs) == 2, "Fixture should produce exactly two matched call->result pairs."


@pytest.mark.parametrize(
    "message_items,expected",
    [
        ([], False),
        ([FunctionCallContent(function_name="funcA", arguments={})], True),
        ([FunctionResultContent(id="test", content="Result")], True),
    ],
)
def test_contains_function_call_or_result(message_items, expected):
    msg = ChatMessageContent(role=AuthorRole.USER, content="Test")
    msg.items.extend(message_items)
    assert contains_function_call_or_result(msg) == expected


def test_extract_range_preserve_pairs(chat_messages_with_pairs):
    """
    Tests that extract_range with preserve_pairs=True keeps or skips
    call/result pairs together. We'll slice from index=2 to index=9
    in the updated fixture.
    """
    extracted = extract_range(
        chat_messages_with_pairs,
        start=2,
        end=9,  # exclusive of index=9
        preserve_pairs=True,
    )

    # Indices in range(2..9) => 2,3,4,5,6,7,8
    # The code should preserve both pairs if they're fully in the slice.
    # Pairs are (2,3) and (5,8). They are indeed fully inside [2..9).
    # So we expect to keep them plus indices 4,6,7. That totals 7 messages.
    assert len(extracted) == 7

    # Instead of asserting exact positional equality, just check we
    # have the same set of messages from 2..9 (no duplicates or omissions).
    expected_slice = chat_messages_with_pairs[2:9]  # indexes 2..8
    assert set(extracted) == set(expected_slice), "Expected messages 2..8 to be returned."


def test_extract_range_preserve_pairs_call_outside_slice(chat_messages_with_pairs):
    """
    If a function call is outside the start/end range but the result is inside,
    we do NOT have to preserve that pair since it's partially out of range.
    We'll pick start=4, end=9 => indices 4..8.
    """
    extracted = extract_range(chat_messages_with_pairs, start=4, end=9, preserve_pairs=True)

    # Indices in range(4..9) => 4,5,6,7,8
    # Pairs: (2,3) is outside, (5,8) is fully inside. So (5,8) is kept together.
    # The final set of messages is [4,5,6,7,8] => 5 total.
    assert len(extracted) == 5

    expected_slice = chat_messages_with_pairs[4:9]  # indexes 4..8
    assert set(extracted) == set(expected_slice), "Expected messages 4..8 to be returned."

    # (2,3) do not appear, and that's correct since they're outside this slice.


def test_locate_summarization_boundary_empty():
    # Edge case: empty history => boundary = 0
    empty_history = []
    assert locate_summarization_boundary(empty_history) == 0


def test_locate_safe_reduction_index_multiple_calls(chat_messages_with_pairs):
    """
    If we set a small target_count, the code will attempt to find a safe
    reduction index that doesn't orphan a function call/result pair.
    """
    total_count = len(chat_messages_with_pairs)  # 9
    target_count = 4
    idx = locate_safe_reduction_index(
        chat_messages_with_pairs,
        target_count=target_count,
        threshold_count=0,
        offset_count=0,
    )
    # We expect a valid index because total_count (9) > target_count (4).
    assert idx is not None and 0 < idx < total_count

    # Verify that from idx onward, we haven't split a matched call->result pair.
    pairs = get_call_result_pairs(chat_messages_with_pairs)
    for call_i, result_i in pairs:
        if call_i >= idx:
            # If the call is in the reduced set, the result must be in the reduced set:
            assert result_i >= idx
        if result_i >= idx:
            # If the result is in the reduced set, the call must be in the reduced set:
            assert call_i >= idx


def test_locate_safe_reduction_index_high_offset(chat_messages_with_pairs):
    """
    If offset_count is large, we might not be able to reduce. Then the function
    can return None if no valid reduction can be found after skipping the offset.
    """
    target_count = 3
    threshold_count = 0
    offset_count = 5

    idx = locate_safe_reduction_index(
        chat_messages_with_pairs,
        target_count=target_count,
        threshold_count=threshold_count,
        offset_count=offset_count,
    )

    # Possibly None if we cannot reduce after skipping the first 5 messages.
    if idx is not None:
        # Then it must be >= offset_count
        assert idx >= offset_count
    else:
        # It's fine if it returns None, meaning no valid safe reduction was found.
        pass


def test_locate_safe_reduction_index_tool_role_without_function_result_content():
    """Regression test: TOOL role messages without FunctionResultContent in items
    must still be recognized as part of a tool call/result pair.

    This prevents orphaning tool results when the TOOL message only contains
    text content (no FunctionResultContent item).
    """
    msgs = [
        ChatMessageContent(role=AuthorRole.USER, content="Hello"),
    ]
    # Assistant with tool call
    msg_call = ChatMessageContent(role=AuthorRole.ASSISTANT, content="")
    msg_call.items.append(FunctionCallContent(id="call1", function_name="myTool", arguments={"x": 1}))
    msgs.append(msg_call)

    # Tool result as role=TOOL but with plain text content only
    msgs.append(ChatMessageContent(role=AuthorRole.TOOL, content="Tool result here"))

    msgs.append(ChatMessageContent(role=AuthorRole.USER, content="Thanks"))
    msgs.append(ChatMessageContent(role=AuthorRole.ASSISTANT, content="You are welcome"))

    idx = locate_safe_reduction_index(msgs, target_count=3, threshold_count=0)
    assert idx is not None

    # The tool call (index 1) must be included if tool result (index 2) is included
    kept_indices = list(range(idx, len(msgs)))
    has_tool_role = any(msgs[i].role == AuthorRole.TOOL for i in kept_indices)
    has_tool_call = any(any(isinstance(it, FunctionCallContent) for it in msgs[i].items) for i in kept_indices)

    if has_tool_role:
        assert has_tool_call, (
            f"Tool result at index 2 was kept but tool call at index 1 was dropped. "
            f"Kept indices: {kept_indices}, reduction index: {idx}"
        )


def _assert_every_call_has_later_result(messages: list[ChatMessageContent]) -> None:
    """Assert that every FunctionCallContent in messages has a matching FunctionResultContent later in messages."""
    for idx, msg in enumerate(messages):
        later_result_ids = {
            item.id
            for later_msg in messages[idx + 1 :]
            for item in later_msg.items
            if isinstance(item, FunctionResultContent) and item.id is not None
        }
        for item in msg.items:
            if isinstance(item, FunctionCallContent):
                assert item.id is not None and item.id in later_result_ids, (
                    f"FunctionCallContent(id={item.id!r}) at index {idx} has no matching FunctionResultContent later"
                )


def test_extract_range_parallel_tool_calls_filter_partial_result():
    """Regression test for #14485: filtering out only one of several parallel tool results
    must keep the kept pair and strip only the excluded FunctionCallContent on a copy.
    """
    msg_user = ChatMessageContent(role=AuthorRole.USER, content="weather?")
    msg_assistant = ChatMessageContent(
        role=AuthorRole.ASSISTANT,
        items=[
            FunctionCallContent(id="call_paris", name="get_weather", arguments='{"city":"Paris"}'),
            FunctionCallContent(id="call_tokyo", name="get_weather", arguments='{"city":"Tokyo"}'),
        ],
    )
    msg_paris_result = ChatMessageContent(
        role=AuthorRole.TOOL,
        items=[FunctionResultContent(id="call_paris", name="get_weather", result="15C")],
    )
    msg_tokyo_result = ChatMessageContent(
        role=AuthorRole.TOOL,
        items=[FunctionResultContent(id="call_tokyo", name="get_weather", result="22C")],
    )
    msg_done = ChatMessageContent(role=AuthorRole.ASSISTANT, content="done")
    history = [msg_user, msg_assistant, msg_paris_result, msg_tokyo_result, msg_done]

    # Filter out only the Tokyo result (e.g. moderation or specific error filter)
    filter_func = lambda m: m is msg_tokyo_result  # noqa: E731

    extracted = extract_range(history, start=0, end=len(history), filter_func=filter_func, preserve_pairs=True)

    assert len(extracted) == 4
    assert extracted[0] is msg_user
    assert extracted[1] is not msg_assistant
    assert extracted[1].role == AuthorRole.ASSISTANT
    assert [item.id for item in extracted[1].items] == ["call_paris"]
    assert [item.id for item in msg_assistant.items] == ["call_paris", "call_tokyo"]
    assert extracted[2] is msg_paris_result
    assert msg_tokyo_result not in extracted, "Filtered Tokyo tool result must be excluded"
    assert extracted[3] is msg_done
    _assert_every_call_has_later_result(extracted)


def test_extract_range_parallel_tool_calls_preserves_chronological_order():
    """Regression test: parallel tool call results must preserve their natural chronological order."""
    msg_user = ChatMessageContent(role=AuthorRole.USER, content="weather?")
    msg_assistant = ChatMessageContent(
        role=AuthorRole.ASSISTANT,
        items=[
            FunctionCallContent(id="call_paris", name="get_weather", arguments='{"city":"Paris"}'),
            FunctionCallContent(id="call_tokyo", name="get_weather", arguments='{"city":"Tokyo"}'),
        ],
    )
    msg_paris_result = ChatMessageContent(
        role=AuthorRole.TOOL,
        items=[FunctionResultContent(id="call_paris", name="get_weather", result="15C")],
    )
    msg_tokyo_result = ChatMessageContent(
        role=AuthorRole.TOOL,
        items=[FunctionResultContent(id="call_tokyo", name="get_weather", result="22C")],
    )
    msg_done = ChatMessageContent(role=AuthorRole.ASSISTANT, content="done")
    history = [msg_user, msg_assistant, msg_paris_result, msg_tokyo_result, msg_done]

    extracted = extract_range(history, start=0, end=len(history), preserve_pairs=True)

    assert extracted == [msg_user, msg_assistant, msg_paris_result, msg_tokyo_result, msg_done]
    _assert_every_call_has_later_result(extracted)


def test_extract_range_parallel_tool_calls_filter_call_message_drops_all_results():
    """Regression test: filtering the call message drops all of its paired parallel results."""
    msg_user = ChatMessageContent(role=AuthorRole.USER, content="weather?")
    msg_assistant = ChatMessageContent(
        role=AuthorRole.ASSISTANT,
        items=[
            FunctionCallContent(id="call_paris", name="get_weather", arguments='{"city":"Paris"}'),
            FunctionCallContent(id="call_tokyo", name="get_weather", arguments='{"city":"Tokyo"}'),
        ],
    )
    msg_paris_result = ChatMessageContent(
        role=AuthorRole.TOOL,
        items=[FunctionResultContent(id="call_paris", name="get_weather", result="15C")],
    )
    msg_tokyo_result = ChatMessageContent(
        role=AuthorRole.TOOL,
        items=[FunctionResultContent(id="call_tokyo", name="get_weather", result="22C")],
    )
    msg_done = ChatMessageContent(role=AuthorRole.ASSISTANT, content="done")
    history = [msg_user, msg_assistant, msg_paris_result, msg_tokyo_result, msg_done]

    filter_func = lambda m: m is msg_assistant  # noqa: E731

    extracted = extract_range(history, start=0, end=len(history), filter_func=filter_func, preserve_pairs=True)

    assert msg_assistant not in extracted
    assert msg_paris_result not in extracted
    assert msg_tokyo_result not in extracted
    assert extracted == [msg_user, msg_done]
    _assert_every_call_has_later_result(extracted)


def test_extract_range_parallel_tool_calls_filter_all_results_drops_call_message():
    """Regression test: filtering all parallel results drops the call message to preserve pairs."""
    msg_user = ChatMessageContent(role=AuthorRole.USER, content="weather?")
    msg_assistant = ChatMessageContent(
        role=AuthorRole.ASSISTANT,
        items=[
            FunctionCallContent(id="call_paris", name="get_weather", arguments='{"city":"Paris"}'),
            FunctionCallContent(id="call_tokyo", name="get_weather", arguments='{"city":"Tokyo"}'),
        ],
    )
    msg_paris_result = ChatMessageContent(
        role=AuthorRole.TOOL,
        items=[FunctionResultContent(id="call_paris", name="get_weather", result="15C")],
    )
    msg_tokyo_result = ChatMessageContent(
        role=AuthorRole.TOOL,
        items=[FunctionResultContent(id="call_tokyo", name="get_weather", result="22C")],
    )
    msg_done = ChatMessageContent(role=AuthorRole.ASSISTANT, content="done")
    history = [msg_user, msg_assistant, msg_paris_result, msg_tokyo_result, msg_done]

    filter_func = lambda m: m in (msg_paris_result, msg_tokyo_result)  # noqa: E731

    extracted = extract_range(history, start=0, end=len(history), filter_func=filter_func, preserve_pairs=True)

    assert msg_assistant not in extracted
    assert msg_paris_result not in extracted
    assert msg_tokyo_result not in extracted
    assert extracted == [msg_user, msg_done]
    _assert_every_call_has_later_result(extracted)


def test_extract_range_multiple_results_in_single_message():
    """Regression test: when a single TOOL message holds multiple FunctionResultContent items,
    extract_range preserves them without duplicate entries.
    """
    msg_user = ChatMessageContent(role=AuthorRole.USER, content="weather?")
    msg_assistant = ChatMessageContent(
        role=AuthorRole.ASSISTANT,
        items=[
            FunctionCallContent(id="call_paris", name="get_weather", arguments='{"city":"Paris"}'),
            FunctionCallContent(id="call_tokyo", name="get_weather", arguments='{"city":"Tokyo"}'),
        ],
    )
    msg_tool_multi = ChatMessageContent(
        role=AuthorRole.TOOL,
        items=[
            FunctionResultContent(id="call_paris", name="get_weather", result="15C"),
            FunctionResultContent(id="call_tokyo", name="get_weather", result="22C"),
        ],
    )
    msg_done = ChatMessageContent(role=AuthorRole.ASSISTANT, content="done")
    history = [msg_user, msg_assistant, msg_tool_multi, msg_done]

    extracted = extract_range(history, start=0, end=len(history), preserve_pairs=True)

    assert extracted == [msg_user, msg_assistant, msg_tool_multi, msg_done]
    _assert_every_call_has_later_result(extracted)


def test_extract_range_parallel_tool_calls_filter_partial_preserves_non_call_items_and_metadata():
    """When stripping filtered calls from an assistant message copy, non-call items and metadata stay intact."""
    msg_user = ChatMessageContent(role=AuthorRole.USER, content="weather?")
    msg_assistant = ChatMessageContent(
        role=AuthorRole.ASSISTANT,
        content="Checking both cities.",
        name="weather_bot",
        metadata={"trace": "abc"},
        items=[
            FunctionCallContent(id="call_paris", name="get_weather", arguments='{"city":"Paris"}'),
            FunctionCallContent(id="call_tokyo", name="get_weather", arguments='{"city":"Tokyo"}'),
        ],
    )
    msg_paris_result = ChatMessageContent(
        role=AuthorRole.TOOL,
        items=[FunctionResultContent(id="call_paris", name="get_weather", result="15C")],
    )
    msg_tokyo_result = ChatMessageContent(
        role=AuthorRole.TOOL,
        items=[FunctionResultContent(id="call_tokyo", name="get_weather", result="22C")],
    )
    history = [msg_user, msg_assistant, msg_paris_result, msg_tokyo_result]

    def filter_func(m: ChatMessageContent) -> bool:
        return m is msg_tokyo_result

    extracted = extract_range(history, start=0, end=len(history), filter_func=filter_func, preserve_pairs=True)

    assert len(extracted) == 3
    copied_assistant = extracted[1]
    assert copied_assistant is not msg_assistant
    assert copied_assistant.content == "Checking both cities."
    assert copied_assistant.name == "weather_bot"
    assert copied_assistant.metadata == {"trace": "abc"}
    kept_call_ids = [item.id for item in copied_assistant.items if isinstance(item, FunctionCallContent)]
    assert kept_call_ids == ["call_paris"]
    orig_call_ids = [item.id for item in msg_assistant.items if isinstance(item, FunctionCallContent)]
    assert orig_call_ids == ["call_paris", "call_tokyo"]
    assert extracted[2] is msg_paris_result
    _assert_every_call_has_later_result(extracted)


def test_extract_range_multiple_results_in_single_message_with_sibling_filtered():
    """Filtering one tool result message keeps all kept calls from a multi-result sibling message once."""
    msg_user = ChatMessageContent(role=AuthorRole.USER, content="weather?")
    msg_assistant = ChatMessageContent(
        role=AuthorRole.ASSISTANT,
        items=[
            FunctionCallContent(id="call_paris", name="get_weather", arguments='{"city":"Paris"}'),
            FunctionCallContent(id="call_tokyo", name="get_weather", arguments='{"city":"Tokyo"}'),
            FunctionCallContent(id="call_oslo", name="get_weather", arguments='{"city":"Oslo"}'),
        ],
    )
    msg_tool_multi = ChatMessageContent(
        role=AuthorRole.TOOL,
        items=[
            FunctionResultContent(id="call_paris", name="get_weather", result="15C"),
            FunctionResultContent(id="call_tokyo", name="get_weather", result="22C"),
        ],
    )
    msg_oslo_result = ChatMessageContent(
        role=AuthorRole.TOOL,
        items=[FunctionResultContent(id="call_oslo", name="get_weather", result="10C")],
    )
    history = [msg_user, msg_assistant, msg_tool_multi, msg_oslo_result]

    def filter_func(m: ChatMessageContent) -> bool:
        return m is msg_oslo_result

    extracted = extract_range(history, start=0, end=len(history), filter_func=filter_func, preserve_pairs=True)

    assert len(extracted) == 3
    assert [item.id for item in extracted[1].items] == ["call_paris", "call_tokyo"]
    assert extracted[2] is msg_tool_multi
    _assert_every_call_has_later_result(extracted)


def test_extract_range_parallel_tool_calls_with_results_past_end():
    """Calls whose results are filtered or past end must not leave unresponded FunctionCallContent items."""
    msg_user = ChatMessageContent(role=AuthorRole.USER, content="weather?")
    msg_assistant = ChatMessageContent(
        role=AuthorRole.ASSISTANT,
        items=[
            FunctionCallContent(id="call_paris", name="get_weather", arguments='{"city":"Paris"}'),
            FunctionCallContent(id="call_tokyo", name="get_weather", arguments='{"city":"Tokyo"}'),
        ],
    )
    msg_paris_result = ChatMessageContent(
        role=AuthorRole.TOOL,
        items=[FunctionResultContent(id="call_paris", name="get_weather", result="15C")],
    )
    msg_tokyo_result = ChatMessageContent(
        role=AuthorRole.TOOL,
        items=[FunctionResultContent(id="call_tokyo", name="get_weather", result="22C")],
    )
    history = [msg_user, msg_assistant, msg_paris_result, msg_tokyo_result]

    def filter_paris(m: ChatMessageContent) -> bool:
        return m is msg_paris_result

    # Every in-range result filtered while call_tokyo result lies past end: drop the call message.
    extracted_all_in_range_filtered = extract_range(
        history, start=0, end=3, filter_func=filter_paris, preserve_pairs=True
    )
    assert extracted_all_in_range_filtered == [msg_user]
    _assert_every_call_has_later_result(extracted_all_in_range_filtered)

    # Partial slice ending before call_tokyo result: strip call_tokyo on copy, keep call_paris pair.
    extracted_partial_slice = extract_range(history, start=0, end=3, preserve_pairs=True)
    assert len(extracted_partial_slice) == 3
    assert extracted_partial_slice[0] is msg_user
    assert [item.id for item in extracted_partial_slice[1].items] == ["call_paris"]
    assert extracted_partial_slice[2] is msg_paris_result
    _assert_every_call_has_later_result(extracted_partial_slice)

    # Slice ending before all results: drop the call message.
    extracted_no_results_in_slice = extract_range(history, start=0, end=2, preserve_pairs=True)
    assert extracted_no_results_in_slice == [msg_user]
    _assert_every_call_has_later_result(extracted_no_results_in_slice)


def test_extract_range_all_results_outside_slice_or_filtered_keeps_non_call_text():
    """When all results are outside [start, end) or filtered, strip unpaired calls but keep remaining text."""
    msg_user = ChatMessageContent(role=AuthorRole.USER, content="weather?")
    msg_assistant = ChatMessageContent(
        role=AuthorRole.ASSISTANT,
        items=[
            TextContent(text="Checking the weather"),
            FunctionCallContent(id="call_paris", name="get_weather", arguments='{"city":"Paris"}'),
        ],
    )
    msg_paris_result = ChatMessageContent(
        role=AuthorRole.TOOL,
        items=[FunctionResultContent(id="call_paris", name="get_weather", result="15C")],
    )
    history = [msg_user, msg_assistant, msg_paris_result]

    # Partial slice ending just before the tool result.
    extracted_partial = extract_range(history, start=0, end=2, preserve_pairs=True)
    assert len(extracted_partial) == 2
    assert extracted_partial[0] is msg_user
    assert extracted_partial[1] is not msg_assistant
    assert len(extracted_partial[1].items) == 1
    assert isinstance(extracted_partial[1].items[0], TextContent)
    assert extracted_partial[1].items[0].text == "Checking the weather"
    assert len(msg_assistant.items) == 2  # Original history message is not mutated
    _assert_every_call_has_later_result(extracted_partial)

    # All results filtered out.
    extracted_filtered = extract_range(
        history, start=0, end=len(history), filter_func=lambda m: m is msg_paris_result, preserve_pairs=True
    )
    assert len(extracted_filtered) == 2
    assert extracted_filtered[0] is msg_user
    assert len(extracted_filtered[1].items) == 1
    assert isinstance(extracted_filtered[1].items[0], TextContent)
    assert extracted_filtered[1].items[0].text == "Checking the weather"
    _assert_every_call_has_later_result(extracted_filtered)


def test_extract_range_preserves_interleaved_message_order():
    """Results must stay at their original positions relative to unrelated messages."""
    msg_assistant = ChatMessageContent(
        role=AuthorRole.ASSISTANT,
        items=[
            FunctionCallContent(id="call_a", name="get_weather", arguments='{"city":"Paris"}'),
            FunctionCallContent(id="call_b", name="get_weather", arguments='{"city":"Tokyo"}'),
        ],
    )
    msg_result_a = ChatMessageContent(
        role=AuthorRole.TOOL,
        items=[FunctionResultContent(id="call_a", name="get_weather", result="15C")],
    )
    msg_user = ChatMessageContent(role=AuthorRole.USER, content="also check London")
    msg_result_b = ChatMessageContent(
        role=AuthorRole.TOOL,
        items=[FunctionResultContent(id="call_b", name="get_weather", result="22C")],
    )
    history = [msg_assistant, msg_result_a, msg_user, msg_result_b]

    extracted = extract_range(history, start=0, end=len(history), preserve_pairs=True)
    assert extracted == [msg_assistant, msg_result_a, msg_user, msg_result_b]
    _assert_every_call_has_later_result(extracted)
