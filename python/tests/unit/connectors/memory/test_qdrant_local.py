# Copyright (c) Microsoft. All rights reserved.

from dataclasses import dataclass
from typing import Annotated

from pytest import approx, fixture
from qdrant_client.models import Distance, VectorParams

from semantic_kernel.connectors.in_memory import InMemoryCollection
from semantic_kernel.connectors.qdrant import QdrantCollection
from semantic_kernel.data.vector import DistanceFunction, VectorStoreField, vectorstoremodel


@vectorstoremodel
@dataclass
class Record:
    id: Annotated[int, VectorStoreField("key")]
    text: Annotated[str, VectorStoreField("data", is_full_text_indexed=True)]
    temperature: Annotated[int, VectorStoreField("data", is_indexed=True)]
    vector: Annotated[list[float] | None, VectorStoreField("vector", dimensions=2)] = None


async def _populated_collection(named_vectors: bool):
    async with QdrantCollection(
        record_type=Record, collection_name="test", location=":memory:", named_vectors=named_vectors
    ) as collection:
        await collection.ensure_collection_exists()
        await collection.upsert([
            Record(1, "a", 1, [1.0, 0.2]),
            Record(2, "a", 5, [0.0, 1.0]),
            Record(3, "a", 9, [1.0, 1.0]),
        ])
        yield collection


@fixture(params=[True, False], ids=["named_vectors", "unnamed_vectors"])
async def local_collection(request):
    async for collection in _populated_collection(request.param):
        yield collection


@fixture
async def named_local_collection():
    async for collection in _populated_collection(True):
        yield collection


async def test_local_vector_search(local_collection):
    results = await local_collection.search(vector=[1.0, 1.0])
    assert [r.record.id async for r in results.results] == [3, 1, 2]


async def test_local_vector_search_single_comparison_filter(local_collection):
    results = await local_collection.search(vector=[1.0, 1.0], filter="lambda x: x.temperature > 1")
    assert [r.record.id async for r in results.results] == [3, 2]


async def test_local_hybrid_search_single_comparison_filter(named_local_collection):
    results = await named_local_collection.hybrid_search(
        values=["a"],
        vector=[1.0, 1.0],
        additional_property_name="text",
        filter="lambda x: x.temperature > 1",
    )
    assert sorted([r.record.id async for r in results.results]) == [2, 3]


@vectorstoremodel
@dataclass
class ScoreRecord:
    id: Annotated[int, VectorStoreField("key")]
    tag: Annotated[str, VectorStoreField("data")]
    vector: Annotated[list[float] | None, VectorStoreField("vector", dimensions=4)] = None


@vectorstoremodel
@dataclass
class CosineDistanceRecord:
    id: Annotated[int, VectorStoreField("key")]
    tag: Annotated[str, VectorStoreField("data")]
    vector: Annotated[
        list[float] | None,
        VectorStoreField("vector", dimensions=4, distance_function=DistanceFunction.COSINE_DISTANCE),
    ] = None


@vectorstoremodel
@dataclass
class CosineSimilarityRecord:
    id: Annotated[int, VectorStoreField("key")]
    tag: Annotated[str, VectorStoreField("data")]
    vector: Annotated[
        list[float] | None,
        VectorStoreField("vector", dimensions=4, distance_function=DistanceFunction.COSINE_SIMILARITY),
    ] = None


SCORE_DOCS = [
    ScoreRecord(1, "exact", [1.0, 0.0, 0.0, 0.0]),
    ScoreRecord(2, "ortho", [0.0, 1.0, 0.0, 0.0]),
    ScoreRecord(3, "opposite", [-1.0, 0.0, 0.0, 0.0]),
]
SCORE_QUERY = [1.0, 0.0, 0.0, 0.0]


async def test_default_score_semantics_match_in_memory():
    async with (
        QdrantCollection(record_type=ScoreRecord, collection_name="score_test", location=":memory:") as qdrant,
        InMemoryCollection(record_type=ScoreRecord, collection_name="score_test") as in_mem,
    ):
        await qdrant.ensure_collection_exists()
        await in_mem.ensure_collection_exists()
        await qdrant.upsert(SCORE_DOCS)
        await in_mem.upsert(SCORE_DOCS)

        qdrant_scores = {r.record.tag: r.score async for r in (await qdrant.search(vector=SCORE_QUERY, top=3)).results}
        in_memory_scores = {
            r.record.tag: r.score async for r in (await in_mem.search(vector=SCORE_QUERY, top=3)).results
        }

        assert qdrant_scores["exact"] == approx(0.0, abs=1e-5)
        assert qdrant_scores["ortho"] == approx(1.0, abs=1e-5)
        assert qdrant_scores["opposite"] == approx(2.0, abs=1e-5)
        for tag in ("exact", "ortho", "opposite"):
            assert qdrant_scores[tag] == approx(in_memory_scores[tag], abs=1e-5)


async def test_explicit_cosine_distance_and_similarity_scores():
    async with (
        QdrantCollection(
            record_type=CosineDistanceRecord, collection_name="dist_test", location=":memory:"
        ) as dist_col,
        QdrantCollection(
            record_type=CosineSimilarityRecord, collection_name="sim_test", location=":memory:"
        ) as sim_col,
    ):
        await dist_col.ensure_collection_exists()
        await sim_col.ensure_collection_exists()
        await dist_col.upsert([
            CosineDistanceRecord(1, "exact", [1.0, 0.0, 0.0, 0.0]),
            CosineDistanceRecord(2, "opposite", [-1.0, 0.0, 0.0, 0.0]),
        ])
        await sim_col.upsert([
            CosineSimilarityRecord(1, "exact", [1.0, 0.0, 0.0, 0.0]),
            CosineSimilarityRecord(2, "opposite", [-1.0, 0.0, 0.0, 0.0]),
        ])

        distance_scores = {
            r.record.tag: r.score async for r in (await dist_col.search(vector=SCORE_QUERY, top=2)).results
        }
        similarity_scores = {
            r.record.tag: r.score async for r in (await sim_col.search(vector=SCORE_QUERY, top=2)).results
        }

        assert distance_scores["exact"] == approx(0.0, abs=1e-5)
        assert distance_scores["opposite"] == approx(2.0, abs=1e-5)
        assert similarity_scores["exact"] == approx(1.0, abs=1e-5)
        assert similarity_scores["opposite"] == approx(-1.0, abs=1e-5)


async def test_default_field_backed_by_dot_metric_keeps_raw_scores():
    async with QdrantCollection(
        record_type=ScoreRecord, collection_name="dot_override", location=":memory:"
    ) as collection:
        await collection.ensure_collection_exists(
            vectors_config={"vector": VectorParams(size=4, distance=Distance.DOT)}
        )
        await collection.upsert([ScoreRecord(1, "scaled", [2.0, 0.0, 0.0, 0.0])])
        results = await collection.search(vector=SCORE_QUERY, top=1)
        result = await anext(results.results)
        assert result.record.tag == "scaled"
        assert result.score == approx(2.0, abs=1e-5)


async def test_transient_get_collection_failure_keeps_raw_dot_scores_and_retries():
    async with QdrantCollection(
        record_type=ScoreRecord, collection_name="dot_retry", location=":memory:"
    ) as collection:
        await collection.ensure_collection_exists(
            vectors_config={"vector": VectorParams(size=4, distance=Distance.DOT)}
        )
        await collection.upsert([ScoreRecord(1, "scaled", [2.0, 0.0, 0.0, 0.0])])

        original_get_collection = collection.qdrant_client.get_collection
        call_count = 0

        async def flaky_get_collection(*args, **kwargs):
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                raise TimeoutError("transient get_collection failure")
            return await original_get_collection(*args, **kwargs)

        collection.qdrant_client.get_collection = flaky_get_collection

        scores = []
        for _ in range(3):
            results = await collection.search(vector=SCORE_QUERY, top=1)
            result = await anext(results.results)
            scores.append(result.score)

        assert scores == [approx(2.0, abs=1e-5), approx(2.0, abs=1e-5), approx(2.0, abs=1e-5)]
        assert call_count == 2
        assert collection._vector_distance_metrics["vector"] == Distance.DOT
