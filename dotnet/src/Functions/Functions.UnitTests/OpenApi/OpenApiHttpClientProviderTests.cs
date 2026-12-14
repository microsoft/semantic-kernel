// Copyright (c) Microsoft. All rights reserved.

extern alias OpenApi; // Several referenced projects compile their own copy of HttpClientProvider.

using System;
using System.IO;
using System.Net;
using System.Net.Http;
using System.Net.Security;
using System.Net.Sockets;
using System.Security.Authentication;
using System.Security.Cryptography;
using System.Security.Cryptography.X509Certificates;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using Microsoft.SemanticKernel.Plugins.OpenApi;
using Xunit;
using HttpClientProvider = OpenApi::Microsoft.SemanticKernel.Http.HttpClientProvider;

#pragma warning disable CA2000 // TcpListener is stopped in the finally block.
#pragma warning disable CA2025 // Loopback server tasks are bounded to each test method and cleaned up in finally.

namespace SemanticKernel.Functions.UnitTests.OpenApi;

public sealed class OpenApiHttpClientProviderTests
{
    [Theory]
    [InlineData(false)]
    [InlineData(true)]
    public async Task ItShouldConnectToValidatedAddressWithoutChangingHostAsync(bool useFallback)
    {
        // Arrange
        using var cancellationTokenSource = new CancellationTokenSource(TimeSpan.FromSeconds(10));
        var listener = new TcpListener(IPAddress.Parse("127.0.0.2"), 0);
        listener.Start();

        try
        {
            var endpoint = Assert.IsType<IPEndPoint>(listener.LocalEndpoint);
            var serverTask = ServeOneRequestAsync(listener, cancellationTokenSource.Token);
            using var client = OpenApiHttpClientProvider.CreateHttpClient();
            using var request = new HttpRequestMessage(
                HttpMethod.Get,
                $"http://localhost:{endpoint.Port}/resource");
            request.Options.Set(
                OpenApiHttpClientProvider.ValidatedAddressesKey,
                useFallback ? [IPAddress.Parse("127.0.0.3"), endpoint.Address] : [endpoint.Address]);

            // Act
            using var response = await client.SendAsync(request, cancellationTokenSource.Token);
            var (requestLine, hostHeader) = await serverTask;

            // Assert
            response.EnsureSuccessStatusCode();
            Assert.Equal("GET /resource HTTP/1.1", requestLine);
            Assert.Equal($"Host: localhost:{endpoint.Port}", hostHeader);
        }
        finally
        {
            listener.Stop();
        }
    }

    [Theory]
    [InlineData(false)]
    [InlineData(true)]
    public async Task ItShouldHandleAStalledValidatedAddressAsync(bool cancelRequest)
    {
        using var requestCancellation = new CancellationTokenSource(TimeSpan.FromSeconds(10));
        using var fallbackStream = new MemoryStream();
        var firstAddress = IPAddress.Parse("127.0.0.3");
        var fallbackAddress = IPAddress.Parse("127.0.0.2");
        var stalledConnection = new TaskCompletionSource<Stream>(TaskCreationOptions.RunContinuationsAsynchronously);
        var startFallback = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
        Task<Stream>? firstAttempt = null;
        int fallbackAttempts = 0;

        var connection = HttpClientProvider.ConnectToValidatedAddressesAsync(
            [firstAddress, fallbackAddress], 80, ConnectAsync, token => startFallback.Task.WaitAsync(token), requestCancellation.Token)
            .AsTask().WaitAsync(TimeSpan.FromSeconds(10));

        Assert.Equal(0, fallbackAttempts);
        Assert.NotNull(firstAttempt);
        Assert.False(firstAttempt.IsCompleted);

        if (cancelRequest)
        {
            // Cancel while the fallback is still gated, regardless of how long the test was scheduled out.
            requestCancellation.Cancel();
            await Assert.ThrowsAnyAsync<OperationCanceledException>(() => connection);
            Assert.Equal(0, fallbackAttempts);
        }
        else
        {
            startFallback.SetResult();
            Assert.Same(fallbackStream, await connection);
            Assert.Equal(1, fallbackAttempts);
        }

        Assert.True(firstAttempt.IsCanceled);

        ValueTask<Stream> ConnectAsync(IPEndPoint endpoint, CancellationToken token)
        {
            if (endpoint.Address.Equals(firstAddress))
            {
                firstAttempt = stalledConnection.Task.WaitAsync(token);
                return new(firstAttempt);
            }

            Assert.Equal(fallbackAddress, endpoint.Address);
            Interlocked.Increment(ref fallbackAttempts);
            return new(fallbackStream);
        }
    }

    [Fact]
    public async Task ItShouldKeepAnEarlierValidatedAddressAttemptAliveAsync()
    {
        using var cancellationTokenSource = new CancellationTokenSource(TimeSpan.FromSeconds(10));
        using var firstStream = new MemoryStream();
        var firstAddress = IPAddress.Parse("127.0.0.3");
        var fallbackAddress = IPAddress.Parse("127.0.0.2");
        var firstConnection = new TaskCompletionSource<Stream>(TaskCreationOptions.RunContinuationsAsynchronously);
        var startFallback = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
        var fallbackStarted = new TaskCompletionSource<Task<Stream>>(TaskCreationOptions.RunContinuationsAsynchronously);

        var connection = HttpClientProvider.ConnectToValidatedAddressesAsync(
            [firstAddress, fallbackAddress], 80, ConnectAsync, token => startFallback.Task.WaitAsync(token), cancellationTokenSource.Token);

        // Let the first route succeed only after the fallback has actually started.
        startFallback.SetResult();
        var fallbackAttempt = await fallbackStarted.Task.WaitAsync(cancellationTokenSource.Token);
        firstConnection.SetResult(firstStream);

        Assert.Same(firstStream, await connection.AsTask().WaitAsync(cancellationTokenSource.Token));
        Assert.True(fallbackAttempt.IsCanceled);

        ValueTask<Stream> ConnectAsync(IPEndPoint endpoint, CancellationToken token)
        {
            if (endpoint.Address.Equals(firstAddress))
            {
                return new(firstConnection.Task.WaitAsync(token));
            }

            Assert.Equal(fallbackAddress, endpoint.Address);
            var attempt = new TaskCompletionSource<Stream>().Task.WaitAsync(token);
            fallbackStarted.SetResult(attempt);
            return new(attempt);
        }
    }

    [Fact]
    public async Task ItShouldPropagateFailureWhenAllValidatedAddressesFailAsync()
    {
        using var cancellationTokenSource = new CancellationTokenSource(TimeSpan.FromSeconds(10));
        using var socket = new Socket(AddressFamily.InterNetwork, SocketType.Stream, ProtocolType.Tcp);
        socket.Bind(new IPEndPoint(IPAddress.Parse("127.0.0.2"), 0));
        var endpoint = Assert.IsType<IPEndPoint>(socket.LocalEndPoint);
        using var client = OpenApiHttpClientProvider.CreateHttpClient();
        using var request = new HttpRequestMessage(HttpMethod.Get, $"http://localhost:{endpoint.Port}/resource");
        request.Options.Set(OpenApiHttpClientProvider.ValidatedAddressesKey, [endpoint.Address, IPAddress.Parse("127.0.0.3")]);

        var exception = await Assert.ThrowsAsync<HttpRequestException>(() => client.SendAsync(request, cancellationTokenSource.Token));

        Assert.IsType<SocketException>(exception.InnerException);
    }

    [Fact]
    public async Task ItShouldNotReuseAnUncheckedConnectionForAPinnedRequestAsync()
    {
        using var cancellationTokenSource = new CancellationTokenSource(TimeSpan.FromSeconds(10));
        var uncheckedListener = new TcpListener(IPAddress.Loopback, 0);
        uncheckedListener.Start();
        var endpoint = Assert.IsType<IPEndPoint>(uncheckedListener.LocalEndpoint);
        var pinnedListener = new TcpListener(IPAddress.Parse("127.0.0.2"), endpoint.Port);
        var releaseConnection = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
        Task<(string? RequestLine, string? HostHeader)>? uncheckedServerTask = null;

        try
        {
            pinnedListener.Start();
            uncheckedServerTask = ServeOneRequestAsync(
                uncheckedListener, cancellationTokenSource.Token, releaseConnection.Task);
            var pinnedServerTask = ServeOneRequestAsync(pinnedListener, cancellationTokenSource.Token);
            using var client = OpenApiHttpClientProvider.CreateHttpClient();
            var uri = new Uri($"http://localhost:{endpoint.Port}/resource");

            // Keep the unchecked document-loading connection available in its pool.
            using var documentResponse = await client.GetAsync(uri, cancellationTokenSource.Token);
            documentResponse.EnsureSuccessStatusCode();
            Assert.False(uncheckedServerTask.IsCompleted);

            using var request = new HttpRequestMessage(HttpMethod.Get, uri);
            request.Options.Set(OpenApiHttpClientProvider.ValidatedAddressesKey, [IPAddress.Parse("127.0.0.2")]);
            using var response = await client.SendAsync(request, cancellationTokenSource.Token);
            response.EnsureSuccessStatusCode();
            var (requestLine, hostHeader) = await pinnedServerTask;

            Assert.Equal("GET /resource HTTP/1.1", requestLine);
            Assert.Equal($"Host: localhost:{endpoint.Port}", hostHeader);
        }
        finally
        {
            releaseConnection.TrySetResult();
            cancellationTokenSource.Cancel();
            uncheckedListener.Stop();
            pinnedListener.Stop();
            if (uncheckedServerTask is not null)
            {
                try
                {
                    await uncheckedServerTask;
                }
                catch (OperationCanceledException) when (cancellationTokenSource.IsCancellationRequested)
                {
                }
                catch (SocketException) when (cancellationTokenSource.IsCancellationRequested)
                {
                }
            }
        }
    }

    [Fact]
    public async Task ItShouldPreserveTlsHostnameAndRejectUntrustedCertificatesAsync()
    {
        using var cancellationTokenSource = new CancellationTokenSource(TimeSpan.FromSeconds(10));
        using var key = RSA.Create(2048);
        var certificateRequest = new CertificateRequest(
            "CN=localhost", key, HashAlgorithmName.SHA256, RSASignaturePadding.Pkcs1);
        using var certificate = certificateRequest.CreateSelfSigned(
            DateTimeOffset.UtcNow.AddMinutes(-1), DateTimeOffset.UtcNow.AddMinutes(5));
        var listener = new TcpListener(IPAddress.Parse("127.0.0.2"), 0);
        listener.Start();

        try
        {
            var endpoint = Assert.IsType<IPEndPoint>(listener.LocalEndpoint);
            var serverTask = CaptureTlsHostnameAsync(listener, certificate, cancellationTokenSource.Token);
            using var client = OpenApiHttpClientProvider.CreateHttpClient();
            using var request = new HttpRequestMessage(HttpMethod.Get, $"https://localhost:{endpoint.Port}/resource");
            request.Options.Set(OpenApiHttpClientProvider.ValidatedAddressesKey, [endpoint.Address]);

            await Assert.ThrowsAsync<HttpRequestException>(() => client.SendAsync(request, cancellationTokenSource.Token));
            Assert.Equal("localhost", await serverTask);
        }
        finally
        {
            listener.Stop();
        }
    }

    [Fact]
    public void ItShouldPreserveCallerSuppliedClients()
    {
        using var client = new HttpClient();

        Assert.Same(client, OpenApiKernelPluginFactory.GetHttpClient(client));
    }

    [Theory]
    [InlineData(false)]
    [InlineData(true)]
    public async Task ItShouldReuseTheSharedPoolAfterDisposingAClientAsync(bool pinAddress)
    {
        using var cancellationTokenSource = new CancellationTokenSource(TimeSpan.FromSeconds(10));
        var address = pinAddress ? IPAddress.Parse("127.0.0.2") : IPAddress.Loopback;
        var listener = new TcpListener(address, 0);
        listener.Start();

        try
        {
            var endpoint = Assert.IsType<IPEndPoint>(listener.LocalEndpoint);
            var serverTask = ServeTwoRequestsOnOneConnectionAsync(listener, cancellationTokenSource.Token);
            var uri = new Uri($"http://localhost:{endpoint.Port}/resource");

            // Disposing a lightweight client must not close the shared pool's connection.
            for (int i = 0; i < 2; i++)
            {
                using var client = OpenApiHttpClientProvider.CreateHttpClient();
                using var request = new HttpRequestMessage(HttpMethod.Get, uri);
                if (pinAddress)
                {
                    request.Options.Set(OpenApiHttpClientProvider.ValidatedAddressesKey, [address]);
                }

                using var response = await client.SendAsync(request, cancellationTokenSource.Token);
                response.EnsureSuccessStatusCode();
            }

            await serverTask;
        }
        finally
        {
            cancellationTokenSource.Cancel();
            listener.Stop();
        }
    }

    private static async Task ServeTwoRequestsOnOneConnectionAsync(TcpListener listener, CancellationToken cancellationToken)
    {
        using var client = await listener.AcceptTcpClientAsync(cancellationToken);
        await using var stream = client.GetStream();
        using var reader = new StreamReader(stream, Encoding.ASCII, detectEncodingFromByteOrderMarks: false, leaveOpen: true);

        for (int i = 0; i < 2; i++)
        {
            Assert.Equal("GET /resource HTTP/1.1", await reader.ReadLineAsync(cancellationToken));
            string? header;
            do
            {
                header = await reader.ReadLineAsync(cancellationToken);
            }
            while (!string.IsNullOrEmpty(header));

            var connectionHeader = i == 0 ? "keep-alive" : "close";
            var response = $"HTTP/1.1 200 OK\r\nContent-Length: 0\r\nConnection: {connectionHeader}\r\n\r\n";
            await stream.WriteAsync(Encoding.ASCII.GetBytes(response), cancellationToken);
        }
    }

    private static async Task<(string? RequestLine, string? HostHeader)> ServeOneRequestAsync(
        TcpListener listener,
        CancellationToken cancellationToken,
        Task? releaseConnection = null)
    {
        using var client = await listener.AcceptTcpClientAsync(cancellationToken);
        await using var stream = client.GetStream();
        using var reader = new StreamReader(
            stream,
            Encoding.ASCII,
            detectEncodingFromByteOrderMarks: false,
            bufferSize: 1024,
            leaveOpen: true);

        var requestLine = await reader.ReadLineAsync(cancellationToken);
        string? hostHeader = null;
        string? header;
        do
        {
            header = await reader.ReadLineAsync(cancellationToken);
            if (header?.StartsWith("Host:", StringComparison.OrdinalIgnoreCase) == true)
            {
                hostHeader = header;
            }
        }
        while (!string.IsNullOrEmpty(header));

        var connectionHeader = releaseConnection is null ? "close" : "keep-alive";
        var response = $"HTTP/1.1 200 OK\r\nContent-Length: 0\r\nConnection: {connectionHeader}\r\n\r\n";
        await stream.WriteAsync(Encoding.ASCII.GetBytes(response), cancellationToken);
        if (releaseConnection is not null)
        {
            await releaseConnection.WaitAsync(cancellationToken);
        }
        return (requestLine, hostHeader);
    }

    private static async Task<string?> CaptureTlsHostnameAsync(
        TcpListener listener,
        X509Certificate2 certificate,
        CancellationToken cancellationToken)
    {
        using var client = await listener.AcceptTcpClientAsync(cancellationToken);
        await using var stream = new SslStream(client.GetStream());
        string? tlsHostname = null;
        try
        {
            await stream.AuthenticateAsServerAsync(new SslServerAuthenticationOptions
            {
                ServerCertificateSelectionCallback = (_, hostname) =>
                {
                    tlsHostname = hostname;
                    return certificate;
                }
            }, cancellationToken);
        }
        catch (AuthenticationException)
        {
            // The client must reject the self-signed certificate after sending its original SNI hostname.
        }
        catch (IOException)
        {
            // Some TLS providers close the stream when rejecting the certificate.
        }
        return tlsHostname;
    }
}
