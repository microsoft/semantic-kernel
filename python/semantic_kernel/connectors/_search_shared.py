# Copyright (c) Microsoft. All rights reserved.


import ast
import sys
from collections.abc import Callable, Sequence
from inspect import getsourcelines
from urllib.parse import quote_plus

if sys.version_info >= (3, 12):
    from typing import override  # pragma: no cover
else:
    from typing_extensions import override  # pragma: no cover


def get_filter_nodes(filter_lambda: Callable | str) -> Sequence[ast.AST]:
    """Parse a filter and return the AST nodes to visit.

    For a callable, inspect returns the whole source line. It is often an assignment and can hold more
    than one lambda, so only the lambda the callable was created from is returned.
    """
    if isinstance(filter_lambda, str):
        tree = ast.parse(filter_lambda)
        return [node for node in ast.walk(tree) if isinstance(node, ast.Lambda)] or [tree]
    lines, first_line = getsourcelines(filter_lambda)
    source = "".join(lines)
    indent = len(source) - len(source.lstrip())
    tree = ast.parse(source.strip())
    lambdas = [node for node in ast.walk(tree) if isinstance(node, ast.Lambda)]
    if len(lambdas) < 2:
        return lambdas or [tree]
    # Map the bytecode positions of the callable onto the stripped source,
    # then keep the innermost lambda whose body holds one of them.
    positions = set()
    for line, _, col, _ in filter_lambda.__code__.co_positions():
        if line is None or col is None:
            continue
        line -= first_line - 1
        positions.add((line, col - indent if line == 1 else col))
    matches = [
        node
        for node in lambdas
        if any(
            (node.body.lineno, node.body.col_offset) <= pos < (node.body.end_lineno or 0, node.body.end_col_offset or 0)
            for pos in positions
        )
    ]
    if not matches:
        raise ValueError("Could not find the filter lambda in its source.")
    return matches[-1:]


class SearchLambdaVisitor(ast.NodeVisitor):
    """Visitor to parse a lambda function for Brave and Google Search filters."""

    def __init__(self, valid_parameters: list[str]):
        """Initialize the visitor with a list of valid parameters."""
        self.filters: list[dict[str, str]] = []
        self.valid_parameters = valid_parameters

    @override
    def visit_Lambda(self, node):
        self.visit(node.body)

    @override
    def visit_Compare(self, node):
        # Only support x.FIELD == VALUE
        if not (isinstance(node.left, ast.Attribute) and isinstance(node.left.value, ast.Name)):
            raise NotImplementedError("Left side must be x.FIELD.")
        field = node.left.attr
        if not (len(node.ops) == 1 and isinstance(node.ops[0], ast.Eq)):
            raise NotImplementedError("Only == comparisons are supported.")
        right = node.comparators[0]
        if isinstance(right, ast.Constant):
            if right.value is None:
                raise NotImplementedError("None values are not supported.")
            value = str(right.value)
        else:
            raise NotImplementedError("Only constant values are supported on the right side.")
        if field not in self.valid_parameters:
            raise ValueError(f"Field '{field}' is not supported.")
        self.filters.append({field: quote_plus(value)})

    @override
    def visit_BoolOp(self, node):
        if not isinstance(node.op, ast.And):
            raise NotImplementedError("Only 'and' of == comparisons is supported.")
        for v in node.values:
            self.visit(v)
