// Copyright (c) Microsoft. All rights reserved.

using System;
using System.Collections.Generic;
using System.Net;
using System.Net.Http;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using Microsoft.Extensions.Logging.Abstractions;
using Microsoft.SemanticKernel;
using Microsoft.SemanticKernel.Plugins.OpenApi;
using Xunit;

namespace SemanticKernel.Functions.UnitTests.OpenApi.NetFramework;

public sealed class OpenApiHostnameRequestTests
{
    [Fact]
    public async Task RunnerShouldNotSendHostnameRequestItCannotBindToResolvedAddressesAsync()
    {
        // Arrange
        using var handler = new CountingHandler();
        using var client = new HttpClient(handler);
        var sut = new RestApiOperationRunner(client);

        // Act & Assert
        await Assert.ThrowsAsync<PlatformNotSupportedException>(
            () => sut.RunAsync(CreateOperation("https://example.com"), new KernelArguments()));
        Assert.Equal(0, handler.RequestCount);
    }

    [Fact]
    public async Task DocumentLoaderShouldNotSendHostnameRequestItCannotBindToResolvedAddressesAsync()
    {
        // Arrange
        using var handler = new CountingHandler();
        using var client = new HttpClient(handler);

        // Act & Assert
        await Assert.ThrowsAsync<PlatformNotSupportedException>(
            () => DocumentLoader.LoadDocumentFromUriAsync(
                new Uri("https://example.com/openapi.json"),
                NullLogger.Instance,
                client,
                authCallback: null,
                userAgent: null,
                serverUrlValidationOptions: null,
                CancellationToken.None));
        Assert.Equal(0, handler.RequestCount);
    }

    [Theory]
    [InlineData("https://8.8.8.8", false)]
    [InlineData("https://example.com", true)]
    public async Task RunnerShouldSendRequestThatNeedsNoAddressBindingAsync(string serverUrl, bool allowPrivateNetworkAccess)
    {
        // Arrange
        using var handler = new CountingHandler();
        using var client = new HttpClient(handler);
        var sut = new RestApiOperationRunner(
            client,
            serverUrlValidationOptions: new RestApiOperationServerUrlValidationOptions { AllowPrivateNetworkAccess = allowPrivateNetworkAccess });

        // Act
        await sut.RunAsync(CreateOperation(serverUrl), new KernelArguments());

        // Assert
        Assert.Equal(1, handler.RequestCount);
    }

    private static RestApiOperation CreateOperation(string serverUrl) =>
        new(
            id: "fake-id",
            servers: [new RestApiServer(serverUrl)],
            path: "fake-path",
            method: HttpMethod.Get,
            description: "fake-description",
            parameters: [],
            responses: new Dictionary<string, RestApiExpectedResponse>(),
            securityRequirements: []);

    private sealed class CountingHandler : HttpMessageHandler
    {
        private int _requestCount;

        public int RequestCount => this._requestCount;

        protected override Task<HttpResponseMessage> SendAsync(HttpRequestMessage request, CancellationToken cancellationToken)
        {
            Interlocked.Increment(ref this._requestCount);
            return Task.FromResult(new HttpResponseMessage(HttpStatusCode.OK)
            {
                Content = new StringContent("{}", Encoding.UTF8, "application/json"),
            });
        }
    }
}
