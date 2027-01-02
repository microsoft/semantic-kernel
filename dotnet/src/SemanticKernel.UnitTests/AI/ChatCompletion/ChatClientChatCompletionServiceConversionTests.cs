// Copyright (c) Microsoft. All rights reserved.

using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;
using Microsoft.Extensions.AI;
using Microsoft.SemanticKernel;
using Microsoft.SemanticKernel.ChatCompletion;
using Xunit;

namespace SemanticKernel.UnitTests.AI.ChatCompletion;

/// <summary>
/// Unit tests for ChatClientChatCompletionService conversion logic.
/// Tests verify that metadata and usage content are properly preserved when converting
/// from IChatClient abstractions to Semantic Kernel types.
/// </summary>
public sealed class ChatClientChatCompletionServiceConversionTests
{
    [Fact]
    public async Task GetChatMessageContentsAsyncWithUsageDetailsPreservesUsageInMetadata()
    {
        // Arrange
        using var chatClient = new TestChatClient
        {
            CompleteAsyncDelegate = (messages, options, cancellationToken) =>
            {
                return Task.FromResult(new ChatResponse([new ChatMessage(ChatRole.Assistant, "Test response")])
                {
                    Usage = new UsageDetails { InputTokenCount = 10, OutputTokenCount = 20, TotalTokenCount = 30 },
                    ModelId = "test-model",
                    RawRepresentation = "raw-response"
                });
            }
        };

        var service = chatClient.AsChatCompletionService();
        var chatHistory = new ChatHistory();
        chatHistory.AddUserMessage("Test message");

        // Act
        var result = await service.GetChatMessageContentsAsync(chatHistory);

        // Assert
        Assert.Single(result);
        var message = result[0];
        Assert.NotNull(message.Metadata);
        Assert.True(message.Metadata.ContainsKey("Usage"));
        var usageDetails = Assert.IsType<UsageDetails>(message.Metadata["Usage"]);
        Assert.Equal(10, usageDetails.InputTokenCount);
        Assert.Equal(20, usageDetails.OutputTokenCount);
        Assert.Equal(30, usageDetails.TotalTokenCount);
        Assert.Equal("test-model", message.ModelId);
        Assert.Equal("raw-response", message.InnerContent);
    }

    [Fact]
    public async Task GetChatMessageContentsAsyncWithoutUsageHasNullUsageInMetadata()
    {
        // Arrange
        using var chatClient = new TestChatClient
        {
            CompleteAsyncDelegate = (messages, options, cancellationToken) =>
            {
                return Task.FromResult(new ChatResponse([new ChatMessage(ChatRole.Assistant, "Test response")])
                {
                    Usage = null,
                    ModelId = "test-model"
                });
            }
        };

        var service = chatClient.AsChatCompletionService();
        var chatHistory = new ChatHistory();
        chatHistory.AddUserMessage("Test message");

        // Act
        var result = await service.GetChatMessageContentsAsync(chatHistory);

        // Assert
        Assert.Single(result);
        var message = result[0];
        Assert.NotNull(message.Metadata);
        Assert.True(message.Metadata.ContainsKey("Usage"));
        Assert.Null(message.Metadata["Usage"]);
    }

    [Fact]
    public async Task GetStreamingChatMessageContentsAsyncWithUsageContentPreservesUsageInMetadata()
    {
        // Arrange
        var expectedUsage = new UsageContent(new UsageDetails { InputTokenCount = 5, OutputTokenCount = 10, TotalTokenCount = 15 });
        using var chatClient = new TestChatClient
        {
            CompleteStreamingAsyncDelegate = (messages, options, cancellationToken) =>
            {
                return new[]
                {
                    new ChatResponseUpdate(ChatRole.Assistant, "Hello"),
                    new ChatResponseUpdate(ChatRole.Assistant, " World") { Contents = [expectedUsage] },
                    new ChatResponseUpdate(ChatRole.Assistant, "!") { ModelId = "test-model" }
                }.ToAsyncEnumerable();
            }
        };

        var service = chatClient.AsChatCompletionService();
        var chatHistory = new ChatHistory();
        chatHistory.AddUserMessage("Test message");

        // Act
        var results = new List<StreamingChatMessageContent>();
        await foreach (var update in service.GetStreamingChatMessageContentsAsync(chatHistory))
        {
            results.Add(update);
        }

        // Assert
        Assert.Equal(3, results.Count);

        // Check the update with usage content
        var usageUpdate = results[1];
        Assert.NotNull(usageUpdate.Metadata);
        Assert.True(usageUpdate.Metadata.ContainsKey("Usage"));
        Assert.Equal(expectedUsage, usageUpdate.Metadata["Usage"]);

        // Check model ID is preserved
        var modelUpdate = results[2];
        Assert.Equal("test-model", modelUpdate.ModelId);
    }

    [Fact]
    public async Task GetStreamingChatMessageContentsAsyncWithInnerContentPreservesInnerContent()
    {
        // Arrange
        using var chatClient = new TestChatClient
        {
            CompleteStreamingAsyncDelegate = (messages, options, cancellationToken) =>
            {
                return new[]
                {
                    new ChatResponseUpdate(ChatRole.Assistant, "Test")
                    {
                        RawRepresentation = "raw-stream-data",
                        ModelId = "test-model"
                    }
                }.ToAsyncEnumerable();
            }
        };

        var service = chatClient.AsChatCompletionService();
        var chatHistory = new ChatHistory();
        chatHistory.AddUserMessage("Test message");

        // Act
        var results = new List<StreamingChatMessageContent>();
        await foreach (var update in service.GetStreamingChatMessageContentsAsync(chatHistory))
        {
            results.Add(update);
        }

        // Assert
        Assert.Single(results);
        var message = results[0];
        Assert.Equal("raw-stream-data", message.InnerContent);
        Assert.Equal("test-model", message.ModelId);
    }

    [Fact]
    public async Task GetChatMessageContentsAsyncWithAdditionalPropertiesPreservesMetadata()
    {
        // Arrange
        var additionalProps = new AdditionalPropertiesDictionary
        {
            ["custom-key"] = "custom-value",
            ["another-key"] = 42
        };

        using var chatClient = new TestChatClient
        {
            CompleteAsyncDelegate = (messages, options, cancellationToken) =>
            {
                var message = new ChatMessage(ChatRole.Assistant, "Test response")
                {
                    AdditionalProperties = additionalProps
                };
                return Task.FromResult(new ChatResponse([message])
                {
                    Usage = new UsageDetails { InputTokenCount = 5, OutputTokenCount = 15, TotalTokenCount = 20 }
                });
            }
        };

        var service = chatClient.AsChatCompletionService();
        var chatHistory = new ChatHistory();
        chatHistory.AddUserMessage("Test message");

        // Act
        var result = await service.GetChatMessageContentsAsync(chatHistory);

        // Assert
        Assert.Single(result);
        var message = result[0];
        Assert.NotNull(message.Metadata);
        Assert.True(message.Metadata.ContainsKey("Usage"));
        var usageDetails = Assert.IsType<UsageDetails>(message.Metadata["Usage"]);
        Assert.Equal(5, usageDetails.InputTokenCount);
        Assert.Equal(15, usageDetails.OutputTokenCount);
        Assert.Equal(20, usageDetails.TotalTokenCount);
        Assert.True(message.Metadata.ContainsKey("custom-key"));
        Assert.Equal("custom-value", message.Metadata["custom-key"]);
        Assert.True(message.Metadata.ContainsKey("another-key"));
        Assert.Equal(42, message.Metadata["another-key"]);
    }

    [Fact]
    public async Task GetStreamingChatMessageContentsAsyncWithAdditionalPropertiesPreservesMetadata()
    {
        // Arrange
        var additionalProps = new AdditionalPropertiesDictionary
        {
            ["custom-key"] = "custom-value",
            ["stream-id"] = "stream-123"
        };

        using var chatClient = new TestChatClient
        {
            CompleteStreamingAsyncDelegate = (messages, options, cancellationToken) =>
            {
                return new[]
                {
                    new ChatResponseUpdate(ChatRole.Assistant, "Test")
                    {
                        AdditionalProperties = additionalProps,
                        RawRepresentation = "raw-stream-data"
                    }
                }.ToAsyncEnumerable();
            }
        };

        var service = chatClient.AsChatCompletionService();
        var chatHistory = new ChatHistory();
        chatHistory.AddUserMessage("Test message");

        // Act
        var results = new List<StreamingChatMessageContent>();
        await foreach (var update in service.GetStreamingChatMessageContentsAsync(chatHistory))
        {
            results.Add(update);
        }

        // Assert
        Assert.Single(results);
        var message = results[0];
        Assert.NotNull(message.Metadata);
        Assert.True(message.Metadata.ContainsKey("custom-key"));
        Assert.Equal("custom-value", message.Metadata["custom-key"]);
        Assert.True(message.Metadata.ContainsKey("stream-id"));
        Assert.Equal("stream-123", message.Metadata["stream-id"]);
        Assert.Equal("raw-stream-data", message.InnerContent);
    }

    [Fact]
    public async Task GetChatMessageContentsAsyncWithFunctionCallContentPreservesInnerContentAndMetadata()
    {
        // Arrange
        var functionCall = new Microsoft.Extensions.AI.FunctionCallContent("call-456", "WeatherFunction",
            new Dictionary<string, object?> { ["location"] = "Seattle", ["units"] = "metric" })
        {
            RawRepresentation = "function-call-raw"
        };

        using var chatClient = new TestChatClient
        {
            CompleteAsyncDelegate = (messages, options, cancellationToken) =>
            {
                var message = new ChatMessage(ChatRole.Assistant, [functionCall])
                {
                    RawRepresentation = "message-raw-content"
                };
                return Task.FromResult(new ChatResponse([message])
                {
                    Usage = new UsageDetails { InputTokenCount = 15, OutputTokenCount = 25, TotalTokenCount = 40 },
                    ModelId = "function-model",
                    RawRepresentation = "response-raw"
                });
            }
        };

        var service = chatClient.AsChatCompletionService();
        var chatHistory = new ChatHistory();
        chatHistory.AddUserMessage("What's the weather?");

        // Act
        var result = await service.GetChatMessageContentsAsync(chatHistory);

        // Assert
        Assert.Single(result);
        var message = result[0];
        Assert.Equal("response-raw", message.InnerContent);
        Assert.Equal("function-model", message.ModelId);
        Assert.NotNull(message.Metadata);
        Assert.True(message.Metadata.ContainsKey("Usage"));
        var usageDetails = Assert.IsType<UsageDetails>(message.Metadata["Usage"]);
        Assert.Equal(15, usageDetails.InputTokenCount);
        Assert.Equal(25, usageDetails.OutputTokenCount);
        Assert.Equal(40, usageDetails.TotalTokenCount);

        Assert.Single(message.Items);
        var functionCallContent = Assert.IsType<Microsoft.SemanticKernel.FunctionCallContent>(message.Items[0]);
        Assert.Equal("call-456", functionCallContent.Id);
        Assert.Equal("WeatherFunction", functionCallContent.FunctionName);
        Assert.Equal("function-call-raw", functionCallContent.InnerContent);
        Assert.Equal("function-model", functionCallContent.ModelId);
    }

    [Fact]
    public async Task GetStreamingChatMessageContentsAsyncWithFunctionCallsPreservesInnerContent()
    {
        // Arrange
        var functionCall = new Microsoft.Extensions.AI.FunctionCallContent("call-123", "TestFunction",
            new Dictionary<string, object?> { ["param"] = "value" })
        {
            RawRepresentation = "function-raw-data"
        };

        using var chatClient = new TestChatClient
        {
            CompleteStreamingAsyncDelegate = (messages, options, cancellationToken) =>
            {
                return new[]
                {
                    new ChatResponseUpdate(ChatRole.Assistant, [functionCall])
                    {
                        ModelId = "test-model",
                        RawRepresentation = "update-raw-data"
                    }
                }.ToAsyncEnumerable();
            }
        };

        var service = chatClient.AsChatCompletionService();
        var chatHistory = new ChatHistory();
        chatHistory.AddUserMessage("Test message");

        // Act
        var results = new List<StreamingChatMessageContent>();
        await foreach (var update in service.GetStreamingChatMessageContentsAsync(chatHistory))
        {
            results.Add(update);
        }

        // Assert
        Assert.Single(results);
        var message = results[0];
        Assert.Equal("update-raw-data", message.InnerContent);
        Assert.Equal("test-model", message.ModelId);
        Assert.Single(message.Items);

        var functionCallItem = Assert.IsType<Microsoft.SemanticKernel.StreamingFunctionCallUpdateContent>(message.Items[0]);
        Assert.Equal("call-123", functionCallItem.CallId);
        Assert.Equal("TestFunction", functionCallItem.Name);
        Assert.Equal("function-raw-data", functionCallItem.InnerContent);
        Assert.Equal("test-model", functionCallItem.ModelId);
    }

    [Fact]
    public async Task GetStreamingChatMessageContentsAsyncWithTextAndUsageContentCreatesCorrectStreamingContent()
    {
        // Arrange
        var expectedUsage = new UsageContent(new UsageDetails { InputTokenCount = 8, OutputTokenCount = 12, TotalTokenCount = 20 });
        var textContent = new Microsoft.Extensions.AI.TextContent("Hello World");

        using var chatClient = new TestChatClient
        {
            CompleteStreamingAsyncDelegate = (messages, options, cancellationToken) =>
            {
                return new[]
                {
                    new ChatResponseUpdate(ChatRole.Assistant, [textContent, expectedUsage])
                    {
                        ModelId = "test-model",
                        RawRepresentation = "combined-content-raw"
                    }
                }.ToAsyncEnumerable();
            }
        };

        var service = chatClient.AsChatCompletionService();
        var chatHistory = new ChatHistory();
        chatHistory.AddUserMessage("Test message");

        // Act
        var results = new List<StreamingChatMessageContent>();
        await foreach (var update in service.GetStreamingChatMessageContentsAsync(chatHistory))
        {
            results.Add(update);
        }

        // Assert
        Assert.Single(results);
        var message = results[0];

        // Should have only text content as streaming item, usage goes to metadata
        Assert.Single(message.Items);

        // Check text content
        var streamingTextContent = Assert.IsType<Microsoft.SemanticKernel.StreamingTextContent>(message.Items[0]);
        Assert.Equal("Hello World", streamingTextContent.Text);
        Assert.Equal("test-model", streamingTextContent.ModelId);

        // Check overall message metadata - usage content should be in metadata
        Assert.NotNull(message.Metadata);
        Assert.True(message.Metadata.ContainsKey("Usage"));
        Assert.Equal(expectedUsage, message.Metadata["Usage"]);
        Assert.Equal("combined-content-raw", message.InnerContent);
        Assert.Equal("test-model", message.ModelId);
    }

    [Fact]
    public async Task GetChatMessageContentsAsyncCallsPrepareChatHistoryToRequestAsync()
    {
        // Arrange
        var originalChatHistory = new ChatHistory();
        originalChatHistory.AddUserMessage("Original message");

        var modifiedChatHistory = new ChatHistory();
        modifiedChatHistory.AddSystemMessage("System message added by PrepareChatHistoryToRequestAsync");
        modifiedChatHistory.AddUserMessage("Original message");

        var testSettings = new TestPromptExecutionSettings(modifiedChatHistory);

        using var chatClient = new TestChatClient
        {
            CompleteAsyncDelegate = (messages, options, cancellationToken) =>
            {
                // Verify that the chat client receives the modified chat history
                Assert.Equal(2, messages.Count());
                Assert.Equal("System message added by PrepareChatHistoryToRequestAsync", messages.First().Text);
                Assert.Equal("Original message", messages.Last().Text);

                return Task.FromResult(new ChatResponse([new ChatMessage(ChatRole.Assistant, "Test response")]));
            }
        };

        var service = chatClient.AsChatCompletionService();

        // Act
        var result = await service.GetChatMessageContentsAsync(originalChatHistory, testSettings);

        // Assert
        Assert.Single(result);
        Assert.True(testSettings.PrepareChatHistoryWasCalled);

        // Verify that the original chat history reference was passed to PrepareChatHistoryToRequestAsync
        Assert.Same(originalChatHistory, testSettings.ReceivedChatHistory);
    }

    [Fact]
    public async Task GetStreamingChatMessageContentsAsyncCallsPrepareChatHistoryToRequestAsync()
    {
        // Arrange
        var originalChatHistory = new ChatHistory();
        originalChatHistory.AddUserMessage("Original message");

        var modifiedChatHistory = new ChatHistory();
        modifiedChatHistory.AddSystemMessage("System message added by PrepareChatHistoryToRequestAsync");
        modifiedChatHistory.AddUserMessage("Original message");

        var testSettings = new TestPromptExecutionSettings(modifiedChatHistory);

        using var chatClient = new TestChatClient
        {
            CompleteStreamingAsyncDelegate = (messages, options, cancellationToken) =>
            {
                // Verify that the chat client receives the modified chat history
                Assert.Equal(2, messages.Count());
                Assert.Equal("System message added by PrepareChatHistoryToRequestAsync", messages.First().Text);
                Assert.Equal("Original message", messages.Last().Text);

                return new[]
                {
                    new ChatResponseUpdate(ChatRole.Assistant, "Test streaming response")
                }.ToAsyncEnumerable();
            }
        };

        var service = chatClient.AsChatCompletionService();

        // Act
        var results = new List<StreamingChatMessageContent>();
        await foreach (var update in service.GetStreamingChatMessageContentsAsync(originalChatHistory, testSettings))
        {
            results.Add(update);
        }

        // Assert
        Assert.Single(results);
        Assert.True(testSettings.PrepareChatHistoryWasCalled);

        // Verify that the original chat history reference was passed to PrepareChatHistoryToRequestAsync
        Assert.Same(originalChatHistory, testSettings.ReceivedChatHistory);
    }

    [Fact]
    public async Task GetChatMessageContentsAsyncWithNullExecutionSettingsDoesNotCallPrepareChatHistory()
    {
        // Arrange
        var chatHistory = new ChatHistory();
        chatHistory.AddUserMessage("Test message");

        using var chatClient = new TestChatClient
        {
            CompleteAsyncDelegate = (messages, options, cancellationToken) =>
            {
                // Verify that the chat client receives the original chat history unchanged
                Assert.Single(messages);
                Assert.Equal("Test message", messages.First().Text);

                return Task.FromResult(new ChatResponse([new ChatMessage(ChatRole.Assistant, "Test response")]));
            }
        };

        var service = chatClient.AsChatCompletionService();

        // Act
        var result = await service.GetChatMessageContentsAsync(chatHistory, executionSettings: null);

        // Assert
        Assert.Single(result);
    }

    [Fact]
    public async Task GetStreamingChatMessageContentsAsyncWithNullExecutionSettingsDoesNotCallPrepareChatHistory()
    {
        // Arrange
        var chatHistory = new ChatHistory();
        chatHistory.AddUserMessage("Test message");

        using var chatClient = new TestChatClient
        {
            CompleteStreamingAsyncDelegate = (messages, options, cancellationToken) =>
            {
                // Verify that the chat client receives the original chat history unchanged
                Assert.Single(messages);
                Assert.Equal("Test message", messages.First().Text);

                return new[]
                {
                    new ChatResponseUpdate(ChatRole.Assistant, "Test streaming response")
                }.ToAsyncEnumerable();
            }
        };

        var service = chatClient.AsChatCompletionService();

        // Act
        var results = new List<StreamingChatMessageContent>();
        await foreach (var update in service.GetStreamingChatMessageContentsAsync(chatHistory, executionSettings: null))
        {
            results.Add(update);
        }

        // Assert
        Assert.Single(results);
    }

    [Fact]
    public async Task GetChatMessageContentsAsyncWithMutatingPrepareChatHistoryPreservesChatHistoryMutations()
    {
        // Arrange
        var originalChatHistory = new ChatHistory();
        originalChatHistory.AddUserMessage("Original message");

        var testSettings = new MutatingTestPromptExecutionSettings();

        using var chatClient = new TestChatClient
        {
            CompleteAsyncDelegate = (messages, options, cancellationToken) =>
            {
                // Verify that the chat client receives the mutated chat history
                Assert.Equal(2, messages.Count());
                Assert.Equal("System message added by mutation", messages.First().Text);
                Assert.Equal("Original message", messages.Last().Text);

                return Task.FromResult(new ChatResponse([new ChatMessage(ChatRole.Assistant, "Test response")]));
            }
        };

        var service = chatClient.AsChatCompletionService();

        // Act
        var result = await service.GetChatMessageContentsAsync(originalChatHistory, testSettings);

        // Assert
        Assert.Single(result);
        Assert.True(testSettings.PrepareChatHistoryWasCalled);

        // Verify that the original chat history was mutated and the mutations are preserved
        Assert.Equal(2, originalChatHistory.Count);
        Assert.Equal("System message added by mutation", originalChatHistory[0].Content);
        Assert.Equal("Original message", originalChatHistory[1].Content);
    }

    [Fact]
    public async Task GetStreamingChatMessageContentsAsyncWithMutatingPrepareChatHistoryPreservesChatHistoryMutations()
    {
        // Arrange
        var originalChatHistory = new ChatHistory();
        originalChatHistory.AddUserMessage("Original message");

        var testSettings = new MutatingTestPromptExecutionSettings();

        using var chatClient = new TestChatClient
        {
            CompleteStreamingAsyncDelegate = (messages, options, cancellationToken) =>
            {
                // Verify that the chat client receives the mutated chat history
                Assert.Equal(2, messages.Count());
                Assert.Equal("System message added by mutation", messages.First().Text);
                Assert.Equal("Original message", messages.Last().Text);

                return new[]
                {
                    new ChatResponseUpdate(ChatRole.Assistant, "Test streaming response")
                }.ToAsyncEnumerable();
            }
        };

        var service = chatClient.AsChatCompletionService();

        // Act
        var results = new List<StreamingChatMessageContent>();
        await foreach (var update in service.GetStreamingChatMessageContentsAsync(originalChatHistory, testSettings))
        {
            results.Add(update);
        }

        // Assert
        Assert.Single(results);
        Assert.True(testSettings.PrepareChatHistoryWasCalled);

        // Verify that the original chat history was mutated and the mutations are preserved
        Assert.Equal(2, originalChatHistory.Count);
        Assert.Equal("System message added by mutation", originalChatHistory[0].Content);
        Assert.Equal("Original message", originalChatHistory[1].Content);
    }

    [Fact]
    public async Task GetChatMessageContentsAsyncWithAutoInvokeFalseResolvesPluginNameAndRoundTrips()
    {
        // Arrange
        var kernel = new Kernel();
        var weatherFunction = KernelFunctionFactory.CreateFromMethod((string location) => $"Sunny in {location}", "GetCurrentWeather");
        kernel.Plugins.Add(KernelPluginFactory.CreateFromFunctions("WeatherPlugin", [weatherFunction]));

        var executionSettings = new PromptExecutionSettings
        {
            FunctionChoiceBehavior = FunctionChoiceBehavior.Auto(autoInvoke: false)
        };

        int callCount = 0;
        string? secondTurnFunctionCallName = null;

        using var chatClient = new TestChatClient
        {
            CompleteAsyncDelegate = (messages, options, cancellationToken) =>
            {
                callCount++;
                if (callCount == 1)
                {
                    var functionCall = new Microsoft.Extensions.AI.FunctionCallContent(
                        "call-1",
                        "WeatherPlugin_GetCurrentWeather",
                        new Dictionary<string, object?> { ["location"] = "Seattle" });
                    return Task.FromResult(new ChatResponse([new ChatMessage(ChatRole.Assistant, [functionCall])]));
                }

                var sentFunctionCall = messages.SelectMany(m => m.Contents).OfType<Microsoft.Extensions.AI.FunctionCallContent>().Single();
                secondTurnFunctionCallName = sentFunctionCall.Name;
                return Task.FromResult(new ChatResponse([new ChatMessage(ChatRole.Assistant, "It is sunny in Seattle.")]));
            }
        };

        using var invokingClient = chatClient.AsBuilder().UseKernelFunctionInvocation().Build();
        var service = invokingClient.AsChatCompletionService();
        var chatHistory = new ChatHistory();
        chatHistory.AddUserMessage("What is the weather in Seattle?");

        // Act - Turn 1
        var firstTurnResult = await service.GetChatMessageContentsAsync(chatHistory, executionSettings, kernel);
        var assistantMessage = Assert.Single(firstTurnResult);
        chatHistory.Add(assistantMessage);

        var functionCallContent = Assert.Single(Microsoft.SemanticKernel.FunctionCallContent.GetFunctionCalls(assistantMessage));
        var functionResultContent = await functionCallContent.InvokeAsync(kernel);
        chatHistory.Add(functionResultContent.ToChatMessage());

        // Act - Turn 2
        var secondTurnResult = await service.GetChatMessageContentsAsync(chatHistory, executionSettings, kernel);

        // Assert
        Assert.Equal("WeatherPlugin", functionCallContent.PluginName);
        Assert.Equal("GetCurrentWeather", functionCallContent.FunctionName);
        Assert.Equal("Sunny in Seattle", functionResultContent.Result);
        Assert.Equal("WeatherPlugin", functionResultContent.PluginName);
        Assert.Equal("GetCurrentWeather", functionResultContent.FunctionName);
        Assert.Equal("WeatherPlugin_GetCurrentWeather", secondTurnFunctionCallName);
        Assert.Equal("It is sunny in Seattle.", Assert.Single(secondTurnResult).Content);
    }

    [Fact]
    public async Task GetChatMessageContentsAsyncWithAutoInvokeTrueResolvesPluginNameInHistoryAndFilter()
    {
        // Arrange
        var kernel = new Kernel();
        var weatherFunction = KernelFunctionFactory.CreateFromMethod((string location) => $"Sunny in {location}", "GetCurrentWeather");
        kernel.Plugins.Add(KernelPluginFactory.CreateFromFunctions("WeatherPlugin", [weatherFunction]));

        string? filterMessagePluginName = null;
        string? filterMessageFunctionName = null;
        string? filterHistoryPluginName = null;
        string? filterHistoryFunctionName = null;

        kernel.AutoFunctionInvocationFilters.Add(new TestAutoFunctionInvocationFilter(async (context, next) =>
        {
            var messageCall = context.ChatMessageContent.Items.OfType<Microsoft.SemanticKernel.FunctionCallContent>().Single();
            filterMessagePluginName = messageCall.PluginName;
            filterMessageFunctionName = messageCall.FunctionName;

            var historyCall = context.ChatHistory.Last().Items.OfType<Microsoft.SemanticKernel.FunctionCallContent>().Single();
            filterHistoryPluginName = historyCall.PluginName;
            filterHistoryFunctionName = historyCall.FunctionName;

            await next(context);
        }));

        var executionSettings = new PromptExecutionSettings
        {
            FunctionChoiceBehavior = FunctionChoiceBehavior.Auto(autoInvoke: true)
        };

        int callCount = 0;

        using var chatClient = new TestChatClient
        {
            CompleteAsyncDelegate = (messages, options, cancellationToken) =>
            {
                callCount++;
                if (callCount == 1)
                {
                    var functionCall = new Microsoft.Extensions.AI.FunctionCallContent(
                        "call-1",
                        "WeatherPlugin_GetCurrentWeather",
                        new Dictionary<string, object?> { ["location"] = "Seattle" });
                    return Task.FromResult(new ChatResponse([new ChatMessage(ChatRole.Assistant, [functionCall])]));
                }

                return Task.FromResult(new ChatResponse([new ChatMessage(ChatRole.Assistant, "It is sunny in Seattle.")]));
            }
        };

        using var invokingClient = chatClient.AsBuilder().UseKernelFunctionInvocation().Build();
        var service = invokingClient.AsChatCompletionService();
        var chatHistory = new ChatHistory();
        chatHistory.AddUserMessage("What is the weather in Seattle?");

        // Act
        var result = await service.GetChatMessageContentsAsync(chatHistory, executionSettings, kernel);

        // Assert
        Assert.Equal("It is sunny in Seattle.", Assert.Single(result).Content);
        Assert.Equal("WeatherPlugin", filterMessagePluginName);
        Assert.Equal("GetCurrentWeather", filterMessageFunctionName);
        Assert.Equal("WeatherPlugin", filterHistoryPluginName);
        Assert.Equal("GetCurrentWeather", filterHistoryFunctionName);

        Assert.Equal(3, chatHistory.Count);
        var assistantCall = Assert.IsType<Microsoft.SemanticKernel.FunctionCallContent>(Assert.Single(chatHistory[1].Items));
        Assert.Equal("WeatherPlugin", assistantCall.PluginName);
        Assert.Equal("GetCurrentWeather", assistantCall.FunctionName);
        Assert.Equal("call-1", assistantCall.Id);

        var toolResult = Assert.IsType<Microsoft.SemanticKernel.FunctionResultContent>(Assert.Single(chatHistory[2].Items));
        Assert.Equal("WeatherPlugin", toolResult.PluginName);
        Assert.Equal("GetCurrentWeather", toolResult.FunctionName);
        Assert.Equal("call-1", toolResult.CallId);
        Assert.Equal("Sunny in Seattle", toolResult.Result?.ToString());
    }

    [Fact]
    public async Task GetStreamingChatMessageContentsAsyncWithFunctionCallResolvesPluginNameInChatHistory()
    {
        // Arrange
        var kernel = new Kernel();
        var weatherFunction = KernelFunctionFactory.CreateFromMethod((string location) => $"Sunny in {location}", "GetCurrentWeather");
        kernel.Plugins.Add(KernelPluginFactory.CreateFromFunctions("WeatherPlugin", [weatherFunction]));

        var executionSettings = new PromptExecutionSettings
        {
            FunctionChoiceBehavior = FunctionChoiceBehavior.Auto(autoInvoke: false)
        };

        var functionCall = new Microsoft.Extensions.AI.FunctionCallContent(
            "call-1",
            "WeatherPlugin_GetCurrentWeather",
            new Dictionary<string, object?> { ["location"] = "Seattle" });

        using var chatClient = new TestChatClient
        {
            CompleteStreamingAsyncDelegate = (messages, options, cancellationToken) =>
            {
                return new[]
                {
                    new ChatResponseUpdate(ChatRole.Assistant, [functionCall])
                }.ToAsyncEnumerable();
            }
        };

        var service = chatClient.AsChatCompletionService();
        var chatHistory = new ChatHistory();
        chatHistory.AddUserMessage("What is the weather in Seattle?");

        // Act
        var results = new List<StreamingChatMessageContent>();
        await foreach (var update in service.GetStreamingChatMessageContentsAsync(chatHistory, executionSettings, kernel))
        {
            results.Add(update);
        }

        // Assert
        Assert.Single(results);
        Assert.Equal(2, chatHistory.Count);
        var historyCall = Assert.IsType<Microsoft.SemanticKernel.FunctionCallContent>(Assert.Single(chatHistory[1].Items));
        Assert.Equal("WeatherPlugin", historyCall.PluginName);
        Assert.Equal("GetCurrentWeather", historyCall.FunctionName);
        Assert.Equal("call-1", historyCall.Id);

        var functionResult = await historyCall.InvokeAsync(kernel);
        Assert.Equal("Sunny in Seattle", functionResult.Result);
    }

    [Fact]
    public async Task GetChatMessageContentsAsyncWithUnderscoredPluginAndFunctionNameResolvesAndInvokes()
    {
        // Arrange
        var kernel = new Kernel();
        var timeFunction = KernelFunctionFactory.CreateFromMethod(() => "12:00", "get_time");
        kernel.Plugins.Add(KernelPluginFactory.CreateFromFunctions("my_plugin", [timeFunction]));

        var executionSettings = new PromptExecutionSettings
        {
            FunctionChoiceBehavior = FunctionChoiceBehavior.Auto(autoInvoke: false)
        };

        using var chatClient = new TestChatClient
        {
            CompleteAsyncDelegate = (messages, options, cancellationToken) =>
            {
                var functionCall = new Microsoft.Extensions.AI.FunctionCallContent("call-1", "my_plugin_get_time");
                return Task.FromResult(new ChatResponse([new ChatMessage(ChatRole.Assistant, [functionCall])]));
            }
        };

        var service = chatClient.AsChatCompletionService();
        var chatHistory = new ChatHistory();
        chatHistory.AddUserMessage("What time is it?");

        // Act
        var result = await service.GetChatMessageContentsAsync(chatHistory, executionSettings, kernel);
        var functionCall = Assert.IsType<Microsoft.SemanticKernel.FunctionCallContent>(Assert.Single(Assert.Single(result).Items));
        var functionResult = await functionCall.InvokeAsync(kernel);

        // Assert
        Assert.Equal("my_plugin", functionCall.PluginName);
        Assert.Equal("get_time", functionCall.FunctionName);
        Assert.Equal("12:00", functionResult.Result);
    }

    [Fact]
    public async Task GetChatMessageContentsAsyncWithStandaloneSnakeCaseFunctionWithoutKernelKeepsNullPluginName()
    {
        // Arrange
        var standaloneFunction = KernelFunctionFactory.CreateFromMethod(() => "Sunny", "get_current_weather");
        var executionSettings = new PromptExecutionSettings
        {
            FunctionChoiceBehavior = FunctionChoiceBehavior.Auto(functions: [standaloneFunction], autoInvoke: false)
        };

        using var chatClient = new TestChatClient
        {
            CompleteAsyncDelegate = (messages, options, cancellationToken) =>
            {
                var functionCall = new Microsoft.Extensions.AI.FunctionCallContent("call-1", "get_current_weather");
                return Task.FromResult(new ChatResponse([new ChatMessage(ChatRole.Assistant, [functionCall])]));
            }
        };

        var service = chatClient.AsChatCompletionService();
        var chatHistory = new ChatHistory();
        chatHistory.AddUserMessage("What is the weather?");

        // Act
        var result = await service.GetChatMessageContentsAsync(chatHistory, executionSettings, kernel: null);

        // Assert
        var functionCall = Assert.IsType<Microsoft.SemanticKernel.FunctionCallContent>(Assert.Single(Assert.Single(result).Items));
        Assert.Null(functionCall.PluginName);
        Assert.Equal("get_current_weather", functionCall.FunctionName);
    }

    /// <summary>
    /// Test implementation of IAutoFunctionInvocationFilter for unit testing.
    /// </summary>
    private sealed class TestAutoFunctionInvocationFilter : IAutoFunctionInvocationFilter
    {
        private readonly Func<AutoFunctionInvocationContext, Func<AutoFunctionInvocationContext, Task>, Task> _onAutoFunctionInvocation;

        public TestAutoFunctionInvocationFilter(Func<AutoFunctionInvocationContext, Func<AutoFunctionInvocationContext, Task>, Task> onAutoFunctionInvocation)
        {
            this._onAutoFunctionInvocation = onAutoFunctionInvocation;
        }

        public Task OnAutoFunctionInvocationAsync(AutoFunctionInvocationContext context, Func<AutoFunctionInvocationContext, Task> next)
        {
            return this._onAutoFunctionInvocation(context, next);
        }
    }

    /// <summary>
    /// Test implementation of PromptExecutionSettings that overrides PrepareChatHistoryToRequestAsync.
    /// </summary>
    private sealed class TestPromptExecutionSettings : PromptExecutionSettings
    {
        private readonly ChatHistory _modifiedChatHistory;

        public bool PrepareChatHistoryWasCalled { get; private set; }
        public ChatHistory? ReceivedChatHistory { get; private set; }

        public TestPromptExecutionSettings(ChatHistory modifiedChatHistory)
        {
            this._modifiedChatHistory = modifiedChatHistory;
        }

        protected override ChatHistory PrepareChatHistoryForRequest(ChatHistory chatHistory)
        {
            this.PrepareChatHistoryWasCalled = true;
            this.ReceivedChatHistory = chatHistory;
            return this._modifiedChatHistory;
        }
    }

    /// <summary>
    /// Test implementation of PromptExecutionSettings that mutates the original chat history.
    /// </summary>
    private sealed class MutatingTestPromptExecutionSettings : PromptExecutionSettings
    {
        public bool PrepareChatHistoryWasCalled { get; private set; }

        protected override ChatHistory PrepareChatHistoryForRequest(ChatHistory chatHistory)
        {
            this.PrepareChatHistoryWasCalled = true;

            // Mutate the original chat history by inserting a system message at the beginning
            chatHistory.Insert(0, new ChatMessageContent(AuthorRole.System, "System message added by mutation"));

            // Return the same mutated chat history
            return chatHistory;
        }
    }

    /// <summary>
    /// Test implementation of IChatClient for unit testing.
    /// </summary>
    private sealed class TestChatClient : IChatClient
    {
        public Func<IEnumerable<ChatMessage>, ChatOptions?, CancellationToken, Task<ChatResponse>>? CompleteAsyncDelegate { get; set; }
        public Func<IEnumerable<ChatMessage>, ChatOptions?, CancellationToken, IAsyncEnumerable<ChatResponseUpdate>>? CompleteStreamingAsyncDelegate { get; set; }

        public ChatClientMetadata Metadata { get; set; } = new("TestChatClient", null, "test-model");

        public Task<ChatResponse> GetResponseAsync(IEnumerable<ChatMessage> messages, ChatOptions? options = null, CancellationToken cancellationToken = default)
        {
            return this.CompleteAsyncDelegate?.Invoke(messages, options, cancellationToken)
                ?? throw new NotImplementedException("CompleteAsyncDelegate not set");
        }

        public IAsyncEnumerable<ChatResponseUpdate> GetStreamingResponseAsync(IEnumerable<ChatMessage> messages, ChatOptions? options = null, CancellationToken cancellationToken = default)
        {
            return this.CompleteStreamingAsyncDelegate?.Invoke(messages, options, cancellationToken)
                ?? throw new NotImplementedException("CompleteStreamingAsyncDelegate not set");
        }

        public TService? GetService<TService>(object? key = null) where TService : class
        {
            return typeof(TService) == typeof(ChatClientMetadata) ? (TService)(object)this.Metadata : null;
        }

        public object? GetService(Type serviceType, object? serviceKey = null)
        {
            return serviceType == typeof(ChatClientMetadata) ? this.Metadata : null;
        }

        public void Dispose() { }
    }
}
