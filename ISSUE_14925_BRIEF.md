# Issue #14925: Python: Bug: Vector store upsert sends precomputed vectors to the embedding generator and replaces them

- **Repository**: [microsoft/semantic-kernel](https://github.com/microsoft/semantic-kernel)
- **Issue Link**: [https://github.com/microsoft/semantic-kernel/issues/14925](https://github.com/microsoft/semantic-kernel/issues/14925)
- **Reported By**: @chaitanya0305
- **Labels**: None
- **Working Branch**: `fix/issue-14925`

---

## 📋 Problem Description


**Describe the bug**
When a collection (or the vector field) has an `embedding_generator`, `upsert()` passes the current value of every vector field to the generator, even when that value is already a vector. A record upserted with a precomputed embedding (`[0.1, 0.9, ...]` or a numpy array) has its vector sent to the generator as if it were text.

- With OpenAI / Azure OpenAI embeddings the upsert fails: `OpenAIEmbeddingPromptExecutionSettings.input` rejects the list of floats.
- With other generators the stored vector is silently replaced by the embedding of the vector itself, so later searches return wrong results.

A collection-level generator is needed for `collection.search("some text")` and for `create_search_function()` (the RAG tool for agents), so setting one is the normal setup. It then becomes impossible to upsert records whose embeddings were computed elsewhere. The behavior is the same in every connector, because it lives in the shared `VectorStoreRecordHandler`.

**To Reproduce**
```python
import asyncio
from dataclasses import dataclass
from typing import Annotated

import numpy as np

from semantic_kernel.connectors.ai.embedding_generator_base import EmbeddingGeneratorBase
from semantic_kernel.connectors.in_memory import InMemoryCollection
from semantic_kernel.data.vector import VectorStoreField, vectorstoremodel


class FakeEmbeddings(EmbeddingGeneratorBase):
    async def generate_embeddings(self, texts, settings=None, **kwargs):
        print("embedding generator called with:", texts)
        return np.array([[float(len(str(t))), 0.0] for t in texts])


@vectorstoremodel
@dataclass
class Doc:
    id: Annotated[str, VectorStoreField("key")]
    content: Annotated[str, VectorStoreField("data")]
    vector: Annotated[list[float] | str | None, VectorStoreField("vector", dimensions=2)] = None


async def main():
    # The generator is set so that search("some text") works.
    collection = InMemoryCollection(
        record_type=Doc, collection_name="docs", embedding_generator=FakeEmbeddings(ai_model_id="fake")
    )
    await collection.upsert(Doc(id="1", content="hello", vector=[0.1, 0.9]))
    print("stored vector:", collection.inner_storage["1"]["vector"])


asyncio.run(main())
```

Output:
```
embedding generator called with: [[0.1, 0.9]]
stored vector: [10.  0.]
```

**Expected behavior**
A vector field that already holds a vector is stored as is. Only values that still need embedding (for example a string) go to the generator. In a mixed batch, only those records are embedded. This matches the .NET behavior after microsoft/semantic-kernel#11842, where a `ReadOnlyMemory<float>` property is used as is even when an embedding generator is configured.

**Root cause**
`python/semantic_kernel/data/vector.py`, `VectorStoreRecordHandler._add_vectors_to_records()` (line 1089) adds every vector field that has a generator. `_add_embedding_to_object()` (lines 1113-1157) then collects the field value of every record (line 1130) and passes all of them to `generate_raw_embeddings()` (line 1139), without checking whether a value is already a vector.

**Platform**
 - Language: Python
 - Source: main branch (e370432d6), semantic-kernel 1.47.0
 - AI model: any embedding generator (repro uses an offline fake one)
 - OS: macOS

**Additional context**
A tested fix is ready on branch `chaitanya0305:fix/keep-precomputed-vectors`.


---

## 🎯 Maintainer Triage & Resolution Checklist

- [ ] **1. Reproduce**: Write a minimal failing test case or reproduction script.
- [ ] **2. Pinpoint Root Cause**: Trace the bug to the specific module/function.
- [ ] **3. Implement Minimal Fix**: Keep the diff concise and strictly adhere to repo style.
- [ ] **4. Verify Tests**: Run repository unit/integration test suite locally.
- [ ] **5. Commit with Clean Message**: E.g. `fix: resolve python: bug: vector store upsert sends precomputed vectors to the embedding generator and replaces them (#14925)`
- [ ] **6. Push & Open PR**:
  ```bash
  git push -u origin fix/issue-14925
  gh pr create --repo microsoft/semantic-kernel --title "fix: Python: Bug: Vector store upsert sends precomputed vectors to the embedding generator and replaces them (#14925)" --body "Closes #14925"
  ```
