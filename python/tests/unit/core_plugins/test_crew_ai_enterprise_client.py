# Copyright (c) Microsoft. All rights reserved.

from unittest.mock import MagicMock

import aiohttp
import pytest
from yarl import URL

from semantic_kernel.core_plugins.crew_ai.crew_ai_enterprise_client import CrewAIEnterpriseClient
from semantic_kernel.core_plugins.crew_ai.crew_ai_models import CrewAIEnterpriseKickoffState


@pytest.fixture
def crew_ai_client():
    client = CrewAIEnterpriseClient(endpoint="https://test.com", auth_token="FakeToken")
    client.session = MagicMock(spec=aiohttp.ClientSession)
    return client


@pytest.mark.parametrize(
    "task_id",
    ["12345", "AZaz09_-", "640f9a3a-2734-4ba8-8b8a-2f796f419d03"],
)
async def test_get_status_preserves_valid_task_id(crew_ai_client, task_id):
    response = MagicMock(spec=aiohttp.ClientResponse)
    response.text.return_value = '{"state":"SUCCESS","result":"The Result"}'
    crew_ai_client.session.get.return_value.__aenter__.return_value = response

    result = await crew_ai_client.get_status(task_id)

    assert result.state == CrewAIEnterpriseKickoffState.Success
    assert result.result == "The Result"
    crew_ai_client.session.get.assert_called_once_with(
        f"https://test.com/status/{task_id}",
        headers=crew_ai_client.request_header,
    )
    request_url = crew_ai_client.session.get.call_args.args[0]
    assert URL(request_url).raw_path == f"/status/{task_id}"
    response.raise_for_status.assert_called_once()


@pytest.mark.parametrize(
    "task_id",
    [
        None,
        123,
        [],
        "",
        " ",
        "task.id",
        "task/id",
        r"task\id",
        "task%id",
        "task?id",
        "task#id",
        "task id",
        "task\n",
        "task\r\n",
        "task\t",
        "task\x00",
        "t\u00e1sk",
        "\uff11\uff12\uff13",
    ],
)
async def test_get_status_rejects_invalid_task_id_without_request(crew_ai_client, task_id):
    with pytest.raises(
        ValueError,
        match="Task ID must contain only ASCII letters, digits, underscores, or hyphens",
    ):
        await crew_ai_client.get_status(task_id)

    crew_ai_client.session.get.assert_not_called()


async def test_constructor_uses_supplied_session():
    session = aiohttp.ClientSession()
    try:
        client = CrewAIEnterpriseClient(
            endpoint="https://test.com",
            auth_token="FakeToken",
            session=session,
        )
        assert client.session is session
    finally:
        await session.close()


async def test_constructor_creates_default_session_when_omitted():
    client = CrewAIEnterpriseClient(endpoint="https://test.com", auth_token="FakeToken")
    try:
        assert isinstance(client.session, aiohttp.ClientSession)
    finally:
        await client.session.close()


async def test_aexit_does_not_close_caller_supplied_session():
    session = aiohttp.ClientSession()
    try:
        async with CrewAIEnterpriseClient(
            endpoint="https://test.com",
            auth_token="FakeToken",
            session=session,
        ):
            pass
        assert not session.closed
        # The shared session must remain usable by other callers.
        async with CrewAIEnterpriseClient(
            endpoint="https://test.com",
            auth_token="FakeToken",
            session=session,
        ) as client:
            assert client.session is session
            assert not session.closed
    finally:
        if not session.closed:
            await session.close()


async def test_aexit_does_not_close_session_assigned_via_setter():
    session = aiohttp.ClientSession()
    try:
        client = CrewAIEnterpriseClient(endpoint="https://test.com", auth_token="FakeToken")
        client.session = session
        async with client:
            pass
        assert not session.closed
    finally:
        if not session.closed:
            await session.close()


async def test_aexit_closes_client_created_session():
    async with CrewAIEnterpriseClient(endpoint="https://test.com", auth_token="FakeToken") as client:
        session = client.session
        assert isinstance(session, aiohttp.ClientSession)
        assert not session.closed
    assert session.closed


async def test_setter_rejects_replacement_of_owned_open_session():
    client = CrewAIEnterpriseClient(endpoint="https://test.com", auth_token="FakeToken")
    owned = client.session
    try:
        replacement = aiohttp.ClientSession()
        try:
            with pytest.raises(RuntimeError, match="owns an open session"):
                client.session = replacement
            assert client.session is owned
            assert not owned.closed
        finally:
            await replacement.close()
    finally:
        if not owned.closed:
            await owned.close()


async def test_setter_allows_replacement_after_owned_session_is_closed():
    client = CrewAIEnterpriseClient(endpoint="https://test.com", auth_token="FakeToken")
    owned = client.session
    await owned.close()
    replacement = aiohttp.ClientSession()
    try:
        client.session = replacement
        assert client.session is replacement
        async with client:
            pass
        assert not replacement.closed
    finally:
        if not replacement.closed:
            await replacement.close()
