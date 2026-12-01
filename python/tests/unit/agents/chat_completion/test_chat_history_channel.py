# Copyright (c) Microsoft. All rights reserved.

from collections.abc import AsyncIterable
from unittest.mock import AsyncMock

import pytest

from semantic_kernel.agents import ChatCompletionAgent
from semantic_kernel.agents.agent import AgentResponseItem
from semantic_kernel.agents.channels.chat_history_channel import ChatHistoryChannel
from semantic_kernel.agents.group_chat.agent_group_chat import AgentGroupChat
from semantic_kernel.connectors.ai.prompt_execution_settings import PromptExecutionSettings
from semantic_kernel.contents.chat_message_content import ChatMessageContent
from semantic_kernel.contents.file_reference_content import FileReferenceContent
from semantic_kernel.contents.function_result_content import FunctionResultContent
from semantic_kernel.contents.history_reducer.chat_history_summarization_reducer import ChatHistorySummarizationReducer
from semantic_kernel.contents.history_reducer.chat_history_truncation_reducer import ChatHistoryTruncationReducer
from semantic_kernel.contents.streaming_chat_message_content import StreamingChatMessageContent
from semantic_kernel.contents.streaming_file_reference_content import StreamingFileReferenceContent
from semantic_kernel.contents.utils.author_role import AuthorRole


@pytest.fixture
def chat_history_channel() -> ChatHistoryChannel:
    from semantic_kernel.agents.chat_completion.chat_completion_agent import ChatHistoryAgentThread

    ChatHistoryChannel.model_rebuild()

    thread = ChatHistoryAgentThread()

    return ChatHistoryChannel(thread=thread)


class MockChatHistoryHandler:
    """Mock agent to test chat history handling"""

    async def invoke(self, history: list[ChatMessageContent]) -> AsyncIterable[ChatMessageContent]:
        for message in history:
            yield ChatMessageContent(role=AuthorRole.SYSTEM, content=f"Processed: {message.content}")

    async def invoke_stream(self, history: list[ChatMessageContent]) -> AsyncIterable[ChatMessageContent]:
        for message in history:
            yield ChatMessageContent(role=AuthorRole.SYSTEM, content=f"Processed: {message.content}")

    async def reduce_history(self, history: list[ChatMessageContent]) -> list[ChatMessageContent]:
        return history


class MockNonChatHistoryHandler:
    """Mock agent to test incorrect instance handling."""

    id: str = "mock_non_chat_history_handler"


class AsyncIterableMock:
    def __init__(self, async_gen):
        self.async_gen = async_gen

    def __aiter__(self):
        return self.async_gen()


@pytest.mark.parametrize("streaming", [False, True])
async def test_group_chat_starts_without_messages(kernel_with_ai_service, streaming):
    kernel, service = kernel_with_ai_service
    service.get_chat_message_contents.return_value = [ChatMessageContent(role=AuthorRole.ASSISTANT, content="Hello")]

    async def stream_response(*args, **kwargs):
        yield [StreamingChatMessageContent(role=AuthorRole.ASSISTANT, content="Hello", choice_index=0)]

    service.get_streaming_chat_message_contents.side_effect = stream_response
    agent = ChatCompletionAgent(kernel=kernel, name="Greeter", instructions="Greet the user.")
    group = AgentGroupChat(agents=[agent])

    responses = group.invoke_stream(agent) if streaming else group.invoke(agent)
    messages = [message async for message in responses]

    assert "".join(message.content for message in messages) == "Hello"
    assert group.history.messages[-1].content == "Hello"


@pytest.mark.parametrize("initial_message_count", [0, 1, 2])
@pytest.mark.parametrize("repeat_reply", [False, True])
async def test_group_chat_retains_consecutive_streamed_replies(
    kernel_with_ai_service, initial_message_count, repeat_reply
):
    kernel, service = kernel_with_ai_service
    replies = ["First reply", "First reply" if repeat_reply else "Second reply"]
    reply_iterator = iter(replies)

    async def stream_response(*args, **kwargs):
        reply = next(reply_iterator)
        yield [StreamingChatMessageContent(role=AuthorRole.ASSISTANT, content=reply[:5], choice_index=0)]
        yield [StreamingChatMessageContent(role=AuthorRole.ASSISTANT, content=reply[5:], choice_index=0)]

    service.get_streaming_chat_message_contents.side_effect = stream_response
    agent = ChatCompletionAgent(kernel=kernel, name="Greeter", instructions="Greet the user.")
    group = AgentGroupChat(agents=[agent])
    expected_history = [f"Input {index}" for index in range(initial_message_count)]
    for message in expected_history:
        await group.add_chat_message(message)

    for reply in replies:
        chunks = [message async for message in group.invoke_stream(agent)]
        assert "".join(message.content for message in chunks) == reply
        expected_history.append(reply)
        assert [message.content for message in group.history.messages] == expected_history


@pytest.mark.parametrize("initial_message_count", [0, 1, 4])
@pytest.mark.parametrize("target_count", [1, 2])
@pytest.mark.parametrize("repeat_reply", [False, True])
@pytest.mark.parametrize("summarize", [False, True])
async def test_streamed_channel_retains_new_replies_when_thread_history_shrinks(
    kernel_with_ai_service, initial_message_count, target_count, repeat_reply, summarize
):
    kernel, service = kernel_with_ai_service
    replies = ["First reply", "First reply" if repeat_reply else "Second reply"]
    reply_iterator = iter(replies)

    async def stream_response(*args, **kwargs):
        reply = next(reply_iterator)
        yield [StreamingChatMessageContent(role=AuthorRole.ASSISTANT, content=reply[:5], choice_index=0)]
        yield [StreamingChatMessageContent(role=AuthorRole.ASSISTANT, content=reply[5:], choice_index=0)]

    service.get_streaming_chat_message_contents.side_effect = stream_response

    async def summarize_response(*args, **kwargs):
        return ChatMessageContent(role=AuthorRole.ASSISTANT, content="Internal summary")

    service.get_chat_message_content = AsyncMock(side_effect=summarize_response)
    history = (
        ChatHistorySummarizationReducer(
            service=service,
            target_count=target_count,
            threshold_count=0,
            auto_reduce=True,
            execution_settings=PromptExecutionSettings(),
        )
        if summarize
        else ChatHistoryTruncationReducer(target_count=target_count, threshold_count=0, auto_reduce=True)
    )
    for index in range(initial_message_count):
        history.add_user_message(f"Earlier input {index}")
    agent = ChatCompletionAgent(kernel=kernel, name="Greeter", instructions="Greet the user.")
    channel = await agent.create_channel(chat_history=history)
    await channel.receive([ChatMessageContent(role=AuthorRole.USER, content="Current input")])
    expected_history = [*[f"Earlier input {index}" for index in range(initial_message_count)], "Current input"]

    for reply in replies:
        received_messages = []
        chunks = [message async for message in channel.invoke_stream(agent, messages=received_messages)]
        assert "".join(message.content for message in chunks) == reply
        assert history.messages[-1].content == reply
        assert len(history) <= target_count + int(summarize)
        expected_history.append(reply)
        assert [message.content for message in channel.messages] == expected_history
        assert [message.content for message in received_messages] == [reply]


async def test_invoke(chat_history_channel):
    channel = chat_history_channel
    agent = AsyncMock(spec=MockChatHistoryHandler)

    async def mock_invoke(history: list[ChatMessageContent]):
        for message in history:
            yield AgentResponseItem(
                message=ChatMessageContent(role=AuthorRole.SYSTEM, content=f"Processed: {message.content}"),
                thread=channel.thread,
            )

    agent.invoke.return_value = AsyncIterableMock(
        lambda: mock_invoke([ChatMessageContent(role=AuthorRole.USER, content="Initial message")])
    )

    initial_message = ChatMessageContent(role=AuthorRole.USER, content="Initial message")
    channel.messages.append(initial_message)

    received_messages = []
    async for is_visible, message in channel.invoke(agent, thread=channel.thread):
        received_messages.append(message)
        assert is_visible

    assert len(received_messages) == 1
    assert "Processed: Initial message" in received_messages[0].content


async def test_invoke_stream(chat_history_channel):
    channel = chat_history_channel
    agent = AsyncMock(spec=MockChatHistoryHandler)

    async def mock_invoke(history: list[ChatMessageContent]):
        for message in history:
            msg = AgentResponseItem(
                message=ChatMessageContent(role=AuthorRole.SYSTEM, content=f"Processed: {message.content}"),
                thread=channel.thread,
            )
            yield msg
            channel.add_message(msg.message)

    agent.invoke_stream.return_value = AsyncIterableMock(
        lambda: mock_invoke([ChatMessageContent(role=AuthorRole.USER, content="Initial message")])
    )

    initial_message = ChatMessageContent(role=AuthorRole.USER, content="Initial message")
    channel.messages.append(initial_message)

    received_messages = []
    async for message in channel.invoke_stream(agent, thread=channel.thread, messages=received_messages):
        assert message is not None

    assert len(received_messages) == 1
    assert "Processed: Initial message" in received_messages[0].content


async def test_invoke_leftover_in_queue(chat_history_channel):
    channel = chat_history_channel
    agent = AsyncMock(spec=MockChatHistoryHandler)

    async def mock_invoke(history: list[ChatMessageContent]):
        for message in history:
            yield AgentResponseItem(
                message=ChatMessageContent(role=AuthorRole.SYSTEM, content=f"Processed: {message.content}"),
                thread=channel.thread,
            )
        yield AgentResponseItem(
            message=ChatMessageContent(
                role=AuthorRole.SYSTEM,
                content="Final message",
                items=[FunctionResultContent(id="test_id", result="test")],
            ),
            thread=channel.thread,
        )

    agent.invoke.return_value = AsyncIterableMock(
        lambda: mock_invoke([
            ChatMessageContent(
                role=AuthorRole.USER,
                content="Initial message",
                items=[FunctionResultContent(id="test_id", result="test")],
            )
        ])
    )

    initial_message = ChatMessageContent(role=AuthorRole.USER, content="Initial message")
    channel.messages.append(initial_message)

    received_messages = []
    async for is_visible, message in channel.invoke(agent, thread=channel.thread):
        received_messages.append(message)
        assert is_visible
        if len(received_messages) >= 3:
            break

    assert len(received_messages) == 3
    assert "Processed: Initial message" in received_messages[0].content
    assert "Final message" in received_messages[2].content
    assert received_messages[2].items[0].id == "test_id"


async def test_receive(chat_history_channel):
    channel = chat_history_channel
    history = [
        ChatMessageContent(role=AuthorRole.SYSTEM, content="test message 1"),
        ChatMessageContent(role=AuthorRole.USER, content="test message 2"),
    ]

    await channel.receive(history)

    assert len(channel.messages) == 2
    assert channel.messages[0].content == "test message 1"
    assert channel.messages[0].role == AuthorRole.SYSTEM
    assert channel.messages[1].content == "test message 2"
    assert channel.messages[1].role == AuthorRole.USER


async def test_get_history(chat_history_channel):
    channel = chat_history_channel
    history = [
        ChatMessageContent(role=AuthorRole.SYSTEM, content="test message 1"),
        ChatMessageContent(role=AuthorRole.USER, content="test message 2"),
    ]
    channel.messages.extend(history)

    messages = [message async for message in channel.get_history()]

    assert len(messages) == 2
    assert messages[0].content == "test message 2"
    assert messages[0].role == AuthorRole.USER
    assert messages[1].content == "test message 1"
    assert messages[1].role == AuthorRole.SYSTEM


async def test_reset_history(chat_history_channel):
    channel = chat_history_channel
    history = [
        ChatMessageContent(role=AuthorRole.SYSTEM, content="test message 1"),
        ChatMessageContent(role=AuthorRole.USER, content="test message 2"),
    ]
    channel.messages.extend(history)

    messages = [message async for message in channel.get_history()]

    assert len(messages) == 2
    assert messages[0].content == "test message 2"
    assert messages[0].role == AuthorRole.USER
    assert messages[1].content == "test message 1"
    assert messages[1].role == AuthorRole.SYSTEM

    await channel.reset()

    assert len(channel.messages) == 0


async def test_receive_skips_file_references(chat_history_channel):
    channel = chat_history_channel

    file_ref_item = FileReferenceContent()
    streaming_file_ref_item = StreamingFileReferenceContent()
    normal_item_1 = FunctionResultContent(id="test_id", result="normal content 1")
    normal_item_2 = FunctionResultContent(id="test_id_2", result="normal content 2")

    msg_with_file_only = ChatMessageContent(
        role=AuthorRole.USER,
        content="Normal message set as TextContent",
        items=[file_ref_item],
    )

    msg_with_mixed = ChatMessageContent(
        role=AuthorRole.USER,
        content="Mixed content message",
        items=[streaming_file_ref_item, normal_item_1],
    )

    msg_with_normal = ChatMessageContent(
        role=AuthorRole.USER,
        content="Normal message",
        items=[normal_item_2],
    )

    history = [msg_with_file_only, msg_with_mixed, msg_with_normal]
    await channel.receive(history)

    assert len(channel.messages) == 3

    assert channel.messages[0].content == "Normal message set as TextContent"
    assert len(channel.messages[0].items) == 1

    assert channel.messages[1].content == "Mixed content message"
    assert len(channel.messages[0].items) == 1
    assert channel.messages[1].items[0].result == "normal content 1"

    assert channel.messages[2].content == "Normal message"
    assert len(channel.messages[2].items) == 2
    assert channel.messages[2].items[0].result == "normal content 2"
    assert channel.messages[2].items[1].text == "Normal message"
