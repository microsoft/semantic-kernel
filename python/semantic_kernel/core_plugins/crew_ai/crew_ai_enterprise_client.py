# Copyright (c) Microsoft. All rights reserved.

import re
from typing import Any

import aiohttp

from semantic_kernel.core_plugins.crew_ai.crew_ai_models import (
    CrewAIKickoffResponse,
    CrewAIRequiredInputs,
    CrewAIStatusResponse,
)
from semantic_kernel.utils.telemetry.user_agent import SEMANTIC_KERNEL_USER_AGENT


class CrewAIEnterpriseClient:
    """Client to interact with the Crew AI Enterprise API."""

    def __init__(
        self,
        endpoint: str,
        auth_token: str,
        session: aiohttp.ClientSession | None = None,
    ):
        """Initializes a new instance of the CrewAIEnterpriseClient class.

        Args:
            endpoint (str): The API endpoint.
            auth_token (str): The authentication token.
            session (aiohttp.ClientSession | None, optional): The HTTP client session. Defaults to None.
        """
        self.endpoint = endpoint
        self.auth_token = auth_token
        # Store a caller-supplied session as-is. A default ClientSession is created
        # on first use so this synchronous constructor does not require a running
        # event loop (aiohttp 3.x raises RuntimeError otherwise). Close only sessions
        # this client created; a shared session passed in or assigned later is left open.
        self._session = session
        self._owns_session = False
        self.request_header = {
            "Authorization": f"Bearer {auth_token}",
            "Content-Type": "application/json",
            "user_agent": SEMANTIC_KERNEL_USER_AGENT,
        }

    @property
    def session(self) -> aiohttp.ClientSession:
        """The HTTP client session, created on first use when none was supplied."""
        if self._session is None:
            self._session = aiohttp.ClientSession()
            self._owns_session = True
        return self._session

    @session.setter
    def session(self, value: aiohttp.ClientSession | None) -> None:
        """Replace the HTTP client session (used by tests and by callers).

        A synchronous setter cannot close an aiohttp session, so replacement is
        rejected while this client still owns an open session. Close that session
        (or exit the client context) first, then assign a new one.
        """
        if self._owns_session and self._session is not None and not self._session.closed:
            raise RuntimeError(
                "Cannot replace the HTTP client session while this client still "
                "owns an open session. Close the owned session first, then assign."
            )
        self._session = value
        self._owns_session = False

    async def get_inputs(self) -> CrewAIRequiredInputs:
        """Get the required inputs for Crew AI.

        Returns:
            CrewAIRequiredInputs: The required inputs for Crew AI.
        """
        async with (
            self.session.get(f"{self.endpoint}/inputs", headers=self.request_header) as response,  # type: ignore
        ):
            response.raise_for_status()
            return CrewAIRequiredInputs.model_validate_json(await response.text())

    async def kickoff(
        self,
        inputs: dict[str, Any] | None = None,
        task_webhook_url: str | None = None,
        step_webhook_url: str | None = None,
        crew_webhook_url: str | None = None,
    ) -> CrewAIKickoffResponse:
        """Kickoff a new Crew AI task.

        Args:
            inputs (Optional[dict[str, Any]], optional): The inputs for the task. Defaults to None.
            task_webhook_url (Optional[str], optional): The webhook URL for task updates. Defaults to None.
            step_webhook_url (Optional[str], optional): The webhook URL for step updates. Defaults to None.
            crew_webhook_url (Optional[str], optional): The webhook URL for crew updates. Defaults to None.

        Returns:
            CrewAIKickoffResponse: The response from the kickoff request.
        """
        content = {
            "inputs": inputs,
            "taskWebhookUrl": task_webhook_url,
            "stepWebhookUrl": step_webhook_url,
            "crewWebhookUrl": crew_webhook_url,
        }
        async with (
            self.session.post(f"{self.endpoint}/kickoff", json=content, headers=self.request_header) as response,  # type: ignore
        ):
            response.raise_for_status()
            body = await response.text()
            return CrewAIKickoffResponse.model_validate_json(body)

    async def get_status(self, task_id: str) -> CrewAIStatusResponse:
        """Get the status of a Crew AI task.

        Args:
            task_id (str): The ID of the task.

        Returns:
            CrewAIStatusResponse: The status response of the task.
        """
        if not isinstance(task_id, str) or re.fullmatch(r"[A-Za-z0-9_-]+", task_id) is None:
            raise ValueError("Task ID must contain only ASCII letters, digits, underscores, or hyphens.")

        async with (
            self.session.get(f"{self.endpoint}/status/{task_id}", headers=self.request_header) as response,  # type: ignore
        ):
            response.raise_for_status()
            body = await response.text()
            return CrewAIStatusResponse.model_validate_json(body)

    async def __aenter__(self):
        """Enter the session."""
        await self.session.__aenter__()  # type: ignore
        return self

    async def __aexit__(self, *args, **kwargs):
        """Close the session if this client created it."""
        if self._owns_session and self._session is not None:
            await self._session.close()
