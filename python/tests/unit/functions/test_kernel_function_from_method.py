# Copyright (c) Microsoft. All rights reserved.
import logging
import sys
import types
from asyncio import CancelledError
from collections.abc import AsyncGenerator, Iterable
from contextlib import nullcontext
from dataclasses import dataclass
from importlib import import_module
from inspect import getclosurevars
from typing import TYPE_CHECKING, Annotated, Any, Literal, Union
from unittest.mock import Mock, patch

import pytest
from opentelemetry.trace import StatusCode

from semantic_kernel.connectors.ai.open_ai.services.open_ai_chat_completion import OpenAIChatCompletion
from semantic_kernel.exceptions import FunctionExecutionException, FunctionInitializationError, KernelInvokeException
from semantic_kernel.filters.functions.function_invocation_context import FunctionInvocationContext
from semantic_kernel.filters.kernel_filters_extension import _rebuild_function_invocation_context
from semantic_kernel.functions.function_result import FunctionResult
from semantic_kernel.functions.kernel_arguments import KernelArguments
from semantic_kernel.functions.kernel_function import KernelFunction
from semantic_kernel.functions.kernel_function_decorator import kernel_function
from semantic_kernel.functions.kernel_function_from_method import KernelFunctionFromMethod
from semantic_kernel.functions.kernel_parameter_metadata import KernelParameterMetadata
from semantic_kernel.kernel import Kernel
from semantic_kernel.kernel_pydantic import KernelBaseModel

kernel_function_module = import_module("semantic_kernel.functions.kernel_function")

if TYPE_CHECKING:

    class UndefinedWidget: ...


@pytest.mark.parametrize("asynchronous", [False, True])
@pytest.mark.parametrize("via_kernel", [False, True])
@pytest.mark.parametrize("termination", ["close", "cancel", "exhaust", "error"])
async def test_invoke_stream_closes_native_generator(
    kernel: Kernel, asynchronous: bool, via_kernel: bool, termination: str
):
    closed = []
    failure = ValueError("native stream failed")

    @kernel_function
    def sync_stream() -> Iterable[str]:
        try:
            yield "first"
            if termination == "error":
                raise failure
            yield "second"
        finally:
            closed.append(True)

    @kernel_function
    async def async_stream() -> AsyncGenerator[str, None]:
        try:
            yield "first"
            if termination == "error":
                raise failure
            yield "second"
        finally:
            closed.append(True)

    # Retain the source so garbage collection cannot stand in for explicit cleanup.
    method = async_stream if asynchronous else sync_stream
    source = method()
    function = KernelFunctionFromMethod(method=method, stream_method=lambda: source)
    stream = kernel.invoke_stream(function) if via_kernel else function.invoke_stream(kernel)
    try:
        assert await anext(stream) == "first"
        assert not closed
        if termination == "close":
            await stream.aclose()
        elif termination == "cancel":
            with pytest.raises(CancelledError):
                await stream.athrow(CancelledError())
        elif termination == "error":
            with pytest.raises(ValueError) as exc_info:
                await anext(stream)
            assert exc_info.value is failure
        else:
            assert [part async for part in stream] == ["second"]
        assert closed == [True]
    finally:
        await stream.aclose()
        if asynchronous:
            await source.aclose()
        else:
            source.close()


@pytest.mark.parametrize("via_kernel", [False, True])
async def test_invoke_stream_does_not_close_ordinary_result(kernel: Kernel, via_kernel: bool):
    closed = []

    class ResultList(list):
        def close(self):
            closed.append(True)

    @kernel_function
    def native() -> str:
        return "non-streaming result"

    result = ResultList(["ordinary result"])
    function = KernelFunctionFromMethod(method=native, stream_method=lambda: result)
    stream = kernel.invoke_stream(function) if via_kernel else function.invoke_stream(kernel)
    parts = [part async for part in stream]
    assert len(parts) == 1
    assert parts[0].value is result
    assert result == ["ordinary result"]
    assert not closed


class CustomType(KernelBaseModel):
    id: str
    name: str


class CustomTypeNonPydantic:
    id: str
    name: str

    def __init__(self, id: str, name: str):
        self.id = id
        self.name = name


@dataclass
class CustomTypeDataclass:
    id: str
    name: str


class DerivedCustomType(CustomTypeNonPydantic):
    pass


@dataclass
class DerivedDataclass(CustomTypeDataclass):
    pass


@dataclass
class SingleFieldDataclass:
    name: str


class RevalidatedCustomType(CustomType):
    model_config = {"revalidate_instances": "always", "validate_assignment": False}


@pytest.fixture
def get_custom_type_function_pydantic():
    @kernel_function
    def func_default(param: list[CustomType]):
        return input

    return KernelFunction.from_method(func_default, "test")


@pytest.fixture
def get_custom_type_function_nonpydantic():
    @kernel_function
    def func_default(param: list[CustomTypeNonPydantic]):
        return input

    return KernelFunction.from_method(func_default, "test")


def test_init_native_function_with_input_description():
    @kernel_function(description="Mock description", name="mock_function")
    def mock_function(input: Annotated[str, "input"], arguments: "KernelArguments") -> None:
        pass

    mock_method = mock_function

    native_function = KernelFunction.from_method(method=mock_method, plugin_name="MockPlugin")

    assert native_function.method == mock_method
    assert native_function.parameters[0].name == "input"
    assert native_function.parameters[0].description == "input"
    assert not native_function.parameters[0].default_value
    assert native_function.parameters[0].type_ == "str"
    assert native_function.parameters[0].is_required is True
    assert native_function.parameters[1].name == "arguments"
    assert native_function.parameters[1].description is None
    assert not native_function.parameters[1].default_value
    assert native_function.parameters[1].type_ == "KernelArguments"
    assert native_function.parameters[1].is_required is True


def test_init_native_function_without_input_description():
    @kernel_function()
    def mock_function(arguments: "KernelArguments") -> None:
        pass

    mock_function.__kernel_function__ = True
    mock_function.__kernel_function_name__ = "mock_function_no_input_desc"
    mock_function.__kernel_function_description__ = "Mock description no input desc"
    mock_function.__kernel_function_parameters__ = [
        {
            "name": "arguments",
            "description": "Param 1 description",
            "default_value": "default_param1_value",
            "is_required": True,
        }
    ]

    mock_method = mock_function

    native_function = KernelFunction.from_method(method=mock_method, plugin_name="MockPlugin")

    assert native_function.method == mock_method
    assert native_function.parameters[0].name == "arguments"
    assert native_function.parameters[0].description == "Param 1 description"
    assert native_function.parameters[0].default_value == "default_param1_value"
    assert native_function.parameters[0].type_ == "str"
    assert native_function.parameters[0].is_required is True


def test_init_native_function_from_kernel_function_decorator():
    @kernel_function(
        description="Test description",
        name="test_function",
    )
    def decorated_function(input: Annotated[str | None, "Test input description"] = "test_default_value") -> None:
        pass

    assert decorated_function.__kernel_function__ is True
    assert decorated_function.__kernel_function_description__ == "Test description"
    assert decorated_function.__kernel_function_name__ == "test_function"

    native_function = KernelFunction.from_method(method=decorated_function, plugin_name="MockPlugin")

    assert native_function.method == decorated_function
    assert native_function.parameters[0].name == "input"
    assert native_function.parameters[0].description == "Test input description"
    assert native_function.parameters[0].default_value == "test_default_value"
    assert native_function.parameters[0].type_ == "str"
    assert native_function.parameters[0].is_required is False
    assert type(native_function.return_parameter) is KernelParameterMetadata


def test_init_native_function_from_kernel_function_decorator_defaults():
    @kernel_function()
    def decorated_function() -> None:
        pass

    assert decorated_function.__kernel_function__ is True
    assert decorated_function.__kernel_function_description__ is None
    assert decorated_function.__kernel_function_name__ == "decorated_function"

    native_function = KernelFunction.from_method(method=decorated_function, plugin_name="MockPlugin")

    assert native_function.method == decorated_function
    assert len(native_function.parameters) == 0


def test_init_method_is_none():
    with pytest.raises(FunctionInitializationError):
        KernelFunction.from_method(method=None, plugin_name="MockPlugin")


def test_init_method_is_not_kernel_function():
    def not_kernel_function():
        pass

    with pytest.raises(FunctionInitializationError):
        KernelFunction.from_method(method=not_kernel_function, plugin_name="MockPlugin")


def test_init_invalid_name():
    @kernel_function(name="invalid name")
    def invalid_name():
        pass

    with pytest.raises(FunctionInitializationError):
        KernelFunction.from_method(method=invalid_name, plugin_name="MockPlugin")


async def test_invoke_non_async(kernel: Kernel):
    @kernel_function()
    def non_async_function() -> str:
        return ""

    native_function = KernelFunction.from_method(method=non_async_function, plugin_name="MockPlugin")

    result = await native_function.invoke(kernel=kernel, arguments=None)
    assert result.value == ""

    with pytest.raises(NotImplementedError):
        async for _ in native_function.invoke_stream(kernel=kernel, arguments=None):
            pass


async def test_invoke_logs_argument_count_without_values(kernel: Kernel, caplog):
    secret = "SYNTHETIC_SECRET_VALUE"

    @kernel_function
    def echo(value: str) -> str:
        return value

    native_function = KernelFunction.from_method(method=echo, plugin_name="MockPlugin")

    with caplog.at_level(logging.DEBUG, logger="semantic_kernel.functions.kernel_function"):
        result = await native_function.invoke(kernel=kernel, arguments=KernelArguments(value=secret))

    messages = [
        record.getMessage() for record in caplog.records if record.name == "semantic_kernel.functions.kernel_function"
    ]
    assert result.value == secret
    assert secret not in "\n".join(messages)
    assert "Function arguments provided: 1." in messages
    assert "Function result available." in messages


@pytest.mark.parametrize("streaming", [False, True])
async def test_invoke_failure_omits_exception_value_without_sensitive_diagnostics(
    kernel: Kernel, caplog, streaming: bool
):
    secret = "SYNTHETIC_SECRET_VALUE"

    if streaming:

        @kernel_function
        def fail(value: str) -> Iterable[str]:
            if value:
                raise ValueError(value)
            yield ""

    else:

        @kernel_function
        def fail(value: str) -> str:
            raise ValueError(value)

    native_function = KernelFunction.from_method(method=fail, plugin_name="MockPlugin")
    span = Mock()

    with (
        patch.object(
            kernel_function_module.tracer,
            "start_as_current_span",
            return_value=nullcontext(span),
        ) as start_span,
        patch.object(
            kernel_function_module.function_tracer,
            "are_sensitive_events_enabled",
            return_value=False,
        ),
        caplog.at_level(logging.ERROR, logger="semantic_kernel.functions.kernel_function"),
        pytest.raises(ValueError, match=secret),
    ):
        if streaming:
            async for _ in native_function.invoke_stream(kernel=kernel, arguments=KernelArguments(value=secret)):
                pass
        else:
            await native_function.invoke(kernel=kernel, arguments=KernelArguments(value=secret))

    messages = [
        record.getMessage() for record in caplog.records if record.name == "semantic_kernel.functions.kernel_function"
    ]
    assert secret not in "\n".join(messages)
    assert "Function failed. Error type: ValueError." in messages
    assert start_span.call_args.kwargs["record_exception"] is False
    assert start_span.call_args.kwargs["set_status_on_exception"] is False
    span.record_exception.assert_not_called()
    span.set_status.assert_called_once_with(StatusCode.ERROR)


async def test_invoke_failure_records_exception_with_sensitive_diagnostics(kernel: Kernel, caplog):
    secret = "SYNTHETIC_SECRET_VALUE"

    @kernel_function
    def fail(value: str) -> str:
        raise ValueError(value)

    native_function = KernelFunction.from_method(method=fail, plugin_name="MockPlugin")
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
            return_value=True,
        ),
        caplog.at_level(logging.ERROR, logger="semantic_kernel.functions.kernel_function"),
        pytest.raises(ValueError, match=secret) as exc_info,
    ):
        await native_function.invoke(kernel=kernel, arguments=KernelArguments(value=secret))

    messages = [
        record.getMessage() for record in caplog.records if record.name == "semantic_kernel.functions.kernel_function"
    ]
    assert secret not in "\n".join(messages)
    span.record_exception.assert_called_once_with(exc_info.value)
    span.set_status.assert_called_once_with(StatusCode.ERROR, description=secret)


async def test_invoke_async(kernel: Kernel):
    @kernel_function()
    async def async_function() -> str:
        return ""

    native_function = KernelFunction.from_method(method=async_function, plugin_name="MockPlugin")

    result = await native_function.invoke(kernel=kernel, arguments=None)
    assert result.value == ""

    with pytest.raises(NotImplementedError):
        async for _ in native_function.invoke_stream(kernel=kernel, arguments=None):
            pass


async def test_invoke_gen(kernel: Kernel):
    @kernel_function()
    def gen_function() -> Iterable[str]:
        yield ""

    native_function = KernelFunction.from_method(method=gen_function, plugin_name="MockPlugin")

    result = await native_function.invoke(kernel=kernel, arguments=None)
    assert result.value == [""]

    async for partial_result in native_function.invoke_stream(kernel=kernel, arguments=None):
        assert partial_result == ""


async def test_invoke_gen_async(kernel: Kernel):
    @kernel_function()
    async def async_gen_function() -> AsyncGenerator[str, Any]:
        yield ""

    native_function = KernelFunction.from_method(method=async_gen_function, plugin_name="MockPlugin")

    result = await native_function.invoke(kernel=kernel, arguments=None)
    assert result.value == [""]

    async for partial_result in native_function.invoke_stream(kernel=kernel, arguments=None):
        assert partial_result == ""


async def test_service_execution(kernel: Kernel, openai_unit_test_env):
    service = OpenAIChatCompletion(service_id="test", ai_model_id="test")
    req_settings = service.get_prompt_execution_settings_class()(service_id="test")
    req_settings.temperature = 0.5
    kernel.add_service(service)
    arguments = KernelArguments(settings=req_settings)

    @kernel_function(name="function")
    def my_function(kernel, service, execution_settings, arguments) -> str:
        assert kernel is not None
        assert isinstance(kernel, Kernel)
        assert service is not None
        assert isinstance(service, OpenAIChatCompletion)
        assert execution_settings is not None
        assert isinstance(execution_settings, req_settings.__class__)
        assert execution_settings.temperature == 0.5
        assert arguments is not None
        assert isinstance(arguments, KernelArguments)
        return "ok"

    func = KernelFunction.from_method(my_function, "test")

    result = await func.invoke(kernel, arguments)
    assert result.value == "ok"


async def test_required_param_not_supplied(kernel: Kernel):
    @kernel_function()
    def my_function(input: str) -> str:
        return input

    func = KernelFunction.from_method(my_function, "test")

    with pytest.raises(FunctionExecutionException):
        await func.invoke(kernel=kernel, arguments=KernelArguments())


async def test_service_execution_with_complex_object(kernel: Kernel):
    class InputObject(KernelBaseModel):
        arg1: str
        arg2: int

    @kernel_function(name="function")
    def my_function(input_obj: InputObject) -> str:
        assert input_obj is not None
        assert isinstance(input_obj, InputObject)
        assert input_obj.arg1 == "test"
        assert input_obj.arg2 == 5
        return f"{input_obj.arg1} {input_obj.arg2}"

    func = KernelFunction.from_method(my_function, "test")

    arguments = KernelArguments(input_obj=InputObject(arg1="test", arg2=5))
    result = await func.invoke(kernel, arguments)
    assert result.value == "test 5"


class InputObject(KernelBaseModel):
    arg1: str
    arg2: int


async def test_service_execution_with_complex_object_from_str(kernel: Kernel):
    @kernel_function(name="function")
    def my_function(input_obj: InputObject) -> str:
        assert input_obj is not None
        assert isinstance(input_obj, InputObject)
        assert input_obj.arg1 == "test"
        assert input_obj.arg2 == 5
        return f"{input_obj.arg1} {input_obj.arg2}"

    func = KernelFunction.from_method(my_function, "test")

    arguments = KernelArguments(input_obj={"arg1": "test", "arg2": 5})
    result = await func.invoke(kernel, arguments)
    assert result.value == "test 5"


async def test_service_execution_with_complex_object_from_str_mixed(kernel: Kernel):
    @kernel_function(name="function")
    def my_function(input_obj: InputObject, input_str: str) -> str:
        assert input_obj is not None
        assert isinstance(input_obj, InputObject)
        assert input_obj.arg1 == "test"
        assert input_obj.arg2 == 5
        return f"{input_obj.arg1} {input_str} {input_obj.arg2}"

    func = KernelFunction.from_method(my_function, "test")

    arguments = KernelArguments(input_obj={"arg1": "test", "arg2": 5}, input_str="test2")
    result = await func.invoke(kernel, arguments)
    assert result.value == "test test2 5"


async def test_service_execution_with_complex_object_from_str_mixed_multi(kernel: Kernel):
    @kernel_function(name="function")
    def my_function(input_obj: InputObject, input_str: str | int) -> str:
        assert input_obj is not None
        assert isinstance(input_obj, InputObject)
        assert input_obj.arg1 == "test"
        assert input_obj.arg2 == 5
        return f"{input_obj.arg1} {input_str} {input_obj.arg2}"

    func = KernelFunction.from_method(my_function, "test")

    arguments = KernelArguments(input_obj={"arg1": "test", "arg2": 5}, input_str="test2")
    result = await func.invoke(kernel, arguments)
    assert result.value == "test test2 5"


def test_function_from_lambda():
    func = KernelFunctionFromMethod(method=kernel_function(lambda x: x**2, name="square"), plugin_name="math")
    assert func is not None


async def test_function_invoke_return_list_type(kernel: Kernel):
    @kernel_function(name="list_func")
    def test_list_func() -> list[str]:
        return ["test1", "test2"]

    func = KernelFunction.from_method(test_list_func, "test")

    result = await kernel.invoke(function=func)
    assert str(result) == "test1,test2"


async def test_function_invoke_with_none_default_argument(kernel: Kernel):
    @kernel_function(name="greet")
    def greet(name: str, punctuation=None) -> str:
        return f"Hello {name}{punctuation if punctuation else '!'}"

    func = KernelFunction.from_method(greet, "test")

    assert func.parameters[1].name == "punctuation"
    assert func.parameters[1].is_required is False

    result = await kernel.invoke(function=func, arguments=KernelArguments(name="Ada"))
    assert result.value == "Hello Ada!"


async def test_function_invocation_filters(kernel: Kernel):
    func = KernelFunctionFromMethod(method=kernel_function(lambda input: input**2, name="square"), plugin_name="math")
    kernel.add_function(plugin_name="math", function=func)

    pre_call_count = 0
    post_call_count = 0

    async def custom_filter(context, next):
        nonlocal pre_call_count
        pre_call_count += 1
        await next(context)
        nonlocal post_call_count
        post_call_count += 1

    kernel.add_filter("function_invocation", custom_filter)
    result = await kernel.invoke(plugin_name="math", function_name="square", arguments=KernelArguments(input=2))
    assert result.value == 4
    assert pre_call_count == 1
    assert post_call_count == 1


async def test_function_invocation_multiple_filters(kernel: Kernel):
    call_stack = []

    @kernel_function(name="square")
    def func(input: int):
        nonlocal call_stack
        call_stack.append("func")
        return input**2

    kernel.add_function(plugin_name="math", function=func)

    async def custom_filter1(context, next):
        nonlocal call_stack
        call_stack.append("custom_filter1_pre")
        await next(context)
        call_stack.append("custom_filter1_post")

    async def custom_filter2(context, next):
        nonlocal call_stack
        call_stack.append("custom_filter2_pre")
        await next(context)
        call_stack.append("custom_filter2_post")

    kernel.add_filter("function_invocation", custom_filter1)
    kernel.add_filter("function_invocation", custom_filter2)
    result = await kernel.invoke(plugin_name="math", function_name="square", arguments=KernelArguments(input=2))
    assert result.value == 4
    assert call_stack == [
        "custom_filter1_pre",
        "custom_filter2_pre",
        "func",
        "custom_filter2_post",
        "custom_filter1_post",
    ]


async def test_function_invocation_filters_streaming(kernel: Kernel):
    call_stack = []

    @kernel_function(name="square")
    async def func(input: int):
        nonlocal call_stack
        call_stack.append("func1")
        yield input**2
        call_stack.append("func2")
        yield input**3

    kernel.add_function(plugin_name="math", function=func)

    async def custom_filter(context, next):
        nonlocal call_stack
        call_stack.append("custom_filter_pre")
        await next(context)

        async def override_stream(stream):
            nonlocal call_stack
            async for partial in stream:
                call_stack.append("overridden_func")
                yield partial * 2

        stream = context.result.value
        context.result = FunctionResult(function=context.result.function, value=override_stream(stream))
        call_stack.append("custom_filter_post")

    kernel.add_filter("function_invocation", custom_filter)
    index = 0
    async for partial in kernel.invoke_stream(
        plugin_name="math", function_name="square", arguments=KernelArguments(input=2)
    ):
        assert partial == 8 if index == 0 else 16
        index += 1
    assert call_stack == [
        "custom_filter_pre",
        "custom_filter_post",
        "func1",
        "overridden_func",
        "func2",
        "overridden_func",
    ]


async def test_explicit_none_for_optional_parameters_is_not_coerced(kernel: Kernel):
    @kernel_function
    def func_optional(
        count: int | None = None,
        label: Annotated[str | None, "A label"] = None,
        item: CustomTypeDataclass | None = None,
    ) -> Any:
        return (count, label, item)

    func = kernel.add_function(plugin_name="test", function=func_optional)

    res = await kernel.invoke(func, arguments=KernelArguments(count=None, label=None, item=None))
    assert res.value == (None, None, None)

    res = await kernel.invoke(func, arguments=KernelArguments(count="3", label="x"))
    assert res.value == (3, "x", None)


async def test_explicit_none_for_nullable_parameters_with_non_none_default(kernel: Kernel):
    @kernel_function
    def func_nullable_default(
        label: str | None = "fallback",
        count: int | None = 5,
        note: Annotated[str | None, "A note"] = "n",
    ) -> Any:
        return (label, count, note)

    func = kernel.add_function(plugin_name="test", function=func_nullable_default)

    res = await kernel.invoke(func, arguments=KernelArguments(label=None, count=None, note=None))
    assert res.value == (None, None, None)

    res = await kernel.invoke(func, arguments=KernelArguments(label="x", count="7"))
    assert res.value == ("x", 7, "n")


async def test_explicit_none_for_non_optional_parameters_raises(kernel: Kernel):
    @kernel_function
    def func_required(count: int) -> int:
        return count

    @kernel_function
    def func_int_default(count: int = 5) -> int:
        return count

    for method in (func_required, func_int_default):
        func = KernelFunction.from_method(method, "test")
        with pytest.raises(FunctionExecutionException, match="Parameter count is expected to be parsed"):
            await func.invoke(kernel=kernel, arguments=KernelArguments(count=None))


async def test_default_handling(kernel: Kernel):
    @kernel_function
    def func_default(input: str = "test"):
        return input

    func = kernel.add_function(plugin_name="test", function_name="func_default", function=func_default)

    res = await kernel.invoke(func)
    assert str(res) == "test"


async def test_default_handling_2(kernel: Kernel):
    @kernel_function
    def func_default(base: str, input: str = "test"):
        return input

    func = kernel.add_function(plugin_name="test", function_name="func_default", function=func_default)

    res = await kernel.invoke(func, base="base")
    assert str(res) == "test"


@pytest.mark.parametrize(
    ("param_type", "value"),
    [
        (CustomTypeNonPydantic, CustomTypeNonPydantic("1", "Ada")),
        (CustomTypeDataclass, CustomTypeDataclass("1", "Ada")),
        (SingleFieldDataclass, SingleFieldDataclass("Ada")),
        (CustomTypeNonPydantic, DerivedCustomType("1", "Ada")),
        (CustomTypeDataclass, DerivedDataclass("1", "Ada")),
    ],
)
async def test_invoke_preserves_typed_instance(kernel, param_type, value):
    @kernel_function
    def identity(param: param_type) -> Any:
        return param

    func = kernel.add_function(plugin_name="test", function=identity)
    for _ in range(2):
        result = await kernel.invoke(func, arguments=KernelArguments(param=value))
        assert result.value is value


@pytest.mark.parametrize("input_kind", ["dicts", "instances", "mixed"])
async def test_invoke_list_of_typed_instances(kernel, input_kind):
    @kernel_function
    def identity(param: list[CustomTypeDataclass]) -> Any:
        return param

    values = [CustomTypeDataclass("1", "Ada"), CustomTypeDataclass("2", "Grace")]
    arguments = [
        {"id": value.id, "name": value.name}
        if input_kind == "dicts" or (input_kind == "mixed" and index == 1)
        else value
        for index, value in enumerate(values)
    ]
    func = kernel.add_function(plugin_name="test", function=identity)
    result = await kernel.invoke(func, arguments=KernelArguments(param=arguments))
    assert result.value == values
    if input_kind != "dicts":
        assert result.value[0] is values[0]


async def test_invoke_typed_instance_returned_by_function(kernel):
    value = CustomTypeDataclass("1", "Ada")

    @kernel_function
    def produce() -> CustomTypeDataclass:
        return value

    @kernel_function
    def consume(param: CustomTypeDataclass) -> str:
        assert param is value
        return param.name

    producer = kernel.add_function(plugin_name="test", function=produce)
    consumer = kernel.add_function(plugin_name="test", function=consume)
    produced = await kernel.invoke(producer)
    result = await kernel.invoke(consumer, arguments=KernelArguments(param=produced.value))
    assert result.value == "Ada"


async def test_invoke_pydantic_instance_still_revalidated(kernel):
    @kernel_function
    def identity(param: RevalidatedCustomType) -> Any:
        return param

    func = kernel.add_function(plugin_name="test", function=identity)
    value = RevalidatedCustomType(id="1", name="Ada")
    result = await kernel.invoke(func, arguments=KernelArguments(param=value))
    assert result.value == value
    assert result.value is not value

    value.id = 123
    with pytest.raises(KernelInvokeException):
        await kernel.invoke(func, arguments=KernelArguments(param=value))


@pytest.mark.parametrize("value", [True, "7", 7])
def test_parse_integer_still_coerces_values(get_custom_type_function_nonpydantic, value):
    result = get_custom_type_function_nonpydantic._parse_parameter(value, int)
    assert type(result) is int
    assert result == int(value)


def test_parse_list_of_objects(get_custom_type_function_pydantic):
    func = get_custom_type_function_pydantic

    param_type = list[CustomType]
    value = [{"id": "1", "name": "John"}, {"id": "2", "name": "Jane"}]
    result = func._parse_parameter(value, param_type)
    assert isinstance(result, list)
    assert len(result) == 2
    assert all(isinstance(item, CustomType) for item in result)


def test_parse_individual_object(get_custom_type_function_pydantic):
    value = {"id": "2", "name": "Jane"}
    func = get_custom_type_function_pydantic
    result = func._parse_parameter(value, CustomType)
    assert isinstance(result, CustomType)
    assert result.id == "2"
    assert result.name == "Jane"


def test_parse_non_list_raises_exception(get_custom_type_function_pydantic):
    func = get_custom_type_function_pydantic
    param_type = list[CustomType]
    value = {"id": "2", "name": "Jane"}
    with pytest.raises(FunctionExecutionException, match=r"Expected a list for .*"):
        func._parse_parameter(value, param_type)


def test_parse_invalid_dict_raises_exception(get_custom_type_function_pydantic):
    func = get_custom_type_function_pydantic
    value = {"id": "1"}
    with pytest.raises(FunctionExecutionException, match=r"Parameter is expected to be parsed to .*"):
        func._parse_parameter(value, CustomType)


def test_parse_invalid_value_raises_exception(get_custom_type_function_pydantic):
    func = get_custom_type_function_pydantic
    value = "invalid_value"
    with pytest.raises(FunctionExecutionException, match=r"Parameter is expected to be parsed to .*"):
        func._parse_parameter(value, CustomType)


def test_parse_invalid_list_raises_exception(get_custom_type_function_pydantic):
    func = get_custom_type_function_pydantic
    param_type = list[CustomType]
    value = ["invalid_value"]
    with pytest.raises(FunctionExecutionException, match=r"Parameter is expected to be parsed to .*"):
        func._parse_parameter(value, param_type)


def test_parse_dict_with_init_non_pydantic(get_custom_type_function_nonpydantic):
    func = get_custom_type_function_nonpydantic
    value = {"id": "3", "name": "Alice"}
    result = func._parse_parameter(value, CustomTypeNonPydantic)
    assert isinstance(result, CustomTypeNonPydantic)
    assert result.id == "3"
    assert result.name == "Alice"


def test_parse_invalid_dict_raises_exception_new(get_custom_type_function_nonpydantic):
    func = get_custom_type_function_nonpydantic
    value = {"wrong_key": "3", "name": "Alice"}
    with pytest.raises(FunctionExecutionException, match=r"Parameter is expected to be parsed to .*"):
        func._parse_parameter(value, CustomTypeNonPydantic)


def test_gather_function_parameters_exception_handling(get_custom_type_function_pydantic):
    kernel = Mock(spec=Kernel)  # Mock kernel
    func = get_custom_type_function_pydantic
    _rebuild_function_invocation_context()
    context = FunctionInvocationContext(kernel=kernel, function=func, arguments=KernelArguments(param="test"))

    with pytest.raises(FunctionExecutionException, match=r"Parameter param is expected to be parsed to .* but is not."):
        func.gather_function_parameters(context)


@pytest.mark.parametrize(
    ("mode"),
    [
        ("python"),
        ("json"),
    ],
)
def test_function_model_dump(get_custom_type_function_pydantic, mode):
    func: KernelFunctionFromMethod = get_custom_type_function_pydantic
    model_dump = func.model_dump(mode=mode)
    assert isinstance(model_dump, dict)
    assert "metadata" in model_dump
    assert len(model_dump["metadata"]["parameters"]) == 1


def test_function_model_dump_json(get_custom_type_function_pydantic):
    func = get_custom_type_function_pydantic
    model_dump = func.model_dump_json()
    assert isinstance(model_dump, str)
    assert "metadata" in model_dump


async def test_as_agent_framework_tool_creates_function_tool(monkeypatch):
    created: dict[str, Any] = {}

    class FakeFunctionTool:
        def __init__(self, **kwargs: Any) -> None:
            created.update(kwargs)

    # agent_framework is an optional dependency, so a stand-in module exposes only the current FunctionTool API.
    fake_agent_framework = types.ModuleType("agent_framework")
    fake_agent_framework.FunctionTool = FakeFunctionTool  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "agent_framework", fake_agent_framework)

    @kernel_function(name="get_weather", description="Gets the weather.")
    def get_weather(location: Annotated[str, "The location."]) -> str:
        return f"Sunny in {location}"

    func = KernelFunctionFromMethod(method=get_weather, plugin_name="weather")

    tool = func.as_agent_framework_tool()

    assert isinstance(tool, FakeFunctionTool)
    assert created["name"] == "get_weather"
    assert created["description"] == "Gets the weather."
    assert "location" in created["input_model"].model_fields
    assert await created["func"](location="Seattle") == '"Sunny in Seattle"'


async def test_function_invoke_accepts_valid_typed_dict_argument(kernel: Kernel):
    @kernel_function
    def typed_dict_function(value: dict[str, int]) -> dict[str, int]:
        return value

    function = KernelFunction.from_method(typed_dict_function, "test")
    result = await function.invoke(kernel=kernel, arguments=KernelArguments(value={"first": 1, "second": 2}))

    assert result.value == {"first": 1, "second": 2}


async def test_function_invoke_rejects_invalid_typed_dict_argument(kernel: Kernel):
    invoked = False

    @kernel_function
    def typed_dict_function(value: dict[str, int]) -> dict[str, int]:
        nonlocal invoked
        invoked = True
        return value

    function = KernelFunction.from_method(typed_dict_function, "test")

    with pytest.raises(
        FunctionExecutionException,
        match=r"Parameter value is expected to be parsed to .* but is not\.",
    ):
        await function.invoke(
            kernel=kernel,
            arguments=KernelArguments(value={"first": "not-an-integer"}),
        )

    assert not invoked


async def test_function_invoke_rejects_invalid_union_argument(kernel: Kernel):
    invoked = False

    @kernel_function
    def union_function(value: int | str) -> int | str:
        nonlocal invoked
        invoked = True
        return value

    function = KernelFunction.from_method(union_function, "test")

    with pytest.raises(
        FunctionExecutionException,
        match=r"Parameter value is expected to be parsed to .* but is not\.",
    ):
        await function.invoke(
            kernel=kernel,
            arguments=KernelArguments(value={"unexpected": "value"}),
        )

    assert not invoked


@pytest.mark.parametrize("value", [42, "valid"])
async def test_function_invoke_accepts_valid_union_argument(kernel: Kernel, value: int | str):
    @kernel_function
    def union_function(value: int | str) -> int | str:
        return value

    function = KernelFunction.from_method(union_function, "test")
    result = await function.invoke(kernel=kernel, arguments=KernelArguments(value=value))

    assert result.value == value


class CustomArgument:
    """Plain Python class used to verify arbitrary types survive union validation."""

    def __init__(self, label: str) -> None:
        self.label = label


async def test_function_invoke_accepts_valid_primitive_in_custom_union(kernel: Kernel):
    @kernel_function
    def custom_union_function(value: CustomArgument | str) -> str:
        return value if isinstance(value, str) else value.label

    function = KernelFunction.from_method(custom_union_function, "test")
    result = await function.invoke(kernel=kernel, arguments=KernelArguments(value="plain"))

    assert result.value == "plain"


async def test_function_invoke_accepts_custom_instance_in_custom_union(kernel: Kernel):
    @kernel_function
    def custom_union_function(value: CustomArgument | str) -> str:
        return value if isinstance(value, str) else value.label

    function = KernelFunction.from_method(custom_union_function, "test")
    instance = CustomArgument("instance")
    result = await function.invoke(kernel=kernel, arguments=KernelArguments(value=instance))

    assert result.value == "instance"


async def test_function_invoke_rejects_invalid_custom_union_argument(kernel: Kernel):
    invoked = False

    @kernel_function
    def custom_union_function(value: CustomArgument | str) -> str:
        nonlocal invoked
        invoked = True
        return value if isinstance(value, str) else value.label

    function = KernelFunction.from_method(custom_union_function, "test")

    with pytest.raises(
        FunctionExecutionException,
        match=r"Parameter value is expected to be parsed to .* but is not\.",
    ):
        await function.invoke(kernel=kernel, arguments=KernelArguments(value={"unexpected": "value"}))

    assert not invoked


class Widget:
    def __init__(self, label: str) -> None:
        self.label = label


@kernel_function
def forward_referenced_widget_picker(value: Union["Widget", int]) -> str:
    return value.label if isinstance(value, Widget) else str(value)


@pytest.mark.parametrize(
    ("value", "expected"),
    [(Widget("ok"), "ok"), (1, "1")],
    ids=["widget", "integer"],
)
async def test_function_invoke_resolves_module_forward_reference(kernel: Kernel, value: Widget | int, expected: str):
    function = KernelFunction.from_method(forward_referenced_widget_picker, "test")
    result = await function.invoke(kernel=kernel, arguments=KernelArguments(value=value))

    assert result.value == expected


async def test_function_invoke_resolves_closure_forward_reference(kernel: Kernel):
    class ClosureWidget:
        def __init__(self, label: str) -> None:
            self.label = label

    @kernel_function
    def pick(value: Union["ClosureWidget", int]) -> str:
        return value.label if isinstance(value, ClosureWidget) else str(value)

    function = KernelFunction.from_method(pick, "test")
    instance = ClosureWidget("closed")
    result = await function.invoke(kernel=kernel, arguments=KernelArguments(value=instance))

    assert result.value == "closed"


async def test_function_invoke_passes_through_unresolvable_forward_reference(kernel: Kernel):
    invoked = False

    @kernel_function
    def pick(value: Union["UndefinedWidget", int]) -> int:
        nonlocal invoked
        invoked = True
        return value

    function = KernelFunction.from_method(pick, "test")

    result = await function.invoke(kernel=kernel, arguments=KernelArguments(value=1))

    assert result.value == 1
    assert invoked


@pytest.mark.parametrize(("use_local", "expected"), [(True, "local"), (False, "1")])
async def test_function_invoke_passes_through_factory_local_forward_reference(
    kernel: Kernel, use_local: bool, expected: str
):
    def make_picker():
        class LocalWidget:
            def __init__(self, label: str) -> None:
                self.label = label

        @kernel_function
        def pick(value: Union["LocalWidget", int]) -> str:
            return value.label if hasattr(value, "label") else str(value)

        return LocalWidget, pick

    local_widget, pick = make_picker()
    assert getclosurevars(pick).nonlocals == {}

    function = KernelFunction.from_method(pick, "test")
    value = local_widget("local") if use_local else 1
    result = await function.invoke(kernel=kernel, arguments=KernelArguments(value=value))

    assert result.value == expected


async def test_function_invoke_still_validates_string_literal(kernel: Kernel):
    invoked = False

    @kernel_function
    def pick(value: Literal["allowed"]) -> str:
        nonlocal invoked
        invoked = True
        return value

    function = KernelFunction.from_method(pick, "test")

    with pytest.raises(FunctionExecutionException):
        await function.invoke(kernel=kernel, arguments=KernelArguments(value="rejected"))

    assert not invoked
