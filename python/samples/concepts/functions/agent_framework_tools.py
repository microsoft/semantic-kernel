# Copyright (c) Microsoft. All rights reserved.

import asyncio

from agent_framework import Agent
from agent_framework.openai import OpenAIChatClient

from semantic_kernel import Kernel
from semantic_kernel.connectors.ai.open_ai import OpenAIChatCompletion, OpenAIChatPromptExecutionSettings
from semantic_kernel.core_plugins import TimePlugin
from semantic_kernel.functions import KernelFunctionFromPrompt
from semantic_kernel.prompt_template import KernelPromptTemplate, PromptTemplateConfig

"""
This example demonstrates how to create an agent framework tool from a kernel function
that uses a prompt template with plugin functions. The tool is then used by an Agent
Framework Agent to answer a question about the current time and date.


This sample requires manually installing the `agent-framework-openai` package.

```bash
pip install agent-framework-openai
```
or with uv:
```bash
uv pip install agent-framework-openai
```
"""


async def main():
    kernel = Kernel()

    service_id = "template_language"
    kernel.add_service(
        OpenAIChatCompletion(service_id=service_id),
    )

    kernel.add_plugin(TimePlugin(), "time")

    function_definition = """
    Today is: {{time.date}}
    Current time is: {{time.time}}

    Answer to the following questions using JSON syntax, including the data used.
    Is it morning, afternoon, evening, or night (morning/afternoon/evening/night)?
    Is it weekend time (weekend/not weekend)?
    """

    print("--- Rendered Prompt ---")
    prompt_template_config = PromptTemplateConfig(template=function_definition)
    prompt_template = KernelPromptTemplate(prompt_template_config=prompt_template_config)
    rendered_prompt = await prompt_template.render(kernel, arguments=None)
    print(rendered_prompt)

    function = KernelFunctionFromPrompt(
        description="Determine the kind of day based on the current time and date.",
        plugin_name="TimePlugin",
        # Current reasoning models reject max_tokens; max_completion_tokens also budgets the reasoning tokens.
        prompt_execution_settings=OpenAIChatPromptExecutionSettings(service_id=service_id, max_completion_tokens=2000),
        function_name="kind_of_day",
        prompt_template=prompt_template,
    ).as_agent_framework_tool(kernel=kernel)

    print("--- Prompt Function Result ---")
    agent = Agent(
        client=OpenAIChatClient(model="gpt-5.6-luna"),
        tools=function,
    )
    response = await agent.run("What kind of day is it?")
    print(response.text)


if __name__ == "__main__":
    asyncio.run(main())
