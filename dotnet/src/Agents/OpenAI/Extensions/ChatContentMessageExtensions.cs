// Copyright (c) Microsoft. All rights reserved.
using System;
using System.Collections.Generic;
using System.Linq;
using Microsoft.SemanticKernel.ChatCompletion;
using OpenAI.Responses;

namespace Microsoft.SemanticKernel.Agents.OpenAI;

/// <summary>
/// Convenience extensions for converting <see cref="ChatMessageContent"/>.
/// </summary>
public static class ChatContentMessageExtensions
{
    /// <summary>
    /// Converts a <see cref="ChatMessageContent"/> instance to a <see cref="ResponseItem"/>.
    /// </summary>
    /// <param name="message">The chat message content to convert.</param>
    /// <returns>A <see cref="ResponseItem"/> instance.</returns>
    public static ResponseItem ToResponseItem(this ChatMessageContent message)
    {
        IEnumerable<ResponseContentPart> contentParts = message.Items.Select(item => item.ToResponseContentPart());
        return CreateMessageItem(message.Role, contentParts);
    }

    /// <summary>
    /// Converts a <see cref="ChatMessageContent"/> instance to the <see cref="ResponseItem"/> instances that represent it.
    /// </summary>
    /// <remarks>
    /// Function calls and function results are standalone response items in the OpenAI Responses API,
    /// while the remaining content is grouped into a message item.
    /// </remarks>
    /// <param name="message">The chat message content to convert.</param>
    /// <returns>The <see cref="ResponseItem"/> instances, in the order defined by the message content items.</returns>
    internal static IReadOnlyList<ResponseItem> ToResponseItems(this ChatMessageContent message)
    {
        List<ResponseItem> responseItems = [];
        List<ResponseContentPart> contentParts = [];

        foreach (KernelContent item in message.Items)
        {
            switch (item)
            {
                case FunctionCallContent functionCallContent:
                    AddMessageItem(message.Role, contentParts, responseItems);
                    responseItems.Add(functionCallContent.ToResponseItem());
                    break;

                case FunctionResultContent functionResultContent:
                    AddMessageItem(message.Role, contentParts, responseItems);
                    responseItems.Add(functionResultContent.ToResponseItem());
                    break;

                default:
                    contentParts.Add(item.ToResponseContentPart());
                    break;
            }
        }

        AddMessageItem(message.Role, contentParts, responseItems);

        return responseItems;
    }

    private static void AddMessageItem(AuthorRole role, List<ResponseContentPart> contentParts, List<ResponseItem> responseItems)
    {
        if (contentParts.Count == 0)
        {
            return;
        }

        responseItems.Add(CreateMessageItem(role, contentParts));

        contentParts.Clear();
    }

    private static MessageResponseItem CreateMessageItem(AuthorRole role, IEnumerable<ResponseContentPart> contentParts) =>
        role.Label.ToUpperInvariant() switch
        {
            "SYSTEM" => ResponseItem.CreateSystemMessageItem(contentParts),
            "USER" => ResponseItem.CreateUserMessageItem(contentParts),
            "DEVELOPER" => ResponseItem.CreateDeveloperMessageItem(contentParts),
            "ASSISTANT" => ResponseItem.CreateAssistantMessageItem(contentParts),
            _ => throw new NotSupportedException($"Unsupported role {role.Label}. Only system, user, developer or assistant roles are allowed."),
        };
}
