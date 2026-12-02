# Copyright (c) Microsoft. All rights reserved.

import ast
import json
import sys
from enum import Enum
from typing import Annotated, Any, ClassVar, ForwardRef, Literal, Optional, Union, get_args
from unittest.mock import Mock

import pytest
from pydantic import Field

from semantic_kernel.connectors.utils.structured_output_schema import generate_structured_output_response_format_schema
from semantic_kernel.kernel_pydantic import KernelBaseModel
from semantic_kernel.schema.kernel_json_schema_builder import KernelJsonSchemaBuilder


class ExampleModel(KernelBaseModel):
    name: str
    age: int


class AnotherModel:
    title: str
    score: float


class MockClass:
    name: str = None
    age: int = None


class ModelWithOptionalAttributes:
    name: str | None = None


class ModelWithUnionPrimitives:
    item: int | str


class EnumTest(Enum):
    OPTION_A = "OptionA"
    OPTION_B = "OptionB"
    OPTION_C = "OptionC"


class MockModel:
    __annotations__ = {
        "id": int,
        "name": str,
        "is_active": bool,
        "scores": list[int],
        "metadata": dict[str, Any],
        "tags": set[str],
        "coordinates": tuple[int, int],
        "status": Union[int, str],
        "optional_field": Optional[str],
    }
    model_fields = {
        "id": Mock(description="The ID of the model"),
        "name": Mock(description="The name of the model"),
        "is_active": Mock(description="Whether the model is active"),
        "tags": Mock(description="Tags associated with the model"),
        "status": Mock(description="The status of the model, either as an integer or a string"),
        "scores": Mock(description="The scores associated with the model"),
        "optional_field": Mock(description="An optional field that can be null"),
        "metadata": Mock(description="The optional metadata description"),
        "coordinates": Mock(description="The coordinates of the model"),
    }


class PydanticStep(KernelBaseModel):
    explanation: str
    output: str


class PydanticReasoning(KernelBaseModel):
    steps: list[PydanticStep]
    final_answer: str


class PydanticModelWithConstrainedField(KernelBaseModel):
    top_p: float = Field(default=0.9, ge=0.0, le=1.0, description="nucleus sampling")


class PydanticModelWithAnnotatedDescription(KernelBaseModel):
    name: Annotated[str, "display name"]


class NonPydanticStep:
    explanation: str
    output: str


class NonPydanticReasoning:
    steps: list[NonPydanticStep]
    final_answer: str


def test_build_with_kernel_base_model():
    expected_schema = {
        "type": "object",
        "properties": {"name": {"type": "string"}, "age": {"type": "integer"}},
        "required": ["name", "age"],
    }
    result = KernelJsonSchemaBuilder.build(ExampleModel)
    assert result == expected_schema


def test_build_with_model_with_optional_attributes():
    expected_schema = {
        "type": "object",
        "properties": {"name": {"type": ["string", "null"]}},
    }
    result = KernelJsonSchemaBuilder.build(ModelWithOptionalAttributes)
    assert result == expected_schema


def test_build_with_model_with_union_attributes():
    expected_schema = {
        "type": "object",
        "properties": {"item": {"anyOf": [{"type": "integer"}, {"type": "string"}]}},
        "required": ["item"],
    }
    result = KernelJsonSchemaBuilder.build(ModelWithUnionPrimitives)
    assert result == expected_schema


def test_build_with_model_with_annotations():
    expected_schema = {
        "type": "object",
        "properties": {"title": {"type": "string"}, "score": {"type": "number"}},
        "required": ["title", "score"],
    }
    result = KernelJsonSchemaBuilder.build(AnotherModel)
    assert result == expected_schema


def test_build_with_primitive_type():
    expected_schema = {"type": "string"}
    result = KernelJsonSchemaBuilder.build(str)
    assert result == expected_schema
    result = KernelJsonSchemaBuilder.build("str")
    assert result == expected_schema

    expected_schema = {"type": "integer"}
    result = KernelJsonSchemaBuilder.build(int)
    assert result == expected_schema
    result = KernelJsonSchemaBuilder.build("int")
    assert result == expected_schema


def test_build_with_primitive_type_and_description():
    expected_schema = {"type": "string", "description": "A simple string"}
    result = KernelJsonSchemaBuilder.build(str, description="A simple string")
    assert result == expected_schema


def test_build_model_schema():
    expected_schema = {
        "type": "object",
        "properties": {"name": {"type": "string"}, "age": {"type": "integer"}},
        "required": ["name", "age"],
        "description": "A model",
    }
    result = KernelJsonSchemaBuilder.build_model_schema(ExampleModel, description="A model")
    assert result == expected_schema


def test_build_model_schema_uses_pydantic_description_with_constraints():
    schema = KernelJsonSchemaBuilder.build_model_schema(PydanticModelWithConstrainedField)

    assert schema["properties"]["top_p"] == {"type": "number", "description": "nucleus sampling"}
    json.dumps(schema)


def test_build_model_schema_uses_annotated_metadata_description():
    schema = KernelJsonSchemaBuilder.build_model_schema(PydanticModelWithAnnotatedDescription)

    assert schema["properties"]["name"] == {"type": "string", "description": "display name"}
    json.dumps(schema)


def test_build_from_type_name():
    expected_schema = {"type": "string", "description": "A simple string"}
    result = KernelJsonSchemaBuilder.build_from_type_name("str", description="A simple string")
    assert result == expected_schema


def test_build_from_type_name_with_union():
    expected_schema = {
        "anyOf": [
            {"type": "string", "description": "The value"},
            {"type": "integer", "description": "The value"},
        ]
    }
    result = KernelJsonSchemaBuilder.build_from_type_name("str, int", description="The value")
    assert result == expected_schema


def test_get_json_schema():
    expected_schema = {"type": "string"}
    result = KernelJsonSchemaBuilder.get_json_schema(str)
    assert result == expected_schema

    expected_schema = {"type": "integer"}
    result = KernelJsonSchemaBuilder.get_json_schema(int)
    assert result == expected_schema


def test_build_list():
    schema = KernelJsonSchemaBuilder.build(list[str])
    assert schema == {"type": "array", "items": {"type": "string"}}


def test_build_list_complex_type():
    schema = KernelJsonSchemaBuilder.build(list[MockClass])
    assert schema == {
        "type": "array",
        "items": {
            "type": "object",
            "properties": {"name": {"type": "string"}, "age": {"type": "integer"}},
            "required": ["name", "age"],
        },
    }


def test_build_dict():
    schema = KernelJsonSchemaBuilder.build(dict[str, int])
    assert schema == {"type": "object", "additionalProperties": {"type": "integer"}}


def test_build_set():
    schema = KernelJsonSchemaBuilder.build(set[int])
    assert schema == {"type": "array", "items": {"type": "integer"}}


def test_build_tuple():
    schema = KernelJsonSchemaBuilder.build(tuple[int, str])
    assert schema == {
        "type": "array",
        "items": [{"type": "integer"}, {"type": "string"}],
    }


def test_build_variadic_tuple():
    schema = KernelJsonSchemaBuilder.build(tuple[int, ...], "ids")
    assert schema == {"type": "array", "items": {"type": "integer"}, "description": "ids"}


def test_build_optional_variadic_tuple():
    schema = KernelJsonSchemaBuilder.build(Optional[tuple[str, ...]])
    assert schema == {"type": ["array", "null"], "items": {"type": "string"}}


def test_build_union():
    schema = KernelJsonSchemaBuilder.build(Union[int, str])
    assert schema == {"anyOf": [{"type": "integer"}, {"type": "string"}]}


def test_build_optional():
    schema = KernelJsonSchemaBuilder.build(Optional[int])
    assert schema == {"type": ["integer", "null"]}


def test_get_json_schema_none_type():
    # NoneType maps to the JSON Schema "null" type, not "object".
    assert KernelJsonSchemaBuilder.get_json_schema(type(None)) == {"type": "null"}


def test_build_none_type():
    assert KernelJsonSchemaBuilder.build(type(None)) == {"type": "null"}


def test_build_union_with_none():
    # A union of more than two members that includes None must represent the
    # None member as {"type": "null"}, not {"type": "object"}.
    schema = KernelJsonSchemaBuilder.build(Union[int, str, None])
    assert schema == {"anyOf": [{"type": "integer"}, {"type": "string"}, {"type": "null"}]}


def test_build_from_type_name_none():
    assert KernelJsonSchemaBuilder.build_from_type_name("None") == {"type": "null"}
    assert KernelJsonSchemaBuilder.build_from_type_name("NoneType") == {"type": "null"}


def test_build_model_schema_for_many_types():
    schema = KernelJsonSchemaBuilder.build(MockModel)
    expected = """
{
    "type": "object",
    "properties":
    {
        "id":
        {
            "type": "integer",
            "description": "The ID of the model"
        },
        "name":
        {
            "type": "string",
            "description": "The name of the model"
        },
        "is_active":
        {
            "type": "boolean",
            "description": "Whether the model is active"
        },
        "scores":
        {
            "type": "array",
            "items":
            {
                "type": "integer"
            },
            "description": "The scores associated with the model"
        },
        "metadata":
        {
            "type": "object",
            "additionalProperties":
            {
                "type": "object",
                "properties":
                {}
            },
            "description": "The optional metadata description"
        },
        "tags":
        {
            "type": "array",
            "items":
            {
                "type": "string"
            },
            "description": "Tags associated with the model"
        },
        "coordinates":
        {
            "type": "array",
            "items":
            [
                {
                    "type": "integer"
                },
                {
                    "type": "integer"
                }
            ],
            "description": "The coordinates of the model"
        },
        "status":
        {
            "anyOf":
            [
                {
                    "type": "integer",
                    "description": "The status of the model, either as an integer or a string"
                },
                {
                    "type": "string",
                    "description": "The status of the model, either as an integer or a string"
                }
            ]
        },
        "optional_field": {
            "description": "An optional field that can be null",
            "type": ["string", "null"]
        }
    },
    "required":
    [
        "id",
        "name",
        "is_active",
        "scores",
        "metadata",
        "tags",
        "coordinates",
        "status"
    ]
}
"""
    expected_schema = json.loads(expected)
    assert schema == expected_schema


@pytest.mark.parametrize(
    "type_name, expected",
    [
        ("int", {"type": "integer"}),
        ("str", {"type": "string"}),
        ("bool", {"type": "boolean"}),
        ("float", {"type": "number"}),
        ("list", {"type": "array"}),
        ("dict", {"type": "object"}),
        ("object", {"type": "object"}),
        ("array", {"type": "array"}),
    ],
)
def test_build_from_many_type_names(type_name, expected):
    assert KernelJsonSchemaBuilder.build_from_type_name(type_name) == expected


@pytest.mark.parametrize(
    "type_obj, expected",
    [
        (int, {"type": "integer"}),
        (str, {"type": "string"}),
        (bool, {"type": "boolean"}),
        (float, {"type": "number"}),
    ],
)
def test_get_json_schema_multiple(type_obj, expected):
    assert KernelJsonSchemaBuilder.get_json_schema(type_obj) == expected


class Items(KernelBaseModel):
    title: Annotated[str, "Description of the item"]
    resource: Annotated[int, "Number of turns required for the item"]


def test_build_complex_type_list():
    schema = KernelJsonSchemaBuilder.build(list[Items])
    assert schema is not None


def test_enum_schema():
    schema = KernelJsonSchemaBuilder.build(EnumTest, "Test Enum Description")
    expected_schema = {
        "type": "string",
        "enum": ["OptionA", "OptionB", "OptionC"],
        "description": "Test Enum Description",
    }
    assert schema == expected_schema


def test_enum_schema_without_description():
    schema = KernelJsonSchemaBuilder.build(EnumTest)
    expected_schema = {"type": "string", "enum": ["OptionA", "OptionB", "OptionC"]}
    assert schema == expected_schema


def test_handle_complex_type():
    schema = KernelJsonSchemaBuilder.handle_complex_type(str, "Description")
    expected_schema = {"type": "string", "description": "Description"}
    assert schema == expected_schema


def test_build_schema_with_pydantic_structured_output():
    schema = KernelJsonSchemaBuilder.build(parameter_type=PydanticReasoning, structured_output=True)
    structured_output_schema = generate_structured_output_response_format_schema(name="Reasoning", schema=schema)

    expected_schema = {
        "type": "json_schema",
        "json_schema": {
            "name": "Reasoning",
            "schema": {
                "type": "object",
                "properties": {
                    "steps": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {"explanation": {"type": "string"}, "output": {"type": "string"}},
                            "required": ["explanation", "output"],
                            "additionalProperties": False,
                        },
                    },
                    "final_answer": {"type": "string"},
                },
                "required": ["steps", "final_answer"],
                "additionalProperties": False,
            },
            "strict": True,
        },
    }

    assert structured_output_schema == expected_schema


def test_build_schema_with_nonpydantic_structured_output():
    schema = KernelJsonSchemaBuilder.build(parameter_type=NonPydanticReasoning, structured_output=True)
    structured_output_schema = generate_structured_output_response_format_schema(
        name="NonPydanticReasoning", schema=schema
    )

    expected_schema = {
        "type": "json_schema",
        "json_schema": {
            "name": "NonPydanticReasoning",
            "schema": {
                "type": "object",
                "properties": {
                    "steps": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {"explanation": {"type": "string"}, "output": {"type": "string"}},
                            "required": ["explanation", "output"],
                            "additionalProperties": False,
                        },
                    },
                    "final_answer": {"type": "string"},
                },
                "required": ["steps", "final_answer"],
                "additionalProperties": False,
            },
            "strict": True,
        },
    }

    assert structured_output_schema == expected_schema


class ModelWithClassVar(KernelBaseModel):
    marker: ClassVar[str] = "constant"
    value: int


class ModelWithBareClassVar(KernelBaseModel):
    marker: ClassVar = 0
    value: str


class ModelInheritingClassVar(ModelWithClassVar):
    extra: float


class PlainClassWithClassVar:
    marker: ClassVar[dict] = {}
    name: str


class ModelWithClassVarAndOptional(KernelBaseModel):
    counter: ClassVar[int] = 5
    keep: str
    drop: str | None = None


def test_build_model_schema_excludes_class_var():
    schema = KernelJsonSchemaBuilder.build(ModelWithClassVar)

    assert schema == {"type": "object", "properties": {"value": {"type": "integer"}}, "required": ["value"]}


def test_build_model_schema_excludes_bare_class_var():
    schema = KernelJsonSchemaBuilder.build(ModelWithBareClassVar)

    assert schema == {"type": "object", "properties": {"value": {"type": "string"}}, "required": ["value"]}


def test_build_model_schema_excludes_inherited_class_var():
    schema = KernelJsonSchemaBuilder.build(ModelInheritingClassVar)

    assert schema == {
        "type": "object",
        "properties": {"value": {"type": "integer"}, "extra": {"type": "number"}},
        "required": ["value", "extra"],
    }


def test_build_model_schema_excludes_class_var_on_plain_class():
    schema = KernelJsonSchemaBuilder.build(PlainClassWithClassVar)

    assert schema == {"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]}


def test_build_model_schema_class_var_with_optional_fields():
    schema = KernelJsonSchemaBuilder.build(ModelWithClassVarAndOptional)

    assert schema == {
        "type": "object",
        "properties": {"keep": {"type": "string"}, "drop": {"type": ["string", "null"]}},
        "required": ["keep"],
    }


def test_build_model_schema_class_var_structured_output():
    schema = KernelJsonSchemaBuilder.build(ModelWithClassVar, structured_output=True)

    assert schema == {
        "type": "object",
        "properties": {"value": {"type": "integer"}},
        "required": ["value"],
        "additionalProperties": False,
    }


def test_build_model_schema_class_var_with_description():
    schema = KernelJsonSchemaBuilder.build(ModelWithClassVar, description="A payload")

    assert schema == {
        "type": "object",
        "properties": {"value": {"type": "integer"}},
        "required": ["value"],
        "description": "A payload",
    }


def test_build_model_schema_class_var_via_instance():
    instance = ModelWithClassVar(value=1)

    schema = KernelJsonSchemaBuilder.build(instance)

    assert schema == {"type": "object", "properties": {"value": {"type": "integer"}}, "required": ["value"]}


@pytest.mark.parametrize(
    "instance",
    [
        ModelWithClassVar(value=1),
        ModelInheritingClassVar(value=1, extra=2.0),
        ModelWithClassVarAndOptional(keep="value"),
    ],
)
@pytest.mark.parametrize("structured_output", [False, True])
def test_build_model_schema_instance_matches_class(instance, structured_output):
    expected = KernelJsonSchemaBuilder.build(type(instance), structured_output=structured_output)
    assert KernelJsonSchemaBuilder.build(instance, structured_output=structured_output) == expected


def test_build_model_schema_allows_serialized_payload():
    schema = KernelJsonSchemaBuilder.build(ModelWithClassVar)

    serialized = ModelWithClassVar(value=1).model_dump()
    for field in schema.get("required", []):
        assert field in serialized


class LiteralModel(KernelBaseModel):
    level: Literal["low", "high"]
    maybe: Literal["a", "b"] | None = None


@pytest.mark.parametrize(
    ("literal_type", "expected"),
    [
        (Literal["fast", "slow"], {"type": "string", "enum": ["fast", "slow"]}),
        (Literal[1, 2], {"type": "integer", "enum": [1, 2]}),
        (Literal[True], {"type": "boolean", "enum": [True]}),
        (Literal["a", 1], {"type": ["integer", "string"], "enum": ["a", 1]}),
        (Optional[Literal["fast", "slow"]], {"type": ["string", "null"], "enum": ["fast", "slow", None]}),  # noqa: UP045
        (Literal["fast", "slow"] | None, {"type": ["string", "null"], "enum": ["fast", "slow", None]}),
        (Optional[Literal["a", None]], {"type": ["string", "null"], "enum": ["a", None]}),  # noqa: UP045
        (list[Literal["a", "b"]], {"type": "array", "items": {"type": "string", "enum": ["a", "b"]}}),
    ],
)
def test_build_literal(literal_type, expected):
    assert KernelJsonSchemaBuilder.build(literal_type) == expected


def test_build_literal_with_description():
    schema = KernelJsonSchemaBuilder.build(Literal["fast", "slow"], "speed mode")
    assert schema == {"type": "string", "enum": ["fast", "slow"], "description": "speed mode"}


def test_build_literal_enum_member():
    schema = KernelJsonSchemaBuilder.build(Literal[EnumTest.OPTION_A])
    assert schema == {"type": "string", "enum": ["OptionA"]}


def test_build_model_with_literal_fields():
    schema = KernelJsonSchemaBuilder.build(LiteralModel)
    assert schema == {
        "type": "object",
        "properties": {
            "level": {"type": "string", "enum": ["low", "high"]},
            "maybe": {"type": ["string", "null"], "enum": ["a", "b", None]},
        },
        "required": ["level"],
    }


# Up to 3.10, get_type_hints leaves a string nested in list[...] as written, so the builder is what resolves it.
# From 3.11 on, get_type_hints evaluates that string itself, and the builder only ever sees the result.
skip_if_get_type_hints_evaluates_nested_strings = pytest.mark.skipif(
    sys.version_info >= (3, 11),
    reason="From 3.11 on, get_type_hints evaluates strings nested in list[...] itself, before the builder runs.",
)


class InnerForward(KernelBaseModel):
    value: int
    label: str


class HolderForwardList(KernelBaseModel):
    items: list["InnerForward"] = []


class HolderDirectList(KernelBaseModel):
    items: list[InnerForward] = []


class HolderForwardDict(KernelBaseModel):
    mapping: dict[str, "InnerForward"] = {}


class HolderForwardOptional(KernelBaseModel):
    maybe: Optional["InnerForward"] = None


def test_build_list_with_string_forward_reference_matches_direct_reference():
    """`list["Inner"]` and `list[Inner]` must produce the same schema."""
    forward = KernelJsonSchemaBuilder.build(HolderForwardList)
    direct = KernelJsonSchemaBuilder.build(HolderDirectList)

    assert forward == direct
    assert forward["properties"]["items"]["items"]["properties"] == {
        "value": {"type": "integer"},
        "label": {"type": "string"},
    }


def test_build_dict_with_string_forward_reference():
    schema = KernelJsonSchemaBuilder.build(HolderForwardDict)

    assert schema["properties"]["mapping"]["additionalProperties"]["properties"] == {
        "value": {"type": "integer"},
        "label": {"type": "string"},
    }


def test_build_optional_with_string_forward_reference_still_works():
    """`Optional["Inner"]` already resolved via `get_type_hints`; make sure it still does."""
    schema = KernelJsonSchemaBuilder.build(HolderForwardOptional)

    assert schema["properties"]["maybe"]["properties"] == {
        "value": {"type": "integer"},
        "label": {"type": "string"},
    }


@skip_if_get_type_hints_evaluates_nested_strings
def test_unresolvable_forward_reference_falls_back_instead_of_raising():
    """An annotation naming something that doesn't exist must not break schema building."""

    class HolderUnknown(KernelBaseModel):
        items: list["DoesNotExistAnywhere"] = []  # noqa: F821

    schema = KernelJsonSchemaBuilder.build(HolderUnknown)

    assert schema["properties"]["items"]["type"] == "array"
    assert schema["properties"]["items"]["items"] == {"type": "object"}


def test_non_type_expression_forward_reference_is_not_evaluated():
    """A nested string that isn't a type expression must not be evaluated.

    `list["Inner"]` stores the string verbatim, so whatever it contains reaches the resolver.
    Only the grammar of a type expression is evaluated; a call is left alone and the annotation
    comes back unchanged for the existing fallback to handle.
    """
    executed = []

    def _canary():
        executed.append(True)
        return int

    annotation = list["_canary()"]  # noqa: F821
    resolved = KernelJsonSchemaBuilder._resolve_nested_forward_refs(annotation, {"_canary": _canary})

    assert executed == []
    assert resolved is annotation


def test_type_expression_forward_reference_is_still_resolved():
    """The guard must not block the case the resolver exists for."""
    annotation = list["InnerForward"]  # noqa: F821
    resolved = KernelJsonSchemaBuilder._resolve_nested_forward_refs(annotation, {"InnerForward": InnerForward})

    assert get_args(resolved) == (InnerForward,)


@pytest.mark.parametrize(
    ("reference", "is_type_expression"),
    [
        ("InnerForward", True),
        ("dict[str, InnerForward]", True),
        ("InnerForward | None", True),
        ("tuple[int, str]", True),
        ("__import__('os').getcwd()", False),
        ("_canary()", False),
        ("(lambda: 1)()", False),
        ("[x for x in ().__class__.__base__.__subclasses__()]", False),
    ],
)
def test_is_type_expression(reference: str, is_type_expression: bool):
    """The guard admits type expressions and rejects anything that can call out."""
    assert KernelJsonSchemaBuilder._is_type_expression(reference) is is_type_expression


@pytest.mark.parametrize(
    "reference",
    [
        "InnerForward",
        "dict[str, InnerForward]",
        "InnerForward | None",
        "tuple[int, str]",
        "Optional[InnerForward]",
        "Union[int, str, None]",
        "Annotated[int, 'meta']",
        "list[dict[str, 'InnerForward']]",
        "json.JSONDecoder",
    ],
)
def test_evaluate_type_expression_matches_eval(reference: str):
    """Every expression the guard admits evaluates to the same object `eval` would return."""
    assert KernelJsonSchemaBuilder._is_type_expression(reference)
    tree = ast.parse(reference, mode="eval")

    assert KernelJsonSchemaBuilder._evaluate_type_expression(tree, globals()) == eval(reference, globals(), {})


def test_unknown_name_in_forward_reference_is_left_unchanged():
    annotation = list["DoesNotExistAnywhere"]  # noqa: F821
    resolved = KernelJsonSchemaBuilder._resolve_nested_forward_refs(annotation, globals())

    assert resolved is annotation


def forward_reference_helper(count: int) -> str:
    return str(count)


FORWARD_REFERENCE_LIMITS = [1, 2, 3]
FORWARD_REFERENCE_ALIAS = "int"


class HolderModuleReference:
    items: list["json"]


class HolderFunctionReference:
    items: list["forward_reference_helper"]


class HolderListValueReference:
    items: list["FORWARD_REFERENCE_LIMITS"]


class HolderStrValueReference:
    items: list["FORWARD_REFERENCE_ALIAS"]


@pytest.mark.parametrize(
    "reference", ["json", "forward_reference_helper", "FORWARD_REFERENCE_LIMITS", "FORWARD_REFERENCE_ALIAS"]
)
@pytest.mark.parametrize("wrap", [str, ForwardRef], ids=["str", "ForwardRef"])
def test_forward_reference_to_non_type_global_is_left_unchanged(reference: str, wrap: Any):
    """A name that resolves to a module, a function or a plain value does not name a type.

    Substituting it would hand `build` a module (raises), a function (rendered as a model of its
    parameters), a list (raises as an unhashable mapping key) or a string (read as another type
    name). The annotation must come back unchanged so the existing fallback applies.
    """
    annotation = list[wrap(reference)]
    resolved = KernelJsonSchemaBuilder._resolve_nested_forward_refs(annotation, globals())

    assert resolved is annotation


@pytest.mark.parametrize(
    ("reference", "expected"),
    [
        ("InnerForward", InnerForward),
        ("dict[str, InnerForward]", dict[str, InnerForward]),
        ("Optional[InnerForward]", Optional[InnerForward]),
        ("InnerForward | None", InnerForward | None),
    ],
)
def test_forward_reference_to_type_or_typing_construct_is_resolved(reference: str, expected: Any):
    """Classes and typing constructs are what a forward reference names; those are still substituted."""
    resolved = KernelJsonSchemaBuilder._resolve_nested_forward_refs(list[reference], globals())

    assert get_args(resolved) == (expected,)


@pytest.mark.parametrize(
    ("annotation", "expected"),
    [
        (list[list["InnerForward"] | None], list[list[InnerForward] | None]),
        (list["InnerForward"] | None, list[InnerForward] | None),
        (dict[str, list["InnerForward"] | None], dict[str, list[InnerForward] | None]),
        (tuple["InnerForward", ...] | None, tuple[InnerForward, ...] | None),
        (Optional[list["InnerForward"]], Optional[list[InnerForward]]),
    ],
)
def test_forward_reference_inside_a_nullable_container_is_resolved(annotation: Any, expected: Any):
    """A PEP 604 union has no `copy_with`, so a nested `X | None` must be rebuilt rather than dropped."""
    resolved = KernelJsonSchemaBuilder._resolve_nested_forward_refs(annotation, globals())

    assert resolved == expected


def test_build_nested_nullable_container_with_string_forward_reference():
    class HolderNestedNullable(KernelBaseModel):
        rows: list[list["InnerForward"] | None] = []

    class HolderNestedNullableDirect(KernelBaseModel):
        rows: list[list[InnerForward] | None] = []

    schema = KernelJsonSchemaBuilder.build(HolderNestedNullable)

    assert schema == KernelJsonSchemaBuilder.build(HolderNestedNullableDirect)
    assert schema["properties"]["rows"]["items"]["items"]["properties"] == {
        "value": {"type": "integer"},
        "label": {"type": "string"},
    }


@skip_if_get_type_hints_evaluates_nested_strings
@pytest.mark.parametrize(
    "holder",
    [HolderModuleReference, HolderFunctionReference, HolderListValueReference, HolderStrValueReference],
)
def test_build_with_non_type_forward_reference_keeps_object_fallback(holder: type):
    schema = KernelJsonSchemaBuilder.build(holder)

    assert schema["properties"]["items"] == {"type": "array", "items": {"type": "object"}}
