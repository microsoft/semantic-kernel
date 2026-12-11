# Copyright (c) Microsoft. All rights reserved.

from semantic_kernel.connectors.ai.anthropic.services.utils import kernel_function_metadata_to_function_call_format
from semantic_kernel.functions.kernel_function_metadata import KernelFunctionMetadata
from semantic_kernel.functions.kernel_parameter_metadata import KernelParameterMetadata
from semantic_kernel.kernel_pydantic import KernelBaseModel


class TreeNode(KernelBaseModel):
    value: int
    children: list["TreeNode"]


def test_function_call_format_skips_params_excluded_from_function_choices() -> None:
    metadata = KernelFunctionMetadata(
        name="lookup",
        description="Look up a user",
        is_prompt=False,
        parameters=[
            KernelParameterMetadata(
                name="query", description="What to look up", schema_data={"type": "string"}, is_required=True
            ),
            KernelParameterMetadata(
                name="token",
                description="Internal",
                schema_data={"type": "string"},
                is_required=True,
                include_in_function_choices=False,
            ),
        ],
    )

    result = kernel_function_metadata_to_function_call_format(metadata)

    assert list(result["input_schema"]["properties"]) == ["query"]
    assert result["input_schema"]["required"] == ["query"]


def test_function_call_format_hoists_defs_for_self_referential_model() -> None:
    """A self-referential parameter's $defs must be hoisted to the input_schema root,
    or its $ref dangles: it resolves from the input_schema root, where no $defs exists.
    """
    metadata = KernelFunctionMetadata(
        name="save",
        description="Save a tree",
        is_prompt=False,
        parameters=[
            KernelParameterMetadata(name="tree", description="The tree", type_object=TreeNode, is_required=True),
        ],
    )

    result = kernel_function_metadata_to_function_call_format(metadata)
    input_schema = result["input_schema"]

    assert "TreeNode" in input_schema["$defs"]
    assert "$defs" not in input_schema["properties"]["tree"]
    assert input_schema["properties"]["tree"] == {"$ref": "#/$defs/TreeNode"}
