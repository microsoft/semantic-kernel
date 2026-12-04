# Issue #14842: Python: Bug: BinaryContent/ImageContent/AudioContent from raw bytes raise UnicodeDecodeError on data_uri and to_prompt

- **Repository**: [microsoft/semantic-kernel](https://github.com/microsoft/semantic-kernel)
- **Issue Link**: [https://github.com/microsoft/semantic-kernel/issues/14842](https://github.com/microsoft/semantic-kernel/issues/14842)
- **Reported By**: @1AbdullahButt
- **Labels**: None
- **Working Branch**: `fix/issue-14842`

---

## 📋 Problem Description

**Describe the bug**
`BinaryContent`, `ImageContent` and `AudioContent` created from raw bytes, without passing `data_format="base64"`, can't be serialized when the bytes aren't valid UTF-8, which is the case for almost every real image or audio file. `DataUri` keeps the bytes with no format, and `DataUri._data_str()` then calls `self.data_bytes.decode("utf-8")`. So `data_uri`, `data_string`, `==` and `ChatHistory.to_prompt()` raise `UnicodeDecodeError`. Bytes that do decode but contain XML-unsafe characters (for example `b"\x00\x01"`) serialize as raw characters and come back from `from_rendered_prompt()` as `TextContent`.

`data_uri` is what the Azure AI Inference and Google AI / Vertex AI connectors read for these items.

**To Reproduce**
```python
from semantic_kernel.contents import ImageContent, ChatHistory

png = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"
image = ImageContent(data=png, mime_type="image/png")

image.data           # b'\x89PNG...'  (fine)
image.data_uri       # UnicodeDecodeError: 'utf-8' codec can't decode byte 0x89 in position 0
image == ImageContent(data=png, mime_type="image/png")  # same error

history = ChatHistory()
history.add_user_message([image])
history.to_prompt()  # same error
```
The same happens with `AudioContent` and `BinaryContent`. With `data_format="base64"` all of these work and round-trip.

**Expected behavior**
Content built from bytes serializes without the caller having to know about `data_format`. `DataUri`'s docstring already says to "make sure to set the data_format to base64 so that it can be decoded properly", but the content classes don't do that for bytes input. RFC 2397 also requires non-base64 data in a data URI to be percent-encoded, so raw bytes after `;,` aren't a valid data URI either.

A possible fix: when `DataUri` gets `data_bytes` or `data_array` and no `data_format`, default to `base64`. Strings passed as `data_str` (and URIs parsed by `from_data_uri`) would keep their current text behavior.

**Platform**
 - Language: Python
 - Source: `main` (pip install from `python/` on main), also reproduced on the branches of #14825 and #14832
 - AI model: n/a
 - IDE: n/a
 - OS: Linux (Docker, python:3.12)

**Additional context**
Found while testing #14825 / #14832 (audio and binary tags in `TAG_CONTENT_MAP`). Those PRs are fine; their tests use text-like bytes such as `b"test_binary"`, which decode as UTF-8, so they don't hit this. I can open a PR for the fix above.


---

## 🎯 Maintainer Triage & Resolution Checklist

- [ ] **1. Reproduce**: Write a minimal failing test case or reproduction script.
- [ ] **2. Pinpoint Root Cause**: Trace the bug to the specific module/function.
- [ ] **3. Implement Minimal Fix**: Keep the diff concise and strictly adhere to repo style.
- [ ] **4. Verify Tests**: Run repository unit/integration test suite locally.
- [ ] **5. Commit with Clean Message**: E.g. `fix: resolve python: bug: binarycontent/imagecontent/audiocontent from raw bytes raise unicodedecodeerror on data_uri and to_prompt (#14842)`
- [ ] **6. Push & Open PR**:
  ```bash
  git push -u origin fix/issue-14842
  gh pr create --repo microsoft/semantic-kernel --title "fix: Python: Bug: BinaryContent/ImageContent/AudioContent from raw bytes raise UnicodeDecodeError on data_uri and to_prompt (#14842)" --body "Closes #14842"
  ```
