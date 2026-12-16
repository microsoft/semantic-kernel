// Copyright (c) Microsoft. All rights reserved.

using System;
using System.Net.Http;
using Azure.AI.OpenAI;
using Azure.Core;
using Microsoft.Extensions.Logging;
using Microsoft.SemanticKernel.Connectors.AzureOpenAI;
using Moq;

namespace SemanticKernel.Connectors.AzureOpenAI.UnitTests.Core;

public sealed class AzureClientCoreTests : IDisposable
{
    private readonly HttpClient _httpClient;
    private readonly Mock<ILogger> _mockLogger;

    public AzureClientCoreTests()
    {
        this._httpClient = new HttpClient();
        this._mockLogger = new Mock<ILogger>();
    }

    public void Dispose()
    {
        this._httpClient.Dispose();
    }

    [Fact]
    public void ConstructorWithValidParametersShouldInitializeCorrectly()
    {
        // Arrange
        var deploymentName = "test-deployment";
        var endpoint = "https://test-endpoint.openai.azure.com/";
        var apiKey = "test-api-key";

        // Act
        var azureClientCore = new AzureClientCore(deploymentName, endpoint, apiKey, this._httpClient, this._mockLogger.Object);

        // Assert
        Assert.NotNull(azureClientCore.Client);
        Assert.Equal(deploymentName, azureClientCore.DeploymentName);
        Assert.Equal(new Uri(endpoint), azureClientCore.Endpoint);
    }

    [Fact]
    public void ConstructorWithTokenCredentialShouldInitializeCorrectly()
    {
        // Arrange
        var deploymentName = "test-deployment";
        var endpoint = "https://test-endpoint.openai.azure.com/";
        var tokenCredential = new Mock<TokenCredential>().Object;

        // Act
        var azureClientCore = new AzureClientCore(deploymentName, endpoint, tokenCredential, this._httpClient, this._mockLogger.Object);

        // Assert
        Assert.NotNull(azureClientCore.Client);
        Assert.Equal(deploymentName, azureClientCore.DeploymentName);
        Assert.Equal(new Uri(endpoint), azureClientCore.Endpoint);
    }

    [Fact]
    public void ConstructorWithOpenAIClientShouldInitializeCorrectly()
    {
        // Arrange
        var deploymentName = "test-deployment";
        var openAIClient = new Mock<AzureOpenAIClient>(MockBehavior.Strict, new Uri("https://test-endpoint.openai.azure.com/"), new Mock<TokenCredential>().Object).Object;

        // Act
        var azureClientCore = new AzureClientCore(deploymentName, openAIClient, this._mockLogger.Object);

        // Assert
        Assert.NotNull(azureClientCore.Client);
        Assert.Equal(deploymentName, azureClientCore.DeploymentName);
    }

    [Fact]
    public void AzureOpenAIClientSubClientsInitializeWithoutRuntimeCompatibilityErrors()
    {
        // Arrange: guards against OpenAI SDK constructor breaks with Azure.AI.OpenAI (OpenAI 2.11+ breaks GetResponsesClient and GetAssistantClient).
        var azureClient = new AzureOpenAIClient(
            new Uri("https://test-endpoint.openai.azure.com/"),
            new Mock<TokenCredential>().Object);

        // Act & Assert
#pragma warning disable OPENAI001
        Assert.NotNull(azureClient.GetChatClient("test-deployment"));
        Assert.NotNull(azureClient.GetEmbeddingClient("test-deployment"));
        Assert.NotNull(azureClient.GetImageClient("test-deployment"));
        Assert.NotNull(azureClient.GetAudioClient("test-deployment"));
        Assert.NotNull(azureClient.GetAssistantClient());
        Assert.NotNull(azureClient.GetResponsesClient());
        Assert.NotNull(azureClient.GetOpenAIFileClient());
        Assert.NotNull(azureClient.GetVectorStoreClient());
        Assert.NotNull(azureClient.GetBatchClient());
#pragma warning restore OPENAI001
    }
}
