# Copyright (c) Microsoft. All rights reserved.

"""Regression test for issue #15025: InProcessRuntime.stop() must cancel and
await in-flight message handlers before it replaces the message queue."""

import asyncio
from dataclasses import dataclass
from typing import Any

import pytest
from semantic_kernel.agents.runtime.core.agent_id import CoreAgentId
from semantic_kernel.agents.runtime.core.agent_type import CoreAgentType
from semantic_kernel.agents.runtime.core.base_agent import BaseAgent
from semantic_kernel.agents.runtime.core.message_context import MessageContext
from semantic_kernel.agents.runtime.core.serialization import (
    try_get_known_serializers_for_type,
)
from semantic_kernel.agents.runtime.core.topic import TopicId
from semantic_kernel.agents.runtime.in_process.in_process_runtime import (
    InProcessRuntime,
)
from semantic_kernel.agents.runtime.in_process.type_subscription import TypeSubscription


@dataclass
class SlowMessage: ...


class SlowAgent(BaseAgent):
    """Agent whose handler blocks long enough to still be in flight at stop()."""

    def __init__(self) -> None:
        super().__init__("a slow agent")
        self.started = asyncio.Event()
        self.finished = False

    async def on_message_impl(self, message: Any, ctx: MessageContext) -> Any:
        self.started.set()
        await asyncio.sleep(0.5)
        self.finished = True


@pytest.mark.asyncio
async def test_stop_cancels_in_flight_background_tasks() -> None:
    runtime = InProcessRuntime()
    runtime.add_message_serializer(try_get_known_serializers_for_type(SlowMessage))
    await runtime.register_factory(
        type=CoreAgentType("slow"),
        agent_factory=lambda: SlowAgent(),
        expected_class=SlowAgent,
    )
    await runtime.add_subscription(TypeSubscription("default", "slow"))

    runtime.start()
    await runtime.publish_message(SlowMessage(), topic_id=TopicId("default", "default"))

    agent: SlowAgent = await runtime.try_get_underlying_agent_instance(
        CoreAgentId("slow", "default"), type=SlowAgent
    )
    # Wait until the handler is actually running in a background task.
    await asyncio.wait_for(agent.started.wait(), timeout=1.0)

    # stop() must cancel and await the handler rather than returning while it
    # is still committing side effects.
    await runtime.stop()

    assert not agent.finished, "handler committed a side effect after stop()"
    assert not runtime._background_tasks, "background handlers left running after stop()"


@pytest.mark.asyncio
async def test_close_does_not_leave_handlers_running_after_return() -> None:
    runtime = InProcessRuntime()
    runtime.add_message_serializer(try_get_known_serializers_for_type(SlowMessage))
    await runtime.register_factory(
        type=CoreAgentType("slow2"),
        agent_factory=lambda: SlowAgent(),
        expected_class=SlowAgent,
    )
    await runtime.add_subscription(TypeSubscription("default", "slow2"))

    runtime.start()
    await runtime.publish_message(SlowMessage(), topic_id=TopicId("default", "default"))

    agent: SlowAgent = await runtime.try_get_underlying_agent_instance(
        CoreAgentId("slow2", "default"), type=SlowAgent
    )
    await asyncio.wait_for(agent.started.wait(), timeout=1.0)

    await runtime.close()
    await asyncio.sleep(0.6)  # longer than the handler's sleep

    assert not agent.finished, "handler kept running and committed a side effect after close() returned"
