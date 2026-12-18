# Copyright (c) Microsoft. All rights reserved.

"""Regression: float equality in Qdrant filters uses a closed range (#14885)."""

from unittest.mock import MagicMock

import pytest
from qdrant_client.async_qdrant_client import AsyncQdrantClient
from qdrant_client.models import FieldCondition, Filter, MatchValue, Range

from semantic_kernel.connectors.qdrant import QdrantCollection
from semantic_kernel.data.vector import (
    VectorStoreCollectionDefinition,
    VectorStoreField,
)


@pytest.fixture
def numeric_definition() -> VectorStoreCollectionDefinition:
    return VectorStoreCollectionDefinition(
        fields=[
            VectorStoreField("key", name="id", type="str"),
            VectorStoreField("data", name="score", type="float"),
            VectorStoreField("vector", name="vector", dimensions=2, type="float"),
        ]
    )


@pytest.fixture
def collection(numeric_definition: VectorStoreCollectionDefinition) -> QdrantCollection:
    return QdrantCollection(
        record_type=dict,
        collection_name="temps",
        definition=numeric_definition,
        client=MagicMock(spec=AsyncQdrantClient),
    )


def test_qdrant_float_eq_uses_closed_range(collection: QdrantCollection) -> None:
    parsed = collection._build_filter("lambda x: x.score == 0.5")
    assert parsed == FieldCondition(key="score", range=Range(gte=0.5, lte=0.5))


def test_qdrant_float_not_eq_uses_closed_range(collection: QdrantCollection) -> None:
    parsed = collection._build_filter("lambda x: x.score != 0.5")
    assert parsed == Filter(must_not=[FieldCondition(key="score", range=Range(gte=0.5, lte=0.5))])


def test_qdrant_int_eq_still_uses_match_value(collection: QdrantCollection) -> None:
    parsed = collection._build_filter("lambda x: x.score == 1")
    assert parsed == FieldCondition(key="score", match=MatchValue(value=1))
