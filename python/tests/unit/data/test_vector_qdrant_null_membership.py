# Copyright (c) Microsoft. All rights reserved.

"""Regression: IN/NOT IN filters with None must not pass None to MatchAny (#14905)."""

from unittest.mock import MagicMock

import pytest
from qdrant_client.async_qdrant_client import AsyncQdrantClient
from qdrant_client.models import (
    FieldCondition,
    Filter,
    IsNullCondition,
    MatchAny,
    PayloadField,
)

from semantic_kernel.connectors.qdrant import QdrantCollection
from semantic_kernel.data.vector import (
    VectorStoreCollectionDefinition,
    VectorStoreField,
)


@pytest.fixture
def collection() -> QdrantCollection:
    definition = VectorStoreCollectionDefinition(
        fields=[
            VectorStoreField("key", name="id", type="str"),
            VectorStoreField("data", name="tenant", type="str"),
            VectorStoreField("vector", name="vector", dimensions=2, type="float"),
        ]
    )
    return QdrantCollection(
        record_type=dict,
        collection_name="temps",
        definition=definition,
        client=MagicMock(spec=AsyncQdrantClient),
    )


def test_qdrant_in_with_none_matches_null(collection: QdrantCollection) -> None:
    parsed = collection._build_filter("lambda x: x.tenant in ['a', None]")
    assert parsed == Filter(
        should=[
            FieldCondition(key="tenant", match=MatchAny(any=["a"])),
            IsNullCondition(is_null=PayloadField(key="tenant")),
        ]
    )


def test_qdrant_not_in_with_none_excludes_null(collection: QdrantCollection) -> None:
    parsed = collection._build_filter("lambda x: x.tenant not in ['a', None]")
    assert parsed == Filter(
        must_not=[
            FieldCondition(key="tenant", match=MatchAny(any=["a"])),
            IsNullCondition(is_null=PayloadField(key="tenant")),
        ]
    )


def test_qdrant_in_only_none(collection: QdrantCollection) -> None:
    parsed = collection._build_filter("lambda x: x.tenant in [None]")
    assert parsed == IsNullCondition(is_null=PayloadField(key="tenant"))


def test_qdrant_not_in_only_none(collection: QdrantCollection) -> None:
    parsed = collection._build_filter("lambda x: x.tenant not in [None]")
    assert parsed == Filter(must_not=[IsNullCondition(is_null=PayloadField(key="tenant"))])


def test_qdrant_in_without_none_unchanged(collection: QdrantCollection) -> None:
    parsed = collection._build_filter("lambda x: x.tenant in ['a', 'b']")
    assert parsed == FieldCondition(key="tenant", match=MatchAny(any=["a", "b"]))


def test_qdrant_in_empty_list_matches_nothing(collection: QdrantCollection) -> None:
    parsed = collection._build_filter("lambda x: x.tenant in []")
    assert parsed == FieldCondition(key="tenant", match=MatchAny(any=[]))


def test_qdrant_not_in_empty_list_excludes_nothing(collection: QdrantCollection) -> None:
    parsed = collection._build_filter("lambda x: x.tenant not in []")
    assert parsed == Filter(must_not=[FieldCondition(key="tenant", match=MatchAny(any=[]))])
