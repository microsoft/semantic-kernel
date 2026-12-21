# Copyright (c) Microsoft. All rights reserved.

from typing import Optional

import pytest

from semantic_kernel import Kernel
from semantic_kernel.exceptions import KernelInvokeException
from semantic_kernel.functions import KernelArguments, kernel_function


class BoolPlugin:
    @kernel_function(name="check", description="check")
    def check(self, flag: bool) -> bool:
        return flag

    @kernel_function(name="flags", description="flags")
    def flags(self, flags: list[bool]) -> list[bool]:
        return flags

    @kernel_function(name="opt", description="opt")
    def opt(self, flag: Optional[bool] = None) -> Optional[bool]:
        return flag


@pytest.fixture
def kernel() -> Kernel:
    kernel = Kernel()
    kernel.add_plugin(BoolPlugin(), plugin_name="p")
    return kernel


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("false", False),
        ("False", False),
        ("0", False),
        ("no", False),
        ("off", False),
        ("true", True),
        ("1", True),
        ("yes", True),
        (False, False),
        (True, True),
        (0, False),
        (1, True),
    ],
)
async def test_bool_parameter_string_parsing(kernel: Kernel, value, expected: bool) -> None:
    result = await kernel.invoke(plugin_name="p", function_name="check", arguments=KernelArguments(flag=value))
    assert result.value is expected


async def test_bool_list_parameter_string_parsing(kernel: Kernel) -> None:
    result = await kernel.invoke(
        plugin_name="p",
        function_name="flags",
        arguments=KernelArguments(flags=["false", "true", "0"]),
    )
    assert result.value == [False, True, False]


async def test_optional_bool_parameter_string_parsing(kernel: Kernel) -> None:
    result = await kernel.invoke(plugin_name="p", function_name="opt", arguments=KernelArguments(flag="false"))
    assert result.value is False


@pytest.mark.parametrize("value", ["maybe", "2", "", []])
async def test_bool_parameter_invalid_value_raises(kernel: Kernel, value) -> None:
    with pytest.raises(KernelInvokeException):
        await kernel.invoke(plugin_name="p", function_name="check", arguments=KernelArguments(flag=value))
