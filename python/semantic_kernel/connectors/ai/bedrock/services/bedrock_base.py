# Copyright (c) Microsoft. All rights reserved.

from abc import ABC
from collections.abc import AsyncGenerator, Iterable
from typing import Any, ClassVar

import boto3
from botocore.config import Config

from semantic_kernel.connectors.ai.bedrock.services.model_provider.bedrock_model_provider import BedrockModelProvider
from semantic_kernel.kernel_pydantic import KernelBaseModel
from semantic_kernel.utils.async_utils import run_in_executor

_STREAM_END = object()


class BedrockBase(KernelBaseModel, ABC):
    """Amazon Bedrock Service Base Class."""

    MODEL_PROVIDER_NAME: ClassVar[str] = "bedrock"

    # Amazon Bedrock Clients
    # Runtime Client: Use for inference
    bedrock_runtime_client: Any
    # Client: Use for model management
    bedrock_client: Any

    bedrock_model_provider: BedrockModelProvider | None = None

    def __init__(
        self,
        *,
        runtime_client: Any | None = None,
        client: Any | None = None,
        bedrock_model_provider: BedrockModelProvider | None = None,
        **kwargs: Any,
    ) -> None:
        """Initialize the Amazon Bedrock Base Class.

        Args:
            runtime_client: The Amazon Bedrock runtime client to use.
            client: The Amazon Bedrock client to use.
            bedrock_model_provider: The Bedrock model provider to use.
                If not provided, the model provider will be extracted from the model ID.
                When using an Application Inference Profile where the model provider is not part
                of the model ID, this setting must be provided.
            **kwargs: Additional keyword arguments.
        """
        config = Config(user_agent_extra="x-client-framework:semantic-kernel")

        super().__init__(
            bedrock_runtime_client=runtime_client or boto3.client("bedrock-runtime", config=config),
            bedrock_client=client or boto3.client("bedrock"),
            bedrock_model_provider=bedrock_model_provider,
            **kwargs,
        )

    @staticmethod
    async def _iterate_stream(stream: Iterable[Any]) -> AsyncGenerator[Any, None]:
        """Iterate a boto3 event stream without blocking the event loop.

        Reading the next event from a boto3 EventStream is a blocking network read,
        so each read runs in the default executor. The stream is closed when iteration
        ends, including when the consumer is cancelled while a read is pending, so the
        underlying connection is released instead of being left open.
        """
        try:
            iterator = iter(stream)
            while (event := await run_in_executor(None, next, iterator, _STREAM_END)) is not _STREAM_END:
                yield event
        finally:
            close = getattr(stream, "close", None)
            if callable(close):
                close()
