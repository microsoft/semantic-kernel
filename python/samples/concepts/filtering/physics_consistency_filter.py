# Copyright (c) Microsoft. All rights reserved.

"""Deterministic physics-consistency validation filter (auto function invocation).

This sample shows how to use an auto function invocation filter as a deterministic
validation gate on function arguments. Before a function runs, numeric arguments
are checked against basic physical consistency constraints (speed of light ceiling,
absolute temperature floor, probability range, non-negative energy). Each invocation
gets one of three outcomes, in the spirit of safety instrumentation:

- PASS   : constraints hold -> invocation proceeds unchanged
- DEGRADE: a marginal anomaly is detected -> invocation proceeds, anomaly recorded
          in the result metadata
- VETO   : a fatal violation -> the function is NOT invoked; a synthetic function
          result explains the refusal, and the auto-invocation sequence terminates

The rules are plain Python and fully deterministic: no model call, no network,
no extra dependencies. They are meant as a starting point for enterprise filters
that must reject physically impossible tool calls (for example, an agent writing
a travel plan that assigns a spacecraft a faster-than-light cruise speed) before
they reach the plugin.

To run: set OPENAI_API_KEY, then `python physics_consistency_filter.py`.
"""

import asyncio
import logging
import math

from semantic_kernel import Kernel
from semantic_kernel.connectors.ai import FunctionChoiceBehavior
from semantic_kernel.connectors.ai.open_ai import OpenAIChatCompletion, OpenAIChatPromptExecutionSettings
from semantic_kernel.contents import ChatHistory
from semantic_kernel.functions import FunctionResult, KernelArguments, kernel_function
from semantic_kernel.filters import AutoFunctionInvocationContext, FilterTypes
from semantic_kernel.prompt_template import PromptTemplateConfig

logging.basicConfig(level=logging.INFO)

# --- Deterministic physics rules -------------------------------------------------
# Each rule: (name, keyword matched against the argument name, check, severity).
# "fatal" violations are physically impossible values -> VETO.
# "marginal" anomalies are unusual-but-possible values -> DEGRADE.
LIGHT_SPEED_MS = 299_792_458.0

PHYSICS_RULES: list[tuple[str, str, object, str]] = [
    # (rule name, substring of argument name, callable(value) -> bool passes, severity)
    ("speed-of-light-ceiling", "velocity", lambda v: abs(float(v)) <= LIGHT_SPEED_MS, "fatal"),
    ("speed-of-light-ceiling", "speed", lambda v: abs(float(v)) <= LIGHT_SPEED_MS, "fatal"),
    ("absolute-temperature-floor", "temperature_kelvin", lambda v: float(v) > 0.0, "fatal"),
    ("probability-range", "probability", lambda v: 0.0 <= float(v) <= 1.0, "fatal"),
    ("non-negative-energy", "energy", lambda v: float(v) >= 0.0, "fatal"),
    ("cryo-engineering-margin", "temperature_kelvin", lambda v: float(v) >= 1e-9, "marginal"),
]


def _coerce_number(value) -> float | None:
    """Normalize a value to a float if it is numeric (or a numeric string); None otherwise."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value)
        except ValueError:
            return None
    return None


def _evaluate_arguments(arguments: dict) -> tuple[list[str], list[str]]:
    """Return (fatal_violations, marginal_anomalies) for the given arguments."""
    fatal, marginal = [], []
    for arg_name, value in arguments.items():
        num = _coerce_number(value)
        if num is None:
            continue  # non-numeric values are left to the function's own validation
        matched_rules = [r for r in PHYSICS_RULES if r[1] in arg_name.lower()]
        if not matched_rules:
            continue
        if not math.isfinite(num):
            # Non-finite values (inf/nan) are never physically meaningful.
            fatal.append(f"non-finite-value: {arg_name}={value}")
            continue
        for rule_name, keyword, check, severity in matched_rules:
            if not check(num):
                (fatal if severity == "fatal" else marginal).append(f"{rule_name}: {arg_name}={value}")
    return fatal, marginal


# --- Demo plugin ----------------------------------------------------------------
class SpacecraftPlugin:
    """Demo plugin whose functions take physical quantities."""

    @kernel_function(description="Set the cruise velocity of a spacecraft, in m/s")
    def set_velocity(self, velocity: float) -> str:
        return f"Cruise velocity set to {velocity:.1f} m/s"

    @kernel_function(description="Set the cryostat temperature, in kelvin")
    def set_temperature(self, temperature_kelvin: float) -> str:
        return f"Cryostat temperature set to {temperature_kelvin:.3e} K"

    @kernel_function(description="Set the mission probability of success, between 0 and 1")
    def set_success_probability(self, probability: float) -> str:
        return f"Mission success probability set to {probability:.3f}"


kernel = Kernel()
kernel.add_service(OpenAIChatCompletion(service_id="chat"))
kernel.add_plugin(SpacecraftPlugin(), plugin_name="spacecraft")

chat_function = kernel.add_function(
    prompt_template_config=PromptTemplateConfig(
        template="{{$chat_history}}{{$user_input}}", allow_dangerously_set_content=True
    ),
    plugin_name="ChatBot",
    function_name="Chat",
)

execution_settings = OpenAIChatPromptExecutionSettings(
    service_id="chat",
    max_tokens=1000,
    function_choice_behavior=FunctionChoiceBehavior.Auto(filters={"included_plugins": ["spacecraft"]}),
)


@kernel.filter(FilterTypes.AUTO_FUNCTION_INVOCATION)
async def physics_consistency_filter(context: AutoFunctionInvocationContext, next):
    """Deterministic physics-consistency gate on auto-invoked functions.

    PASS -> call next(context) unchanged.
    DEGRADE -> call next(context), then attach anomalies to the result metadata.
    VETO -> skip next(), synthesize a refusal result, and terminate the sequence.
    """
    fatal, marginal = _evaluate_arguments(dict(context.arguments))
    print(f"\n[physics filter] function={context.function.plugin_name}-{context.function.name}")
    print(f"[physics filter] fatal={fatal} marginal={marginal}")

    if fatal:
        # VETO: physically impossible argument -> do not invoke the function.
        result = context.function_result
        context.function_result = FunctionResult(
            function=result.function,
            value=(
                "REJECTED by physics-consistency filter: "
                + "; ".join(fatal)
                + ". The requested value is physically impossible."
            ),
            metadata={"physics_check": "VETO", "violations": fatal},
        )
        context.terminate = True
        return

    await next(context)

    if marginal and context.function_result is not None:
        # DEGRADE: let it run, but keep the anomaly auditable on the result.
        context.function_result.metadata["physics_check"] = "DEGRADE"
        context.function_result.metadata["physics_anomalies"] = marginal
        print(f"[physics filter] DEGRADE recorded: {marginal}")
    elif not marginal:
        print("[physics filter] PASS")


async def main() -> None:
    history = ChatHistory()
    history.add_system_message(
        "You configure a spacecraft. Call the spacecraft functions with the exact numbers the user asks for."
    )
    arguments = KernelArguments(settings=execution_settings)

    prompts = [
        "Set the cruise velocity to 5e9 m/s and the success probability to 0.9.",  # VETO (FTL speed)
        "Set the cryostat temperature to 2.7 kelvin and the success probability to 0.85.",  # PASS
    ]
    for user_input in prompts:
        print(f"\nUser:> {user_input}")
        history.add_user_message(user_input)
        arguments["chat_history"] = history
        arguments["user_input"] = user_input
        result = await kernel.invoke(chat_function, arguments=arguments)
        response_msg = result.value[0] if result.value else None
        text = str(response_msg) if response_msg is not None else ""
        if not text.strip() and response_msg is not None:
            # VETO path: the reply carries the refusal as FunctionResultContent items,
            # which str() does not render - collect the tool results explicitly.
            parts = []
            for item in response_msg.items:
                fr = getattr(item, "result", None)
                if fr is not None:
                    parts.append(str(getattr(fr, "content", None) or fr))
            text = "\n".join(parts)
        print(f"Mosscap:> {text}")
        history.add_assistant_message(response_msg)


if __name__ == "__main__":
    asyncio.run(main())
