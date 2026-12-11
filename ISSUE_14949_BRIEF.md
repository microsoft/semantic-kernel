# Issue #14949: Python: Bug: AzureAIInferenceChatCompletion fails on finish reasons that FinishReason does not define

- **Repository**: [microsoft/semantic-kernel](https://github.com/microsoft/semantic-kernel)
- **Issue Link**: [https://github.com/microsoft/semantic-kernel/issues/14949](https://github.com/microsoft/semantic-kernel/issues/14949)
- **Reported By**: @Shizoqua
- **Labels**: None
- **Working Branch**: `fix/issue-14949`

---

## 📋 Problem Description

**Describe the bug**
`AzureAIInferenceChatCompletion` converts the finish reason with `FinishReason(choice.finish_reason)` in both the streaming and non-streaming paths. Any value outside the `FinishReason` enum raises `ValueError`, so the whole response or stream fails and the content is lost. The Azure AI Inference endpoint serves many models, and some return other values, such as `model_length` from Mistral models when the context window is reached. The Mistral AI connector already handles this case (#14696).

**To Reproduce**
```python
import asyncio
from unittest.mock import AsyncMock

from azure.ai.inference.models import ChatChoice, ChatCompletions, ChatResponseMessage

from semantic_kernel.connectors.ai.azure_ai_inference import (
    AzureAIInferenceChatCompletion,
    AzureAIInferenceChatPromptExecutionSettings,
)
from semantic_kernel.contents import ChatHistory


async def main() -> None:
    service = AzureAIInferenceChatCompletion(
        ai_model_id="test-model", endpoint="https://test-endpoint.example.com", api_key="test-key"
    )
    service.client.complete = AsyncMock(
        return_value=ChatCompletions(
            id="test-id",
            created=0,
            model="test-model",
            choices=[
                ChatChoice(
                    index=0,
                    finish_reason="model_length",
                    message=ChatResponseMessage(role="assistant", content="Partial answer"),
                )
            ],
        )
    )
    history = ChatHistory()
    history.add_user_message("Summarize this long document.")
    result = await service.get_chat_message_contents(history, AzureAIInferenceChatPromptExecutionSettings())
    print(result[0].content, result[0].finish_reason)


asyncio.run(main())
```

Output:
```
ValueError: 'model_length' is not a valid FinishReason
```

**Expected behavior**
The response is returned. `model_length` maps to `FinishReason.LENGTH`, like in the Mistral AI connector, and other unknown values give `finish_reason=None` instead of failing.

**Platform**
 - Language: Python
 - Source: main branch (452c45f), semantic-kernel 1.47.0
 - AI model: Mistral models through Azure AI Inference
 - IDE: N/A
 - OS: Linux

**Additional context**
I would like to take this one and will open a PR.


---

## 🎯 Maintainer Triage & Resolution Checklist

- [ ] **1. Reproduce**: Write a minimal failing test case or reproduction script.
- [ ] **2. Pinpoint Root Cause**: Trace the bug to the specific module/function.
- [ ] **3. Implement Minimal Fix**: Keep the diff concise and strictly adhere to repo style.
- [ ] **4. Verify Tests**: Run repository unit/integration test suite locally.
- [ ] **5. Commit with Clean Message**: E.g. `fix: resolve python: bug: azureaiinferencechatcompletion fails on finish reasons that finishreason does not define (#14949)`
- [ ] **6. Push & Open PR**:
  ```bash
  git push -u origin fix/issue-14949
  gh pr create --repo microsoft/semantic-kernel --title "fix: Python: Bug: AzureAIInferenceChatCompletion fails on finish reasons that FinishReason does not define (#14949)" --body "Closes #14949"
  ```
