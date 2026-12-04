# Copyright (c) Microsoft. All rights reserved.

import logging

from pytest import mark, raises

from semantic_kernel.exceptions import NamedArgBlockSyntaxError
from semantic_kernel.functions.kernel_arguments import KernelArguments
from semantic_kernel.kernel import Kernel
from semantic_kernel.template_engine.blocks.block_types import BlockTypes
from semantic_kernel.template_engine.blocks.named_arg_block import NamedArgBlock
from semantic_kernel.template_engine.blocks.val_block import ValBlock
from semantic_kernel.template_engine.blocks.var_block import VarBlock

logger = logging.getLogger(__name__)


def test_init_with_var():
    named_arg_block = NamedArgBlock(content="test=$test_var")
    assert named_arg_block.content == "test=$test_var"
    assert named_arg_block.name == "test"
    assert named_arg_block.variable.name == "test_var"
    assert isinstance(named_arg_block.variable, VarBlock)


def test_init_with_val():
    named_arg_block = NamedArgBlock(content="test='test_val'")
    assert named_arg_block.content == "test='test_val'"
    assert named_arg_block.name == "test"
    assert named_arg_block.value.value == "test_val"
    assert isinstance(named_arg_block.value, ValBlock)


@mark.parametrize(
    ("content", "expected"),
    [
        ('test="it\'s ready"', "it's ready"),
        ("test='say \"hi\"'", 'say "hi"'),
    ],
    ids=["apostrophe_in_double_quotes", "double_quote_in_single_quotes"],
)
def test_init_with_val_containing_other_quote_char(content, expected):
    # A quoted value follows the same rules as a ValBlock, so it may contain
    # the other quote character.
    named_arg_block = NamedArgBlock(content=content)
    assert named_arg_block.name == "test"
    assert isinstance(named_arg_block.value, ValBlock)
    assert named_arg_block.value.value == expected


@mark.parametrize(
    "content",
    ["test='first'junk'", 'test="first"junk"', "test=''value'"],
    ids=["trailing_junk_single_quotes", "trailing_junk_double_quotes", "leading_quote"],
)
def test_init_rejects_an_unescaped_matching_quote_in_the_value(content):
    # The value ends at the first quote that matches the opening one, so anything after
    # it, or a quote right after the opening one, is a syntax error rather than part of
    # the value.
    with raises(NamedArgBlockSyntaxError, match=rf".*{content}.*"):
        NamedArgBlock(content=content)


def test_init_with_val_containing_a_caret():
    # A caret is an ordinary character in a value.
    assert NamedArgBlock(content="test='a^b'").value.value == "a^b"


def test_init_with_val_starting_with_a_newline():
    # Like a ValBlock, a value may span lines, also when it starts with a newline.
    assert NamedArgBlock(content="test='\nready'").value.value == "\nready"


def test_type_property():
    named_arg_block = NamedArgBlock(content="test=$test_var")
    assert named_arg_block.type == BlockTypes.NAMED_ARG


@mark.parametrize(
    "content",
    [
        "=$test_var",
        "test=$test-var",
        "test='test_val\"",
        "test=''",
        "test=$",
    ],
    ids=["no_name", "invalid_var", "invalid_val", "empty_val", "empty_var"],
)
def test_syntax_error(content):
    match = content.replace("$", "\\$") if "$" in content else content
    with raises(NamedArgBlockSyntaxError, match=rf".*{match}.*"):
        NamedArgBlock(content=content)


def test_render():
    named_arg_block = NamedArgBlock(content="test=$test_var")
    rendered_value = named_arg_block.render(Kernel(), KernelArguments(test_var="test_value"))
    assert rendered_value == "test_value"


def test_render_variable_not_found():
    named_arg_block = NamedArgBlock(content="test=$test_var")
    rendered_value = named_arg_block.render(Kernel(), KernelArguments())
    assert rendered_value == ""


def test_init_minimal_var():
    block = NamedArgBlock(content="a=$a")
    assert block.name == "a"
    assert block.variable.name == "a"


def test_init_minimal_val():
    block = NamedArgBlock(content="a='a'")
    assert block.name == "a"
    assert block.value.value == "a"


def test_init_empty():
    with raises(NamedArgBlockSyntaxError, match=r".*"):
        NamedArgBlock(content="")


def test_it_trims_spaces():
    assert NamedArgBlock(content="  a=$x  ").content == "a=$x"


def test_it_ignores_spaces_around():
    target = NamedArgBlock(content="  a=$var \n ")
    assert target.content == "a=$var"


def test_it_renders_to_empty_string_without_variables():
    target = NamedArgBlock(content="  a=$var \n ")
    result = target.render(Kernel(), None)
    assert result == ""


def test_it_renders_to_empty_string_if_variable_is_missing():
    target = NamedArgBlock(content="  a=$var \n ")
    result = target.render(Kernel(), KernelArguments(foo="bar"))
    assert result == ""


def test_it_renders_to_variable_value_when_available():
    target = NamedArgBlock(content="  a=$var \n ")
    result = target.render(Kernel(), KernelArguments(foo="bar", var="able"))
    assert result == "able"


def test_it_renders_to_value():
    target = NamedArgBlock(content="  a='var' \n ")
    result = target.render(Kernel(), None)
    assert result == "var"
