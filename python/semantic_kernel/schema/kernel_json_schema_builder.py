# Copyright (c) Microsoft. All rights reserved.

import ast
import builtins
import functools
import operator
import sys
import types
from enum import Enum
from typing import Any, ClassVar, Literal, Union, get_args, get_origin, get_type_hints

from semantic_kernel.const import PARSED_ANNOTATION_UNION_DELIMITER
from semantic_kernel.exceptions.function_exceptions import FunctionInvalidParameterConfiguration
from semantic_kernel.kernel_pydantic import KernelBaseModel

TYPE_MAPPING = {
    int: "integer",
    str: "string",
    bool: "boolean",
    float: "number",
    list: "array",
    dict: "object",
    set: "array",
    tuple: "array",
    type(None): "null",
    "int": "integer",
    "str": "string",
    "bool": "boolean",
    "float": "number",
    "list": "array",
    "dict": "object",
    "set": "array",
    "tuple": "array",
    "object": "object",
    "array": "array",
    "None": "null",
    "NoneType": "null",
}


class KernelJsonSchemaBuilder:
    """Kernel JSON schema builder."""

    @classmethod
    def build(
        cls, parameter_type: type | str | Any, description: str | None = None, structured_output: bool = False
    ) -> dict[str, Any]:
        """Builds the JSON schema for a given parameter type and description.

        Args:
            parameter_type: The parameter type.
            description: The description of the parameter. Defaults to None.
            structured_output: Whether the outputs are structured. Defaults to False.

        Returns:
            dict[str, Any]: The JSON schema for the parameter type.
        """
        if isinstance(parameter_type, str):
            return cls.build_from_type_name(parameter_type, description)
        if isinstance(parameter_type, KernelBaseModel):
            return cls.build_model_schema(parameter_type, description, structured_output)
        if isinstance(parameter_type, type) and issubclass(parameter_type, Enum):
            return cls.build_enum_schema(parameter_type, description)
        if hasattr(parameter_type, "__annotations__"):
            return cls.build_model_schema(parameter_type, description, structured_output)
        if hasattr(parameter_type, "__args__"):
            return cls.handle_complex_type(parameter_type, description, structured_output)
        schema = cls.get_json_schema(parameter_type)
        if description:
            schema["description"] = description
        return schema

    @classmethod
    def build_model_schema(
        cls, model: type | KernelBaseModel, description: str | None = None, structured_output: bool = False
    ) -> dict[str, Any]:
        """Builds the JSON schema for a given model and description.

        Args:
            model: The model type.
            description: The description of the model. Defaults to None.
            structured_output: Whether the outputs are structured. Defaults to False.

        Returns:
            dict[str, Any]: The JSON schema for the model.
        """
        # TODO (moonbox3): add support for handling forward references, which is not currently tested
        # https://github.com/microsoft/semantic-kernel/issues/6464
        properties = {}
        required = []

        if not isinstance(model, type):
            model = type(model)
        model_module_globals = vars(sys.modules[model.__module__])
        hints = get_type_hints(model, globalns=model_module_globals, localns={})

        for field_name, field_type in hints.items():
            if field_type is ClassVar or get_origin(field_type) is ClassVar:
                # ClassVar annotations are class-level constants: pydantic
                # excludes them from model fields and serialized instances,
                # so they must not become (required) schema properties.
                continue
            field_type = cls._resolve_nested_forward_refs(field_type, model_module_globals)
            field_description = None
            if hasattr(model, "model_fields") and field_name in model.model_fields:
                field_info = model.model_fields[field_name]
                field_description = getattr(field_info, "description", None)
                if field_description is None:
                    metadata = getattr(field_info, "metadata", None)
                    if isinstance(metadata, dict):
                        field_description = metadata.get("description")
                    elif isinstance(metadata, (list, tuple)):
                        for item in metadata:
                            if isinstance(item, str):
                                field_description = item
                                break
                            if isinstance(item, dict) and isinstance(item.get("description"), str):
                                field_description = item["description"]
                                break
            if not cls._is_optional(field_type):
                required.append(field_name)
            properties[field_name] = cls.build(field_type, field_description, structured_output)

        schema = {"type": "object", "properties": properties}
        if required:
            schema["required"] = required
        if structured_output:
            schema["additionalProperties"] = False  # type: ignore
        if description:
            schema["description"] = description

        return schema

    @classmethod
    def _is_optional(cls, field_type: Any) -> bool:
        return get_origin(field_type) in {types.UnionType, Union} and type(None) in get_args(field_type)

    @classmethod
    def build_from_type_name(cls, parameter_type: str, description: str | None = None) -> dict[str, Any]:
        """Builds the JSON schema for a given parameter type name and description.

        Args:
            parameter_type (str): The parameter type name.
            description (str, optional): The description of the parameter. Defaults to None.

        Returns:
            dict[str, Any]: The JSON schema for the parameter type.
        """
        schema: dict[str, Any] = {}
        if PARSED_ANNOTATION_UNION_DELIMITER in parameter_type:
            # this means it is a Union or | so need to build with "anyOf"
            types = parameter_type.split(PARSED_ANNOTATION_UNION_DELIMITER)
            schemas = [cls.build_from_type_name(t.strip(), description) for t in types]
            schema["anyOf"] = schemas
        else:
            type_name = TYPE_MAPPING.get(parameter_type, "object")
            schema["type"] = type_name
            if description:
                schema["description"] = description
        return schema

    @classmethod
    def get_json_schema(cls, parameter_type: type) -> dict[str, Any]:
        """Gets JSON schema for a given parameter type.

        Args:
            parameter_type (type): The parameter type.

        Returns:
            dict[str, Any]: The JSON schema for the parameter type.
        """
        type_name = TYPE_MAPPING.get(parameter_type, "object")
        return {"type": type_name}

    _TYPE_EXPRESSION_NODES = (
        ast.Expression,
        ast.Name,
        ast.Attribute,
        ast.Subscript,
        ast.Tuple,
        ast.List,
        ast.Load,
        ast.Constant,
        ast.BinOp,
        ast.BitOr,
    )

    @classmethod
    def _is_type_expression(cls, source: str) -> bool:
        """Return whether `source` parses as a type expression and nothing more.

        A forward reference names a type: an identifier, a dotted path, a subscription such as
        `dict[str, Inner]`, or a `X | None` union. Calls, lambdas and comprehensions are not part
        of that grammar, so rejecting them limits `_evaluate_type_expression` to the few
        operations a type annotation is made of.
        """
        try:
            tree = ast.parse(source, mode="eval")
        except SyntaxError:
            return False
        for node in ast.walk(tree):
            if not isinstance(node, cls._TYPE_EXPRESSION_NODES):
                return False
            if isinstance(node, ast.Constant) and not isinstance(node.value, (str, int, bool, type(None))):
                return False
        return True

    @classmethod
    def _evaluate_type_expression(cls, node: ast.AST, globalns: dict[str, Any]) -> Any:
        """Evaluate a tree that `_is_type_expression` admitted, without using `eval`.

        Names are looked up the way `eval` looks them up, in `globalns` first and then in the
        builtins. Every other admitted node is a subscription, an attribute access, a `|` union,
        a tuple or list of arguments, or a literal; there is no call node to evaluate.
        """
        if isinstance(node, ast.Expression):
            return cls._evaluate_type_expression(node.body, globalns)
        if isinstance(node, ast.Name):
            if node.id in globalns:
                return globalns[node.id]
            return getattr(builtins, node.id)
        if isinstance(node, ast.Attribute):
            return getattr(cls._evaluate_type_expression(node.value, globalns), node.attr)
        if isinstance(node, ast.Subscript):
            value = cls._evaluate_type_expression(node.value, globalns)
            return value[cls._evaluate_type_expression(node.slice, globalns)]
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
            left = cls._evaluate_type_expression(node.left, globalns)
            return left | cls._evaluate_type_expression(node.right, globalns)
        if isinstance(node, ast.Tuple):
            return tuple(cls._evaluate_type_expression(element, globalns) for element in node.elts)
        if isinstance(node, ast.List):
            return [cls._evaluate_type_expression(element, globalns) for element in node.elts]
        if isinstance(node, ast.Constant):
            return node.value
        raise TypeError(f"Unsupported node in a type expression: {type(node).__name__}")

    @classmethod
    def _is_type_or_typing_construct(cls, value: Any) -> bool:
        """Return whether `value` is something a forward reference can name.

        That is a class (a model, an enum, a builtin) or a typing construct such as
        `dict[str, Inner]`, `Optional[Inner]` or `Inner | None`, all of which `get_origin` recognizes.
        """
        return isinstance(value, type) or get_origin(value) is not None

    @classmethod
    def _resolve_nested_forward_refs(cls, annotation: Any, globalns: dict[str, Any]) -> Any:
        """Resolve string forward references nested inside a generic alias.

        `get_type_hints` evaluates an annotation that *is* a string, but it does not descend into
        a generic alias that already exists as an object. `list["Inner"]` goes through
        `list.__class_getitem__`, which stores `"Inner"` verbatim instead of wrapping it in a
        `ForwardRef`, so nothing resolves it and `build` formats the bare string rather than the
        class it names.

        Args:
            annotation: The annotation to resolve, typically a generic alias.
            globalns: The globals of the module the owning model was defined in.

        Returns:
            Any: The annotation with resolvable string arguments replaced by the types they name,
                or the original annotation when a reference does not resolve to a type.
        """
        args = get_args(annotation)
        if not args:
            return annotation

        resolved_args = []
        changed = False
        for arg in args:
            reference = arg if isinstance(arg, str) else getattr(arg, "__forward_arg__", None)
            if reference is not None:
                if not cls._is_type_expression(reference):
                    # Anything that isn't the grammar of a type expression is not a forward
                    # reference; refuse to evaluate it rather than widen what a stray
                    # annotation can run while a schema is being built.
                    return annotation
                try:
                    resolved = cls._evaluate_type_expression(ast.parse(reference, mode="eval"), globalns)
                except Exception:
                    # Not resolvable from this module; leave the annotation alone so the existing
                    # fallback applies instead of raising while a schema is being built.
                    return annotation
                if not cls._is_type_or_typing_construct(resolved):
                    # The name exists but is a module, a function or a plain value rather than a
                    # type. Substituting it would make `build` raise or describe the wrong object,
                    # so keep the reference as written and let the existing fallback apply.
                    return annotation
                changed = True
            else:
                resolved = cls._resolve_nested_forward_refs(arg, globalns)
                changed = changed or resolved is not arg
            resolved_args.append(resolved)

        if not changed:
            return annotation

        copy_with = getattr(annotation, "copy_with", None)
        if copy_with is not None:
            return copy_with(tuple(resolved_args))
        origin = get_origin(annotation)
        if origin is None:
            return annotation
        if origin is types.UnionType:
            # A PEP 604 union such as `list["Inner"] | None` has no `copy_with`, and
            # `types.UnionType[...]` is not subscriptable, so rebuild it with `|`.
            return functools.reduce(operator.or_, resolved_args)
        try:
            return origin[tuple(resolved_args)]
        except TypeError:
            return annotation

    @classmethod
    def handle_complex_type(
        cls, parameter_type: type, description: str | None = None, structured_output: bool = False
    ) -> dict[str, Any]:
        """Handles building the JSON schema for complex types.

        Args:
            parameter_type: The parameter type.
            description: The description of the parameter. Defaults to None.
            structured_output: Whether the outputs are structured. Defaults to False.

        Returns:
            dict[str, Any]: The JSON schema for the parameter type.
        """
        origin = get_origin(parameter_type)
        args = get_args(parameter_type)

        schema: dict[str, Any] = {}
        if origin is list or origin is set:
            item_type = args[0]
            schema = {
                "type": "array",
                "items": cls.build(item_type, structured_output=structured_output),
            }
            if description:
                schema["description"] = description
            return schema
        if origin is dict:
            _, value_type = args
            additional_properties = cls.build(value_type, structured_output=structured_output)
            if additional_properties == {"type": "object"}:
                additional_properties["properties"] = {}
            schema = {"type": "object", "additionalProperties": additional_properties}
            if description:
                schema["description"] = description
            if structured_output:
                schema["additionalProperties"] = False
            return schema
        if origin is tuple:
            if len(args) == 2 and args[1] is Ellipsis:
                # tuple[X, ...] holds any number of X, like list[X]
                schema = {"type": "array", "items": cls.build(args[0], structured_output=structured_output)}
            else:
                items = [cls.build(arg, structured_output=structured_output) for arg in args]
                schema = {"type": "array", "items": items}
            if description:
                schema["description"] = description
            if structured_output:
                schema["additionalProperties"] = False
            return schema
        if origin is Literal:
            values = [arg.value if isinstance(arg, Enum) else arg for arg in args]
            value_types = {"null" if v is None else TYPE_MAPPING.get(type(v), "string") for v in values}
            ordered_types = sorted(value_types, key=lambda t: (t == "null", t))
            schema = {"type": ordered_types[0] if len(ordered_types) == 1 else ordered_types, "enum": values}
            if description:
                schema["description"] = description
            return schema
        if origin in {Union, types.UnionType}:
            # Handle Optional[T] (Union[T, None]) by making schema nullable
            if len(args) == 2 and type(None) in args:
                non_none_type = args[0] if args[1] is type(None) else args[1]
                schema = cls.build(non_none_type, structured_output=structured_output)
                schema_types = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
                schema["type"] = schema_types if "null" in schema_types else [*schema_types, "null"]
                if "enum" in schema and None not in schema["enum"]:
                    schema["enum"] = [*schema["enum"], None]
                if description:
                    schema["description"] = description
                if structured_output:
                    schema["additionalProperties"] = False
                return schema
            schemas = [cls.build(arg, description, structured_output=structured_output) for arg in args]
            return {"anyOf": schemas}
        schema = cls.get_json_schema(parameter_type)
        if description:
            schema["description"] = description
        if structured_output:
            schema["additionalProperties"] = False
        return schema

    @classmethod
    def build_enum_schema(cls, enum_type: type, description: str | None = None) -> dict[str, Any]:
        """Builds the JSON schema for an enum type.

        Args:
            enum_type (type): The enum type.
            description (str, optional): The description of the enum. Defaults to None.

        Returns:
            dict[str, Any]: The JSON schema for the enum type.
        """
        if not issubclass(enum_type, Enum):
            raise FunctionInvalidParameterConfiguration(f"{enum_type} is not a valid Enum type")

        try:
            enum_values = [item.value for item in enum_type]
        except TypeError as ex:
            raise FunctionInvalidParameterConfiguration(f"Failed to get enum values for {enum_type}") from ex
        schema = {"type": TYPE_MAPPING.get(type(enum_values[0]), "string"), "enum": enum_values}
        if description:
            schema["description"] = description
        return schema
