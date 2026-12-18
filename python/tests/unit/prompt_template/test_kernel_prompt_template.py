# Copyright (c) Microsoft. All rights reserved.

import pytest

from semantic_kernel.connectors.ai.prompt_execution_settings import PromptExecutionSettings
from semantic_kernel.exceptions.template_engine_exceptions import TemplateRenderException
from semantic_kernel.functions.kernel_arguments import KernelArguments
from semantic_kernel.functions.kernel_function import KernelFunction
from semantic_kernel.functions.kernel_function_decorator import kernel_function
from semantic_kernel.kernel import Kernel
from semantic_kernel.prompt_template.input_variable import InputVariable
from semantic_kernel.prompt_template.kernel_prompt_template import KernelPromptTemplate
from semantic_kernel.prompt_template.prompt_template_config import PromptTemplateConfig
from semantic_kernel.template_engine.blocks.var_block import VarBlock


def create_kernel_prompt_template(template: str, allow_dangerously_set_content: bool = False) -> KernelPromptTemplate:
    return KernelPromptTemplate(
        prompt_template_config=PromptTemplateConfig(
            name="test",
            description="test",
            template=template,
            allow_dangerously_set_content=allow_dangerously_set_content,
        )
    )


def test_init():
    template = KernelPromptTemplate(
        prompt_template_config=PromptTemplateConfig(name="test", description="test", template="{{$input}}")
    )
    assert template._blocks == [VarBlock(content="$input", name="input")]
    assert len(template._blocks) == 1


def test_init_validate_template_format_fail():
    with pytest.raises(ValueError):
        KernelPromptTemplate(
            prompt_template_config=PromptTemplateConfig(
                name="test", description="test", template="{{$input}}", template_format="handlebars"
            )
        )


def test_input_variables():
    config = PromptTemplateConfig(name="test", description="test", template="{{plug.func input=$input}}")
    assert config.input_variables == []
    KernelPromptTemplate(prompt_template_config=config)
    assert config.input_variables[0] == InputVariable(name="input")


def test_config_without_prompt():
    config = PromptTemplateConfig(name="test", description="test")
    template = KernelPromptTemplate(prompt_template_config=config)
    assert template._blocks == []


def test_extract_from_empty():
    blocks = create_kernel_prompt_template(None)._blocks
    assert len(blocks) == 0

    blocks = create_kernel_prompt_template("")._blocks
    assert len(blocks) == 0


async def test_it_renders_code_using_input(kernel: Kernel):
    arguments = KernelArguments()

    @kernel_function(name="function")
    def my_function(arguments: KernelArguments) -> str:
        return f"F({arguments.get('input')})"

    func = KernelFunction.from_method(my_function, "test")
    assert func is not None
    kernel.add_function("test", func)

    arguments["input"] = "INPUT-BAR"
    template = "foo-{{test.function}}-baz"
    target = create_kernel_prompt_template(template, allow_dangerously_set_content=True)
    result = await target.render(kernel, arguments)

    assert result == "foo-F(INPUT-BAR)-baz"


async def test_it_renders_template_syntax_in_arguments_as_literal_text(kernel: Kernel):
    calls = 0

    @kernel_function(name="function")
    def my_function() -> str:
        nonlocal calls
        calls += 1
        return "unexpected"

    func = KernelFunction.from_method(my_function, "test")
    assert func is not None
    kernel.add_function("test", func)

    template_syntax = "{{test.function}}"
    target = create_kernel_prompt_template("{{$input}}")
    result = await target.render(kernel, KernelArguments(input=template_syntax))

    assert result == template_syntax
    assert calls == 0


async def test_it_renders_code_using_variables(kernel: Kernel):
    arguments = KernelArguments()

    @kernel_function(name="function")
    def my_function(myVar: str) -> str:
        return f"F({myVar})"

    func = KernelFunction.from_method(my_function, "test")
    assert func is not None
    kernel.add_function("test", func)

    arguments["myVar"] = "BAR"
    template = "foo-{{test.function $myVar}}-baz"
    target = create_kernel_prompt_template(template, allow_dangerously_set_content=True)
    result = await target.render(kernel, arguments)

    assert result == "foo-F(BAR)-baz"


async def test_it_renders_code_using_variables_async(kernel: Kernel):
    arguments = KernelArguments()

    @kernel_function(name="function")
    async def my_function(myVar: str) -> str:
        return myVar

    func = KernelFunction.from_method(my_function, "test")
    assert func is not None
    kernel.add_function("test", func)

    arguments["myVar"] = "BAR"

    template = "foo-{{test.function $myVar}}-baz"

    target = create_kernel_prompt_template(template, allow_dangerously_set_content=True)
    result = await target.render(kernel, arguments)

    assert result == "foo-BAR-baz"


async def test_it_renders_code_with_falsy_results(kernel: Kernel):
    arguments = KernelArguments()

    @kernel_function(name="subtract")
    def subtract(a: int, b: int) -> int:
        return a - b

    @kernel_function(name="is_even")
    def is_even(a: int) -> bool:
        return a % 2 == 0

    kernel.add_function("math", KernelFunction.from_method(subtract, "math"))
    kernel.add_function("math", KernelFunction.from_method(is_even, "math"))

    arguments["x"] = 5
    arguments["y"] = 5
    arguments["z"] = 3
    template = "The result is: {{math.subtract a=$x b=$y}} and even={{math.is_even a=$z}}"
    target = create_kernel_prompt_template(template, allow_dangerously_set_content=True)
    result = await target.render(kernel, arguments)

    assert result == "The result is: 0 and even=False"


async def test_it_renders_code_error(kernel: Kernel):
    arguments = KernelArguments()

    @kernel_function(name="function")
    def my_function(arguments: KernelArguments) -> str:
        raise ValueError("Error")

    func = KernelFunction.from_method(my_function, "test")
    assert func is not None
    kernel.add_function("test", func)

    arguments["input"] = "INPUT-BAR"
    template = "foo-{{test.function}}-baz"
    target = create_kernel_prompt_template(template, allow_dangerously_set_content=True)
    with pytest.raises(TemplateRenderException):
        await target.render(kernel, arguments)


async def test_input_variable_default_used_when_argument_missing(kernel: Kernel):
    config = PromptTemplateConfig(
        name="test",
        description="test",
        template="Hello {{$name}}!",
        template_format="semantic-kernel",
        input_variables=[InputVariable(name="name", description="who", default="STRANGER")],
    )
    template = KernelPromptTemplate(prompt_template_config=config)
    rendered = await template.render(kernel)
    assert rendered == "Hello STRANGER!"


async def test_input_variable_default_does_not_override_argument(kernel: Kernel):
    config = PromptTemplateConfig(
        name="test",
        description="test",
        template="Hello {{$name}}!",
        template_format="semantic-kernel",
        input_variables=[InputVariable(name="name", description="who", default="STRANGER")],
    )
    template = KernelPromptTemplate(prompt_template_config=config)
    rendered = await template.render(kernel, KernelArguments(name="World"))
    assert rendered == "Hello World!"


async def test_input_variable_default_follows_exact_name_lookup(kernel: Kernel):
    # VarBlock.render looks a variable up by its exact key, so a differently cased
    # argument does not count as supplying it and the default still applies.
    config = PromptTemplateConfig(
        name="test",
        description="test",
        template="Hello {{$name}}!",
        template_format="semantic-kernel",
        input_variables=[InputVariable(name="name", description="who", default="STRANGER")],
    )
    template = KernelPromptTemplate(prompt_template_config=config)
    rendered = await template.render(kernel, KernelArguments(NAME="Ada"))
    assert rendered == "Hello STRANGER!"


async def test_input_variable_defaults_do_not_leak_into_reused_arguments(kernel: Kernel):
    def template_with_default(default: str) -> KernelPromptTemplate:
        config = PromptTemplateConfig(
            name="test",
            description="test",
            template="Hello {{$name}}!",
            template_format="semantic-kernel",
            input_variables=[InputVariable(name="name", description="who", default=default)],
        )
        return KernelPromptTemplate(prompt_template_config=config)

    arguments = KernelArguments()
    assert await template_with_default("STRANGER").render(kernel, arguments) == "Hello STRANGER!"
    assert await template_with_default("FRIEND").render(kernel, arguments) == "Hello FRIEND!"
    assert "name" not in arguments


async def test_input_variable_default_applies_to_a_variable_named_settings(kernel: Kernel):
    # "settings" is also the name of the first KernelArguments parameter, so the merged
    # copy has to be filled through item assignment, not through keyword arguments.
    seen_settings: list[dict | None] = []

    @kernel_function(name="function")
    def my_function(arguments: KernelArguments) -> str:
        seen_settings.append(arguments.execution_settings)
        return "ok"

    func = KernelFunction.from_method(my_function, "test")
    assert func is not None
    kernel.add_function("test", func)
    config = PromptTemplateConfig(
        name="test",
        description="test",
        template="{{$settings}} {{test.function}}",
        template_format="semantic-kernel",
        input_variables=[InputVariable(name="settings", description="greeting", default="fallback")],
    )
    template = KernelPromptTemplate(prompt_template_config=config)
    settings = PromptExecutionSettings(service_id="svc")
    arguments = KernelArguments(settings=settings)

    assert await template.render(kernel, arguments) == "fallback ok"
    assert seen_settings == [{"svc": settings}]
    assert "settings" not in arguments


async def test_input_variable_default_keeps_the_supplied_arguments(kernel: Kernel):
    # Only the missing variable comes from its default; everything the caller did supply
    # still renders, including a value stored under the "settings" key.
    config = PromptTemplateConfig(
        name="test",
        description="test",
        template="Hello {{$settings}} and {{$name}}!",
        template_format="semantic-kernel",
        input_variables=[InputVariable(name="name", description="who", default="STRANGER")],
    )
    template = KernelPromptTemplate(prompt_template_config=config)
    arguments = KernelArguments()
    arguments["settings"] = "custom"

    assert await template.render(kernel, arguments) == "Hello custom and STRANGER!"
    assert "name" not in arguments
