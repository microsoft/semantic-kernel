# Copyright (c) Microsoft. All rights reserved.

import json
from enum import Enum
from typing import Annotated, Any, ClassVar, Literal, Optional, Union
from unittest.mock import Mock

import pytest
from jsonschema import Draft202012Validator
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from semantic_kernel.connectors.utils.structured_output_schema import generate_structured_output_response_format_schema
from semantic_kernel.functions.kernel_parameter_metadata import KernelParameterMetadata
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


class AliasedInput(BaseModel):
    code: int = Field(alias="wire_code", description="The code")


class SharedAliasedInput(BaseModel):
    first: int = Field(alias="wire_code")
    second: int = Field(alias="wire_code")


class AliasDisabledInput(BaseModel):
    model_config = ConfigDict(validate_by_alias=False, validate_by_name=True)
    code: int = Field(alias="wire_code", description="A code")


class ValidationAliasedInput(BaseModel):
    code: int = Field(alias="legacy_code", validation_alias="wire_code")


class SerializationAliasedInput(BaseModel):
    code: int = Field(serialization_alias="serialized_code")


class UnaliasedInput(BaseModel):
    code: int


class EmptyAliasedInput(BaseModel):
    code: int = Field(alias="")


class NestedAliasedInput(BaseModel):
    child: AliasedInput = Field(alias="wire_child")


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


@pytest.mark.parametrize("structured_output", [False, True])
@pytest.mark.parametrize("entry", ["build", "build_model_schema"])
def test_pydantic_alias_keys(structured_output, entry):
    schema = getattr(KernelJsonSchemaBuilder, entry)(AliasedInput, structured_output=structured_output)

    assert schema["properties"] == {"wire_code": {"type": "integer", "description": "The code"}}
    assert schema["required"] == ["wire_code"]


@pytest.mark.parametrize("structured_output", [False, True])
@pytest.mark.parametrize("entry", ["build", "build_model_schema"])
def test_pydantic_alias_shared_required_names(structured_output, entry):
    payload = {"wire_code": 7}
    model = SharedAliasedInput.model_validate(payload)
    assert model.first == model.second == 7

    schema = getattr(KernelJsonSchemaBuilder, entry)(SharedAliasedInput, structured_output=structured_output)
    Draft202012Validator.check_schema(schema)

    assert Draft202012Validator(schema).is_valid(payload)
    assert list(schema["properties"]) == ["wire_code"]
    assert schema["required"] == ["wire_code"]


@pytest.mark.parametrize("structured_output", [False, True])
@pytest.mark.parametrize("payload", [{"wire_code": 7}, {"code": 7}])
def test_pydantic_alias_validation_matches_schema(payload, structured_output):
    schema = KernelJsonSchemaBuilder.build(AliasedInput, structured_output=structured_output)
    try:
        AliasedInput.model_validate(payload)
    except ValidationError:
        model_accepts = False
    else:
        model_accepts = True

    assert Draft202012Validator(schema).is_valid(payload) == model_accepts


@pytest.mark.parametrize("model", [AliasedInput, ValidationAliasedInput])
def test_pydantic_alias_parameter_metadata_pipeline(model):
    metadata = KernelParameterMetadata(name="payload", type_object=model)

    assert list(metadata.schema_data["properties"]) == ["wire_code"]
    assert metadata.schema_data["required"] == ["wire_code"]


@pytest.mark.parametrize("caller", ["metadata", "structured_infer"])
@pytest.mark.parametrize(
    ("payload", "accepted"),
    [pytest.param({"code": 7}, True, id="field_name"), pytest.param({"wire_code": 7}, False, id="alias")],
)
def test_pydantic_alias_name_only_model_config(caller, payload, accepted):
    if caller == "metadata":
        schema = KernelParameterMetadata(name="payload", type_object=AliasDisabledInput).schema_data
    else:
        schema = KernelParameterMetadata.infer_schema(type_object=AliasDisabledInput, structured_output=True)
    assert schema is not None

    try:
        AliasDisabledInput.model_validate(payload)
    except ValidationError:
        model_accepts = False
    else:
        model_accepts = True

    assert model_accepts == accepted
    assert Draft202012Validator(schema).is_valid(payload) == model_accepts
    assert schema["properties"] == {"code": {"type": "integer", "description": "A code"}}
    assert schema["required"] == ["code"]


@pytest.mark.parametrize("structured_output", [False, True])
def test_pydantic_alias_string_validation_precedence(structured_output):
    schema = KernelJsonSchemaBuilder.build(ValidationAliasedInput, structured_output=structured_output)

    assert list(schema["properties"]) == ["wire_code"]
    assert schema["required"] == ["wire_code"]
    assert ValidationAliasedInput.model_validate({"wire_code": 7}).code == 7
    with pytest.raises(ValidationError):
        ValidationAliasedInput.model_validate({"legacy_code": 7})


@pytest.mark.parametrize("structured_output", [False, True])
@pytest.mark.parametrize("model", [UnaliasedInput, SerializationAliasedInput])
def test_pydantic_alias_no_input_alias_preserves_names(model, structured_output):
    schema = KernelJsonSchemaBuilder.build(model, structured_output=structured_output)

    assert schema["properties"] == {"code": {"type": "integer"}}
    assert schema["required"] == ["code"]
    assert Draft202012Validator(schema).is_valid({"code": 7})
    assert model.model_validate({"code": 7}).code == 7


@pytest.mark.parametrize("structured_output", [False, True])
def test_pydantic_alias_empty_string(structured_output):
    schema = KernelJsonSchemaBuilder.build(EmptyAliasedInput, structured_output=structured_output)

    assert schema["properties"] == {"": {"type": "integer"}}
    assert schema["required"] == [""]
    assert EmptyAliasedInput.model_validate({"": 7}).code == 7


@pytest.mark.parametrize("structured_output", [False, True])
def test_pydantic_alias_nested_model(structured_output):
    schema = KernelJsonSchemaBuilder.build(NestedAliasedInput, structured_output=structured_output)
    payload = {"wire_child": {"wire_code": 7}}

    assert list(schema["properties"]) == ["wire_child"]
    assert schema["required"] == ["wire_child"]
    assert schema["properties"]["wire_child"]["required"] == ["wire_code"]
    assert Draft202012Validator(schema).is_valid(payload)
    assert NestedAliasedInput.model_validate(payload).child.code == 7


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
