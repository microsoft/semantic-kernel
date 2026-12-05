# Copyright (c) Microsoft. All rights reserved.

from asyncio import CancelledError
from collections.abc import AsyncGenerator
from contextlib import nullcontext
from importlib import import_module
from unittest.mock import Mock, patch

import pytest
from opentelemetry.trace import StatusCode

from semantic_kernel.functions.kernel_function_decorator import kernel_function
from semantic_kernel.functions.kernel_function_from_method import KernelFunctionFromMethod
from semantic_kernel.kernel import Kernel
from semantic_kernel.utils.telemetry.model_diagnostics.gen_ai_attributes import ERROR_TYPE

kernel_function_module = import_module("semantic_kernel.functions.kernel_function")


@pytest.mark.parametrize("streaming", [False, True])
@pytest.mark.parametrize("sensitive_events_enabled", [False, True])
async def test_cancelled_function_marks_execute_tool_span_as_error(
    kernel: Kernel, streaming: bool, sensitive_events_enabled: bool
):
    if streaming:

        @kernel_function
        async def cancel_stream() -> AsyncGenerator[str, None]:
            raise CancelledError("cancelled")
            yield ""

        function = KernelFunctionFromMethod(method=cancel_stream, plugin_name="MockPlugin")
    else:

        @kernel_function
        async def cancel() -> str:
            raise CancelledError("cancelled")

        function = KernelFunctionFromMethod(method=cancel, plugin_name="MockPlugin")

    span = Mock()
    with (
        patch.object(
            kernel_function_module.tracer,
            "start_as_current_span",
            return_value=nullcontext(span),
        ),
        patch.object(
            kernel_function_module.function_tracer,
            "are_sensitive_events_enabled",
            return_value=sensitive_events_enabled,
        ),
        pytest.raises(CancelledError, match="cancelled") as exc_info,
    ):
        if streaming:
            async for _ in function.invoke_stream(kernel=kernel):
                pass
        else:
            await function.invoke(kernel=kernel)

    span.set_attribute.assert_any_call(ERROR_TYPE, "CancelledError")
    if sensitive_events_enabled:
        span.record_exception.assert_called_once_with(exc_info.value)
        span.set_status.assert_called_once_with(StatusCode.ERROR, description="cancelled")
    else:
        span.record_exception.assert_not_called()
        span.set_status.assert_called_once_with(StatusCode.ERROR)


async def test_cancelled_stream_after_first_chunk_marks_span_as_error(kernel: Kernel):
    @kernel_function
    async def cancel_stream() -> AsyncGenerator[str, None]:
        yield "first"
        raise CancelledError("cancelled mid-stream")

    function = KernelFunctionFromMethod(method=cancel_stream, plugin_name="MockPlugin")
    span = Mock()
    chunks = []
    with (
        patch.object(
            kernel_function_module.tracer,
            "start_as_current_span",
            return_value=nullcontext(span),
        ),
        patch.object(
            kernel_function_module.function_tracer,
            "are_sensitive_events_enabled",
            return_value=False,
        ),
        pytest.raises(CancelledError, match="cancelled mid-stream"),
    ):
        async for chunk in function.invoke_stream(kernel=kernel):
            chunks.append(chunk)

    assert chunks == ["first"]
    span.set_attribute.assert_called_once_with(ERROR_TYPE, "CancelledError")
    span.set_status.assert_called_once_with(StatusCode.ERROR)
    span.record_exception.assert_not_called()
