# Copyright (c) Microsoft. All rights reserved.

from xml.etree.ElementTree import XML, tostring  # nosec

import pytest
from pydantic import BaseModel

from semantic_kernel.contents.function_call_content import FunctionCallContent
from semantic_kernel.exceptions.content_exceptions import (
    ContentAdditionException,
    FunctionCallInvalidArgumentsException,
    FunctionCallInvalidNameException,
)
from semantic_kernel.functions.kernel_arguments import KernelArguments


def test_init_from_names():
    # Test initializing function call from names
    fc = FunctionCallContent(function_name="Function", plugin_name="Test", arguments="""{"input": "world"}""")
    assert fc.name == "Test-Function"
    assert fc.function_name == "Function"
    assert fc.plugin_name == "Test"
    assert fc.arguments == """{"input": "world"}"""
    assert str(fc) == 'Test-Function({"input": "world"})'


def test_init_dict_args():
    # Test initializing function call with the args already as a dictionary
    fc = FunctionCallContent(function_name="Function", plugin_name="Test", arguments={"input": "world"})
    assert fc.name == "Test-Function"
    assert fc.function_name == "Function"
    assert fc.plugin_name == "Test"
    assert fc.arguments == {"input": "world"}
    assert str(fc) == 'Test-Function({"input": "world"})'


def test_init_with_metadata():
    # Test initializing function call from names
    fc = FunctionCallContent(function_name="Function", plugin_name="Test", metadata={"test": "test"})
    assert fc.name == "Test-Function"
    assert fc.function_name == "Function"
    assert fc.plugin_name == "Test"
    assert fc.metadata == {"test": "test"}


def test_function_call(function_call: FunctionCallContent):
    assert function_call.name == "Test-Function"
    assert function_call.arguments == """{"input": "world"}"""
    assert function_call.function_name == "Function"
    assert function_call.plugin_name == "Test"


def test_add(function_call: FunctionCallContent):
    # Test adding two function calls
    fc2 = FunctionCallContent(id="test", name="Test-Function", arguments="""{"input2": "world2"}""")
    fc3 = function_call + fc2
    assert fc3.name == "Test-Function"
    assert fc3.arguments == """{"input": "world"}{"input2": "world2"}"""


def test_add_empty():
    # Test adding two function calls
    fc1 = FunctionCallContent(id="test1", name="Test-Function", arguments=None)
    fc2 = FunctionCallContent(id="test1", name="Test-Function", arguments="")
    fc3 = fc1 + fc2
    assert fc3.name == "Test-Function"
    assert fc3.arguments == "{}"
    fc1 = FunctionCallContent(id="test1", name="Test-Function", arguments="""{"input2": "world2"}""")
    fc2 = FunctionCallContent(id="test1", name="Test-Function", arguments="")
    fc3 = fc1 + fc2
    assert fc3.name == "Test-Function"
    assert fc3.arguments == """{"input2": "world2"}"""
    fc1 = FunctionCallContent(id="test1", name="Test-Function", arguments="{}")
    fc2 = FunctionCallContent(id="test1", name="Test-Function", arguments="""{"input2": "world2"}""")
    fc3 = fc1 + fc2
    assert fc3.name == "Test-Function"
    assert fc3.arguments == """{"input2": "world2"}"""


def test_add_none(function_call: FunctionCallContent):
    # Test adding two function calls with one being None
    fc2 = None
    fc3 = function_call + fc2
    assert fc3.name == "Test-Function"
    assert fc3.arguments == """{"input": "world"}"""


def test_add_dict_args():
    # Test adding two function calls
    fc1 = FunctionCallContent(id="test1", name="Test-Function", arguments={"input1": "world"})
    fc2 = FunctionCallContent(id="test1", name="Test-Function", arguments={"input2": "world2"})
    fc3 = fc1 + fc2
    assert fc3.name == "Test-Function"
    assert fc3.arguments == {"input1": "world", "input2": "world2"}


def test_add_one_dict_args_fail():
    # Test adding two function calls
    fc1 = FunctionCallContent(id="test1", name="Test-Function", arguments="""{"input1": "world"}""")
    fc2 = FunctionCallContent(id="test1", name="Test-Function", arguments={"input2": "world2"})
    with pytest.raises(ContentAdditionException):
        fc1 + fc2


def test_add_fail_id():
    # Test adding two function calls
    fc1 = FunctionCallContent(id="test1", name="Test-Function", arguments="""{"input2": "world2"}""")
    fc2 = FunctionCallContent(id="test2", name="Test-Function", arguments="""{"input2": "world2"}""")
    with pytest.raises(ContentAdditionException):
        fc1 + fc2


def test_add_fail_index():
    # Test adding two function calls
    fc1 = FunctionCallContent(id="test", index=0, name="Test-Function", arguments="""{"input2": "world2"}""")
    fc2 = FunctionCallContent(id="test", index=1, name="Test-Function", arguments="""{"input2": "world2"}""")
    with pytest.raises(ContentAdditionException):
        fc1 + fc2


def test_parse_arguments(function_call: FunctionCallContent):
    # Test parsing arguments to dictionary
    assert function_call.parse_arguments() == {"input": "world"}


def test_parse_arguments_dict():
    # Test parsing arguments to dictionary
    fc = FunctionCallContent(id="test", name="Test-Function", arguments={"input": "world"})
    assert fc.parse_arguments() == {"input": "world"}


def test_parse_arguments_none():
    # Test parsing arguments to dictionary
    fc = FunctionCallContent(id="test", name="Test-Function")
    assert fc.parse_arguments() is None


def test_parse_arguments_single_quotes():
    # Test parsing arguments that are single quoted
    fc = FunctionCallContent(id="test", name="Test-Function", arguments="{'input': 'world'}")
    assert fc.parse_arguments() == {"input": "world"}

    fc = FunctionCallContent(id="test", name="Test-Function", arguments="{'input': 'Let\\'s go'}")
    assert fc.parse_arguments() == {"input": "Let's go"}

    # Note this the below test is not a valid json string
    fc = FunctionCallContent(id="test", name="Test-Function", arguments="{'input': 'Let's go'}")
    with pytest.raises(FunctionCallInvalidArgumentsException):
        fc.parse_arguments()


def test_parse_arguments_fail():
    # Test parsing arguments to dictionary
    fc = FunctionCallContent(id=None, name="Test-Function", arguments="""{"input": "world}""")
    with pytest.raises(FunctionCallInvalidArgumentsException):
        fc.parse_arguments()


def test_to_kernel_arguments(function_call: FunctionCallContent):
    # Test parsing arguments to variables
    arguments = KernelArguments()
    assert isinstance(function_call.to_kernel_arguments(), KernelArguments)
    arguments.update(function_call.to_kernel_arguments())
    assert arguments["input"] == "world"


def test_to_kernel_arguments_none():
    # Test parsing arguments to variables
    fc = FunctionCallContent(id="test", name="Test-Function")
    assert fc.to_kernel_arguments() == KernelArguments()


def test_split_name(function_call: FunctionCallContent):
    # Test splitting the name into plugin and function name
    assert function_call.split_name() == ["Test", "Function"]


def test_split_name_name_only():
    # Test splitting the name into plugin and function name
    fc = FunctionCallContent(id="test", name="Function")
    assert fc.split_name() == ["", "Function"]


def test_split_name_dict(function_call: FunctionCallContent):
    # Test splitting the name into plugin and function name
    assert function_call.split_name_dict() == {"plugin_name": "Test", "function_name": "Function"}


def test_split_name_none():
    fc = FunctionCallContent(id="1234")
    with pytest.raises(FunctionCallInvalidNameException):
        fc.split_name()


def test_fc_dump(function_call: FunctionCallContent):
    # Test dumping the function call to dictionary
    dumped = function_call.model_dump(exclude_none=True)
    assert dumped == {
        "content_type": "function_call",
        "id": "test",
        "name": "Test-Function",
        "function_name": "Function",
        "plugin_name": "Test",
        "arguments": '{"input": "world"}',
        "metadata": {},
    }


def test_fc_dump_json(function_call: FunctionCallContent):
    # Test dumping the function call to dictionary
    dumped = function_call.model_dump_json(exclude_none=True)
    assert (
        dumped
        == """{"metadata":{},"content_type":"function_call","id":"test","name":"Test-Function","function_name":"Function","plugin_name":"Test","arguments":"{\\"input\\": \\"world\\"}"}"""  # noqa: E501
    )


def test_hash_with_nested_dict_arguments():
    fc = FunctionCallContent(
        id="test",
        name="Test-Function",
        arguments={"cities": ["Paris", "Rome"], "options": {"units": "metric"}},
    )
    same = FunctionCallContent(
        id="test",
        name="Test-Function",
        arguments={"options": {"units": "metric"}, "cities": ["Paris", "Rome"]},
    )
    other = FunctionCallContent(id="test", name="Test-Function", arguments={"cities": ["Oslo"]})
    assert hash(fc) == hash(same)
    assert hash(fc) != hash(other)
    assert len({fc, same, other}) == 2


def _colliding_sets():
    first = set()
    second = set()
    for value in (0, 8, 16, 24):
        first.add(value)
    for value in (24, 16, 8, 0):
        second.add(value)
    return first, second


@pytest.mark.parametrize(
    "build",
    [
        lambda s: {"values": s},
        lambda s: {"outer": {"values": s}},
        lambda s: {"outer": [s, {"inner": s}]},
        lambda s: {"outer": ({"x": [s]},)},
    ],
)
def test_hash_with_sets_in_different_order(build):
    first, second = _colliding_sets()
    assert list(first) != list(second)
    fc = FunctionCallContent(id="test", name="Test-Function", arguments=build(first))
    same = FunctionCallContent(id="test", name="Test-Function", arguments=build(second))
    assert fc == same
    assert hash(fc) == hash(same)
    assert same in {fc}
    assert {fc: 1}[same] == 1


class _SetHolder(BaseModel):
    values: set[int]


@pytest.mark.parametrize(
    "build",
    [
        lambda m: {"model": m},
        lambda m: {"outer": {"model": m}},
        lambda m: {"outer": [m, {"inner": m}]},
        lambda m: {"outer": ({"x": [m]},)},
    ],
)
def test_hash_with_model_set_fields_in_different_order(build):
    first, second = _colliding_sets()
    assert list(first) != list(second)
    fc = FunctionCallContent(id="test", name="Test-Function", arguments=build(_SetHolder(values=first)))
    same = FunctionCallContent(id="test", name="Test-Function", arguments=build(_SetHolder(values=second)))
    assert fc == same
    assert hash(fc) == hash(same)
    assert same in {fc}
    assert {fc: 1}[same] == 1


def test_element_round_trip_keeps_call_id_and_index():
    fc = FunctionCallContent(id="id1", call_id="call1", index=0, name="p.f", arguments="{}")
    restored = FunctionCallContent.from_element(XML(tostring(fc.to_element(), encoding="unicode")))
    assert restored.id == "id1"
    assert restored.call_id == "call1"
    assert restored.index == 0
    assert restored.name == "p.f"
    assert restored.arguments == "{}"


def test_element_round_trip_leaves_call_id_and_index_unset():
    fc = FunctionCallContent(id="id1", name="p.f", arguments="{}")
    element = fc.to_element()
    assert element.get("call_id") is None
    assert element.get("index") is None
    restored = FunctionCallContent.from_element(element)
    assert restored.call_id is None
    assert restored.index is None
