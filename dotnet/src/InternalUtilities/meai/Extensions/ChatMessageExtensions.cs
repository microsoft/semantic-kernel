// Copyright (c) Microsoft. All rights reserved.

using System;
using System.Collections.Generic;
using System.Diagnostics.CodeAnalysis;
using System.Linq;
using Microsoft.SemanticKernel;
using Microsoft.SemanticKernel.ChatCompletion;

namespace Microsoft.Extensions.AI;

[ExcludeFromCodeCoverage]
internal static class ChatMessageExtensions
{
    /// <summary>Converts a <see cref="ChatMessage"/> to a <see cref="ChatMessageContent"/>.</summary>
    internal static ChatMessageContent ToChatMessageContent(
        this ChatMessage message,
        Microsoft.Extensions.AI.ChatResponse? response = null,
        ChatOptions? chatOptions = null,
        Kernel? kernel = null)
    {
        ChatMessageContent result = new()
        {
            ModelId = response?.ModelId,
            AuthorName = message.AuthorName,
            InnerContent = response?.RawRepresentation ?? message.RawRepresentation,
            Metadata = new AdditionalPropertiesDictionary(message.AdditionalProperties ?? []) { ["Usage"] = response?.Usage },
            Role = new AuthorRole(message.Role.Value),
        };

        foreach (AIContent content in message.Contents)
        {
#pragma warning disable SKEXP0001 // Type is for evaluation purposes only and is subject to change or removal in future updates. Suppress this diagnostic to proceed.
            KernelContent? resultContent = content switch
            {
                Microsoft.Extensions.AI.TextContent tc => new Microsoft.SemanticKernel.TextContent(tc.Text),
                Microsoft.Extensions.AI.DataContent dc when dc.HasTopLevelMediaType("image") => new Microsoft.SemanticKernel.ImageContent(dc.Uri),
                Microsoft.Extensions.AI.UriContent uc when uc.HasTopLevelMediaType("image") => new Microsoft.SemanticKernel.ImageContent(uc.Uri),
                Microsoft.Extensions.AI.DataContent dc when dc.HasTopLevelMediaType("audio") => new Microsoft.SemanticKernel.AudioContent(dc.Uri),
                Microsoft.Extensions.AI.UriContent uc when uc.HasTopLevelMediaType("audio") => new Microsoft.SemanticKernel.AudioContent(uc.Uri),
                Microsoft.Extensions.AI.DataContent dc => new Microsoft.SemanticKernel.BinaryContent(dc.Uri),
                Microsoft.Extensions.AI.UriContent uc => new Microsoft.SemanticKernel.BinaryContent(uc.Uri),
                Microsoft.Extensions.AI.FunctionCallContent fcc => CreateFunctionCallContent(fcc, chatOptions, kernel),
                Microsoft.Extensions.AI.FunctionResultContent frc => CreateFunctionResultContent(frc, GetFunctionCallContent(frc.CallId)?.Name, chatOptions, kernel),
                _ => null
            };
#pragma warning restore SKEXP0001 // Type is for evaluation purposes only and is subject to change or removal in future updates. Suppress this diagnostic to proceed.

            if (resultContent is not null)
            {
                resultContent.Metadata = content.AdditionalProperties;
                resultContent.InnerContent = content.RawRepresentation;
                resultContent.ModelId = response?.ModelId;
                result.Items.Add(resultContent);
            }
        }

        return result;

        Microsoft.Extensions.AI.FunctionCallContent? GetFunctionCallContent(string callId)
            => response?.Messages
                .Select(m => m.Contents
                .FirstOrDefault(c => c is Microsoft.Extensions.AI.FunctionCallContent fcc && fcc.CallId == callId) as Microsoft.Extensions.AI.FunctionCallContent)
                    .FirstOrDefault(fcc => fcc is not null);
    }

    /// <summary>Converts a list of <see cref="ChatMessage"/> to a <see cref="ChatHistory"/>.</summary>
    internal static ChatHistory ToChatHistory(
        this IEnumerable<ChatMessage> chatMessages,
        ChatOptions? chatOptions = null,
        Kernel? kernel = null)
    {
        ChatHistory chatHistory = [];
        foreach (var message in chatMessages)
        {
            chatHistory.Add(message.ToChatMessageContent(chatOptions: chatOptions, kernel: kernel));
        }
        return chatHistory;
    }

    private static Microsoft.SemanticKernel.FunctionCallContent CreateFunctionCallContent(
        Microsoft.Extensions.AI.FunctionCallContent fcc,
        ChatOptions? chatOptions,
        Kernel? kernel)
    {
        (string functionName, string? pluginName) = ResolveFunctionName(fcc.Name, chatOptions, kernel);

        return new Microsoft.SemanticKernel.FunctionCallContent(
            functionName: functionName,
            pluginName: pluginName,
            id: fcc.CallId,
            arguments: fcc.Arguments is not null ? new(fcc.Arguments) : null);
    }

    private static Microsoft.SemanticKernel.FunctionResultContent CreateFunctionResultContent(
        Microsoft.Extensions.AI.FunctionResultContent frc,
        string? rawFunctionName,
        ChatOptions? chatOptions,
        Kernel? kernel)
    {
        string? functionName = null;
        string? pluginName = null;

        if (rawFunctionName is not null)
        {
            (functionName, pluginName) = ResolveFunctionName(rawFunctionName, chatOptions, kernel);
        }

        return new Microsoft.SemanticKernel.FunctionResultContent(
            functionName: functionName,
            pluginName: pluginName,
            callId: frc.CallId,
            result: frc.Result);
    }

    private static (string FunctionName, string? PluginName) ResolveFunctionName(
        string name,
        ChatOptions? chatOptions,
        Kernel? kernel)
    {
        if (string.IsNullOrEmpty(name))
        {
            return (name, null);
        }

        if (chatOptions?.Tools is { Count: > 0 } tools)
        {
            foreach (AITool tool in tools)
            {
                if (tool is FullyQualifiedAIFunction fqFunction)
                {
                    if (MatchesFullyQualifiedName(fqFunction, name))
                    {
                        return (fqFunction.Metadata.Name, string.IsNullOrWhiteSpace(fqFunction.Metadata.PluginName) ? null : fqFunction.Metadata.PluginName);
                    }
                }
                else if (tool is AIFunction aiFunction && string.Equals(aiFunction.Name, name, StringComparison.OrdinalIgnoreCase))
                {
                    return (name, null);
                }
            }
        }

        if (kernel is not null)
        {
            foreach (KernelPlugin plugin in kernel.Plugins)
            {
                foreach (KernelFunction function in plugin)
                {
                    if (MatchesFullyQualifiedName(function, name))
                    {
                        return (function.Metadata.Name, string.IsNullOrWhiteSpace(function.Metadata.PluginName) ? null : function.Metadata.PluginName);
                    }
                }
            }
        }

        return (name, null);
    }

    private static bool MatchesFullyQualifiedName(FullyQualifiedAIFunction function, string name)
    {
        string functionName = function.Metadata.Name;
        string? pluginName = function.Metadata.PluginName;

        if (string.IsNullOrWhiteSpace(pluginName))
        {
            return string.Equals(functionName, name, StringComparison.OrdinalIgnoreCase);
        }

        return name.Length == pluginName.Length + 1 + functionName.Length
            && name[pluginName.Length] == '_'
            && string.Compare(name, 0, pluginName, 0, pluginName.Length, StringComparison.OrdinalIgnoreCase) == 0
            && string.Compare(name, pluginName.Length + 1, functionName, 0, functionName.Length, StringComparison.OrdinalIgnoreCase) == 0;
    }
}
