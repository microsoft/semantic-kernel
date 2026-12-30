// Copyright (c) Microsoft. All rights reserved.

using System;
using System.Text.Json;
using Microsoft.SemanticKernel.Agents.OpenAI.Internal;
using OpenAI.Responses;

namespace Microsoft.SemanticKernel.Agents.OpenAI;

/// <summary>
/// Extension methods for <see cref="KernelContent"/>.
/// </summary>
internal static class KernelContentExtensions
{
    internal static ResponseContentPart ToResponseContentPart(this KernelContent content)
    {
        return content switch
        {
            TextContent textContent => textContent.ToResponseContentPart(),
            ImageContent imageContent => imageContent.ToResponseContentPart(),
            BinaryContent binaryContent => binaryContent.ToResponseContentPart(),
            FileReferenceContent fileReferenceContent => fileReferenceContent.ToResponseContentPart(),
            _ => throw new NotSupportedException($"Unsupported content type {content.GetType().Name}. Cannot convert to {nameof(ResponseContentPart)}.")
        };
    }

    internal static ResponseContentPart ToResponseContentPart(this TextContent content)
    {
        return ResponseContentPart.CreateInputTextPart(content.Text);
    }

    internal static ResponseContentPart ToResponseContentPart(this ImageContent content)
    {
        if (content.Uri is not null)
        {
            return ResponseContentPart.CreateInputImagePart(content.Uri);
        }

        if (content.Data is not null)
        {
            var dataUri = new Uri($"data:{content.MimeType};base64,{Convert.ToBase64String(content.Data.Value.ToArray())}");
            return ResponseContentPart.CreateInputImagePart(dataUri);
        }

        throw new NotSupportedException("ImageContent cannot be converted to ResponseContentPart. Only ImageContent with a uri or binary data is supported.");
    }

    internal static ResponseContentPart ToResponseContentPart(this BinaryContent content)
    {
        return content.Data is not null
            ? ResponseContentPart.CreateInputFilePart(new BinaryData(content.Data), content.MimeType, Guid.NewGuid().ToString())
            : throw new NotSupportedException("AudioContent cannot be converted to ResponseContentPart. Only AudioContent with binary data is supported.");
    }

    internal static ResponseContentPart ToResponseContentPart(this FileReferenceContent content)
    {
        return content.FileId is not null
            ? ResponseContentPart.CreateInputFilePart(content.FileId)
            : throw new NotSupportedException("FileReferenceContent cannot be converted to ResponseContentPart. Only FileReferenceContent with a file id is supported.");
    }

    internal static ResponseItem ToResponseItem(this FunctionCallContent content)
    {
        if (string.IsNullOrEmpty(content.Id))
        {
            throw new NotSupportedException("FunctionCallContent cannot be converted to ResponseItem. Only FunctionCallContent with a function call id is supported.");
        }

        string functionName = FunctionName.ToFullyQualifiedName(content.FunctionName, content.PluginName);
        string functionArguments = content.Arguments is not null ? JsonSerializer.Serialize(content.Arguments) : "{}";

        return ResponseItem.CreateFunctionCallItem(content.Id, functionName, BinaryData.FromString(functionArguments));
    }

    internal static ResponseItem ToResponseItem(this FunctionResultContent content)
    {
        if (string.IsNullOrEmpty(content.CallId))
        {
            throw new NotSupportedException("FunctionResultContent cannot be converted to ResponseItem. Only FunctionResultContent with a function call id is supported.");
        }

        return ResponseItem.CreateFunctionCallOutputItem(content.CallId, ResponseThreadActions.GetFunctionResultAsString(content.Result));
    }
}
