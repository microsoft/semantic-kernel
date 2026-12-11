// Copyright (c) Microsoft. All rights reserved.

using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Net;
using System.Net.Http;
using System.Runtime.InteropServices;
using System.Text.Json;
using System.Threading;
using System.Threading.Tasks;
using Microsoft.SemanticKernel;
using Microsoft.SemanticKernel.Http;
using Microsoft.SemanticKernel.Plugins.Core.CodeInterpreter;
using Moq;
using Xunit;

namespace SemanticKernel.Plugins.UnitTests.Core;

public sealed class SessionsPythonPluginTests : IDisposable
{
    private readonly HttpClient _httpClient;
    private readonly HttpMessageHandlerStub _messageHandlerStub;
    private const string CodeExecutionTestDataFilePath = "./TestData/sessions_python_plugin_code_execution.json";
    private const string ListFilesTestDataFilePath = "./TestData/sessions_python_plugin_file_list.json";
    private const string UpdaloadFileTestDataFilePath = "./TestData/sessions_python_plugin_file_upload.json";
    private const string FileTestDataFilePath = "./TestData/sessions_python_plugin_file.txt";
    private static readonly string s_assemblyVersion = typeof(Kernel).Assembly.GetName().Version!.ToString();

    private readonly SessionsPythonSettings _defaultSettings = new(
        sessionId: Guid.NewGuid().ToString(),
        endpoint: new Uri("http://localhost:8888"))
    {
        CodeExecutionType = SessionsPythonSettings.CodeExecutionTypeSetting.Synchronous,
        CodeInputType = SessionsPythonSettings.CodeInputTypeSetting.Inline,
        AllowedDomains = ["localhost"]
    };

    private readonly SessionsPythonSettings _settingsWithFileOperationsEnabled;

    private readonly IHttpClientFactory _httpClientFactory;

    public SessionsPythonPluginTests()
    {
        this._messageHandlerStub = new HttpMessageHandlerStub();
        this._httpClient = new HttpClient(this._messageHandlerStub, false);

        var httpClientFactoryMock = new Mock<IHttpClientFactory>();
        httpClientFactoryMock.Setup(f => f.CreateClient(It.IsAny<string>())).Returns(this._httpClient);

        this._httpClientFactory = httpClientFactoryMock.Object;

        // Initialize settings with file operations enabled for tests that need them
        this._settingsWithFileOperationsEnabled = new(
            sessionId: Guid.NewGuid().ToString(),
            endpoint: new Uri("http://localhost:8888"))
        {
            CodeExecutionType = SessionsPythonSettings.CodeExecutionTypeSetting.Synchronous,
            CodeInputType = SessionsPythonSettings.CodeInputTypeSetting.Inline,
            AllowedDomains = ["localhost"],
            EnableDangerousFileUploads = true,
            AllowedUploadDirectories = new[] { Path.GetDirectoryName(Path.GetFullPath(FileTestDataFilePath))! },
            AllowedDownloadDirectories = new[] { Path.GetDirectoryName(Path.GetFullPath(FileTestDataFilePath))! }
        };
    }

    [Fact]
    public void ItCanBeInstantiated()
    {
        // Act - Assert no exception occurs
        _ = new SessionsPythonPlugin(this._defaultSettings, this._httpClientFactory);
    }

    [Fact]
    public void ItCanBeImported()
    {
        var plugin = new SessionsPythonPlugin(this._defaultSettings, this._httpClientFactory);

        // Act - Assert no exception occurs e.g. due to reflection
        Assert.NotNull(KernelPluginFactory.CreateFromObject(plugin));
    }

    [Fact]
    public void ItExposesExpectedKernelFunctions()
    {
        // Arrange
        var plugin = new SessionsPythonPlugin(this._defaultSettings, this._httpClientFactory);

        // Act
        var kernelPlugin = KernelPluginFactory.CreateFromObject(plugin);

        // Assert - Only ExecuteCode, UploadFile, and ListFiles should be exposed
        // DownloadFile should NOT be exposed as a KernelFunction (matching Python behavior)
        Assert.Equal(3, kernelPlugin.FunctionCount);
        Assert.Contains(kernelPlugin, f => f.Name == "ExecuteCode");
        Assert.Contains(kernelPlugin, f => f.Name == "UploadFile");
        Assert.Contains(kernelPlugin, f => f.Name == "ListFiles");
        Assert.DoesNotContain(kernelPlugin, f => f.Name == "DownloadFile");
    }

    [Fact]
    public async Task ItShouldExecuteCodeAsync()
    {
        var responseContent = File.ReadAllText(CodeExecutionTestDataFilePath);
        this._messageHandlerStub.ResponseToReturn = new HttpResponseMessage(HttpStatusCode.OK)
        {
            Content = new StringContent(responseContent),
        };

        // Arrange
        var plugin = new SessionsPythonPlugin(this._defaultSettings, this._httpClientFactory);

        // Act
        var result = await plugin.ExecuteCodeAsync("print('hello world')");

        // Assert
        Assert.Equal("Succeeded", result.Status);
        Assert.Equal("Hello World!\n", result.Result?.StdOut);
        Assert.True(string.IsNullOrEmpty(result.Result?.StdErr));
        Assert.True(string.IsNullOrEmpty(result.Result?.ExecutionResult));
    }

    [Theory]
    [InlineData(nameof(SessionsPythonPlugin.DownloadFileAsync))]
    [InlineData(nameof(SessionsPythonPlugin.ListFilesAsync))]
    [InlineData(nameof(SessionsPythonPlugin.UploadFileAsync))]
    public async Task ItShouldCallTokenProviderWhenProvidedAsync(string methodName)
    {
        // Arrange
        var tokenProviderCalled = false;

        Task<string> tokenProviderAsync(CancellationToken _)
        {
            tokenProviderCalled = true;
            return Task.FromResult("token");
        }

        this._messageHandlerStub.ResponseToReturn = new HttpResponseMessage(HttpStatusCode.OK)
        {
            Content = new StringContent(""),
        };

        var plugin = new SessionsPythonPlugin(this._settingsWithFileOperationsEnabled, this._httpClientFactory, tokenProviderAsync);

        // Act
        try
        {
            switch (methodName)
            {
                case nameof(SessionsPythonPlugin.DownloadFileAsync):
                    await plugin.DownloadFileAsync("test.txt");
                    break;
                case nameof(SessionsPythonPlugin.ListFilesAsync):
                    await plugin.ListFilesAsync();
                    break;
                case nameof(SessionsPythonPlugin.UploadFileAsync):
                    await plugin.UploadFileAsync(".test.txt", FileTestDataFilePath);
                    break;
            }
        }
        catch (JsonException)
        {
            // Ignore response serialization exceptions
        }

        // Assert
        Assert.True(tokenProviderCalled);
    }

    [Fact]
    public async Task ItShouldUseSameSessionIdAcrossMultipleCallsAsync()
    {
        // Arrange

        using var multiMessageHandlerStub = new MultipleHttpMessageHandlerStub();
        multiMessageHandlerStub.AddJsonResponse(File.ReadAllText(CodeExecutionTestDataFilePath));
        multiMessageHandlerStub.AddJsonResponse(File.ReadAllText(ListFilesTestDataFilePath));
        multiMessageHandlerStub.AddJsonResponse(File.ReadAllText(UpdaloadFileTestDataFilePath));
        multiMessageHandlerStub.ResponsesToReturn.Add(new HttpResponseMessage(HttpStatusCode.OK));

        List<HttpClient> httpClients = [];
        var httpClientFactoryMock = new Mock<IHttpClientFactory>();
        httpClientFactoryMock.Setup(f => f.CreateClient(It.IsAny<string>())).Returns(() =>
        {
            var targetClient = new HttpClient(multiMessageHandlerStub, false);
            httpClients.Add(targetClient);

            return targetClient;
        });

        var expectedSessionId = Guid.NewGuid().ToString();
        this._settingsWithFileOperationsEnabled.SessionId = expectedSessionId;

        var plugin = new SessionsPythonPlugin(this._settingsWithFileOperationsEnabled, httpClientFactoryMock.Object);

        // Act
        await plugin.ExecuteCodeAsync("print('hello world')");
        await plugin.ListFilesAsync();
        await plugin.UploadFileAsync(".test.txt", FileTestDataFilePath);

        // Assert
        Assert.Contains(expectedSessionId, multiMessageHandlerStub.RequestUris[0]!.Query, StringComparison.OrdinalIgnoreCase);
        Assert.Contains(expectedSessionId, multiMessageHandlerStub.RequestUris[1]!.Query, StringComparison.OrdinalIgnoreCase);
        Assert.Contains(expectedSessionId, multiMessageHandlerStub.RequestUris[2]!.Query, StringComparison.OrdinalIgnoreCase);

        foreach (var httpClient in httpClients)
        {
            httpClient.Dispose();
        }
    }

    [Fact]
    public async Task ItShouldListFilesAsync()
    {
        var responseContent = File.ReadAllText(ListFilesTestDataFilePath);
        this._messageHandlerStub.ResponseToReturn = new HttpResponseMessage(HttpStatusCode.OK)
        {
            Content = new StringContent(responseContent),
        };

        // Arrange
        var plugin = new SessionsPythonPlugin(this._defaultSettings, this._httpClientFactory);

        // Act
        var files = await plugin.ListFilesAsync();

        // Assert
        Assert.Equal(2, files.Count);

        var firstFile = files[0];
        Assert.Equal("test-file.txt", firstFile.Name);
        Assert.Equal(516, firstFile.SizeInBytes);
        Assert.Equal("file", firstFile.Type);
        Assert.Equal("text/plain; charset=utf-8", firstFile.ContentType);
        Assert.Equal(638585580822423944, firstFile.LastModifiedAt.Ticks);

        var secondFile = files[1];
        Assert.Equal("test-file2.txt", secondFile.Name);
        Assert.Equal(211, secondFile.SizeInBytes);
        Assert.Equal("file", secondFile.Type);
        Assert.Equal("text/plain; charset=utf-8", secondFile.ContentType);
        Assert.Equal(638585580822423944, secondFile.LastModifiedAt.Ticks);
    }

    [Fact]
    public async Task ItShouldUploadFileAsync()
    {
        // Arrange
        var responseContent = await File.ReadAllTextAsync(UpdaloadFileTestDataFilePath);
        var requestPayload = await File.ReadAllBytesAsync(FileTestDataFilePath);

        var expectedResponse = new SessionsRemoteFileMetadata()
        {
            Name = "test-file.txt",
            SizeInBytes = 516,
            Type = "file",
            LastModifiedAt = new DateTime(638585526384228269),
            ContentType = "text/plain; charset=utf-8",
        };

        this._messageHandlerStub.ResponseToReturn = new HttpResponseMessage(HttpStatusCode.OK)
        {
            Content = new StringContent(responseContent),
        };

        var plugin = new SessionsPythonPlugin(this._settingsWithFileOperationsEnabled, this._httpClientFactory);

        // Act
        var result = await plugin.UploadFileAsync("test-file.txt", FileTestDataFilePath);

        // Assert
        Assert.Equal(expectedResponse.Name, result.Name);
        Assert.Equal(expectedResponse.SizeInBytes, result.SizeInBytes);
        Assert.Equal(expectedResponse.LastModifiedAt, result.LastModifiedAt);
        Assert.Equal(expectedResponse.Type, result.Type);
        Assert.Equal(expectedResponse.ContentType, result.ContentType);
        Assert.Equal(this._messageHandlerStub.FirstMultipartContent, requestPayload);
    }

    [Theory]
    [InlineData(".")]
    [InlineData("..")]
    [InlineData("../test-file.txt")]
    [InlineData("../../test-file.txt")]
    [InlineData("./test-file.txt")]
    [InlineData("nested/./test-file.txt")]
    [InlineData("nested/../test-file.txt")]
    [InlineData("nested/..")]
    [InlineData("/mnt/data/../../test-file.txt")]
    [InlineData(@"nested\.\test-file.txt")]
    [InlineData(@"nested\..\test-file.txt")]
    [InlineData(@"\test-file.txt")]
    [InlineData(@"\\server\share\test-file.txt")]
    [InlineData(@"C:\test-file.txt")]
    [InlineData("C:test-file.txt")]
    [InlineData("C:/test-file.txt")]
    [InlineData("/test-file.txt")]
    public async Task ItShouldRejectUnsafeUploadRemoteFileNamesAsync(string remoteFileName)
    {
        // Arrange
        var plugin = new SessionsPythonPlugin(this._settingsWithFileOperationsEnabled, this._httpClientFactory);

        // Act
        var exception = await Assert.ThrowsAsync<InvalidOperationException>(
            () => plugin.UploadFileAsync(remoteFileName, FileTestDataFilePath));

        // Assert
        Assert.Contains("must not contain '.' or '..' path segments", exception.Message);
        Assert.Null(this._messageHandlerStub.RequestUri);
    }

    [Theory]
    [InlineData("nested/dir/test-file.txt")]
    [InlineData(@"nested\dir\test-file.txt")]
    [InlineData(".hidden/test-file.txt")]
    [InlineData("nested/a..b/test-file.txt")]
    public async Task ItShouldAllowSafeUploadRemoteFileNamesAsync(string remoteFileName)
    {
        // Arrange
        var responseContent = await File.ReadAllTextAsync(UpdaloadFileTestDataFilePath);
        this._messageHandlerStub.ResponseToReturn = new HttpResponseMessage(HttpStatusCode.OK)
        {
            Content = new StringContent(responseContent),
        };

        var plugin = new SessionsPythonPlugin(this._settingsWithFileOperationsEnabled, this._httpClientFactory);

        // Act
        await plugin.UploadFileAsync(remoteFileName, FileTestDataFilePath);

        // Assert
        Assert.NotNull(this._messageHandlerStub.RequestUri);
    }

    [Fact]
    public async Task ItShouldDownloadFileWithoutSavingInDiskAsync()
    {
        // Arrange
        var responseContent = await File.ReadAllBytesAsync(FileTestDataFilePath);
        this._messageHandlerStub.ResponseToReturn = new HttpResponseMessage(HttpStatusCode.OK)
        {
            Content = new ByteArrayContent(responseContent),
        };

        var plugin = new SessionsPythonPlugin(this._defaultSettings, this._httpClientFactory);

        // Act
        var result = await plugin.DownloadFileAsync("test.txt");

        // Assert
        Assert.Equal(responseContent, result);
    }

    [Fact]
    public async Task ItShouldDownloadFileSavingInDiskAsync()
    {
        // Arrange
        var responseContent = await File.ReadAllBytesAsync(FileTestDataFilePath);
        var downloadDiskPath = FileTestDataFilePath.Replace(".txt", "_download.txt", StringComparison.InvariantCultureIgnoreCase);
        if (File.Exists(downloadDiskPath))
        {
            File.Delete(downloadDiskPath);
        }

        this._messageHandlerStub.ResponseToReturn = new HttpResponseMessage(HttpStatusCode.OK)
        {
            Content = new ByteArrayContent(responseContent),
        };

        var plugin = new SessionsPythonPlugin(this._settingsWithFileOperationsEnabled, this._httpClientFactory);

        // Act
        var result = await plugin.DownloadFileAsync("test.txt", downloadDiskPath);

        // Assert
        Assert.Equal(responseContent, result);
        Assert.True(File.Exists(downloadDiskPath));
        Assert.Equal(responseContent, await File.ReadAllBytesAsync(downloadDiskPath));
    }

    [Theory]
    [InlineData(false)]
    [InlineData(true)]
    public async Task ItShouldDenyLocalDownloadsWithoutAllowedDirectoriesAsync(bool useNull)
    {
        this._defaultSettings.AllowedDownloadDirectories = useNull ? null : [];
        var plugin = new SessionsPythonPlugin(this._defaultSettings, this._httpClientFactory);

        var exception = await Assert.ThrowsAsync<InvalidOperationException>(
            () => plugin.DownloadFileAsync("test.txt", Path.Combine(Path.GetTempPath(), "denied.txt")));

        Assert.Contains("AllowedDownloadDirectories", exception.Message);
        Assert.Null(this._messageHandlerStub.RequestUri);
    }

    [Theory]
    [InlineData("..")]
    [InlineData(".")]
    [InlineData("a/../b.txt")]
    [InlineData("/etc/passwd")]
    public async Task ItShouldRejectInvalidRemoteFileNamesOnDownloadAsync(string remoteFileName)
    {
        var plugin = new SessionsPythonPlugin(this._defaultSettings, this._httpClientFactory);

        await Assert.ThrowsAsync<InvalidOperationException>(() => plugin.DownloadFileAsync(remoteFileName));

        Assert.Null(this._messageHandlerStub.RequestUri);
    }

    [Theory]
    [InlineData("abc&api-version=1999-01-01")]
    [InlineData("abc#fragment")]
    public async Task ItShouldEscapeSessionIdInQueryStringAsync(string sessionId)
    {
        this._defaultSettings.SessionId = sessionId;
        this._messageHandlerStub.ResponseToReturn = new HttpResponseMessage(HttpStatusCode.OK)
        {
            Content = new ByteArrayContent([1]),
        };
        var plugin = new SessionsPythonPlugin(this._defaultSettings, this._httpClientFactory);

        await plugin.DownloadFileAsync("test.txt");

        var requestUri = this._messageHandlerStub.RequestUri!;
        Assert.Equal($"?identifier={Uri.EscapeDataString(sessionId)}&api-version=2024-10-02-preview", requestUri.Query);
        Assert.Empty(requestUri.Fragment);
    }

    [SymbolicLinkFact]
    public async Task ItShouldNotDiscloseLocalPathResolutionErrorsOnDownloadAsync()
    {
        var directory = Path.Combine(Path.GetTempPath(), $"SessionsPythonPluginTests_{Guid.NewGuid():N}");
        var allowed = Directory.CreateDirectory(Path.Combine(directory, "allowed")).FullName;
        var loop = Path.Combine(directory, "loop");
        File.CreateSymbolicLink(loop, loop);
        try
        {
            this._defaultSettings.AllowedDownloadDirectories = [allowed];
            var plugin = new SessionsPythonPlugin(this._defaultSettings, this._httpClientFactory);
            var loopPath = Path.Combine(loop, "file.txt");

            var error = await Assert.ThrowsAsync<InvalidOperationException>(() => plugin.DownloadFileAsync("test.txt", loopPath));

            Assert.Equal($"Access denied: '{loopPath}' is not within allowed download directories.", error.Message);
            Assert.Null(this._messageHandlerStub.RequestUri);
        }
        finally
        {
            Directory.Delete(directory, recursive: true);
        }
    }

    /// <summary>
    /// Test the allowed domains for the endpoint.
    /// </summary>
    /// <remarks>
    /// Considering that the functionality which verifies endpoints against the allowed domains is located in one private method,
    /// and the method is reused for all operations of the plugin, we test it only for one operation (ListFilesAsync).
    /// </remarks>
    [Theory]
    [InlineData("fake-test-host.io", "https://fake-test-host.io/subscriptions/123/rg/456/sps/test-pool", true)]
    [InlineData("prod.fake-test-host.io", "https://prod.fake-test-host.io/subscriptions/123/rg/456/sps/test-pool", true)]
    [InlineData("www.fake-test-host.io", "https://www.fake-test-host.io/subscriptions/123/rg/456/sps/test-pool", true)]
    [InlineData("www.prod.fake-test-host.io", "https://www.prod.fake-test-host.io/subscriptions/123/rg/456/sps/test-pool", true)]
    [InlineData("FAKE-TEST-HOST.IO", "https://fake-test-host.io/subscriptions/123/rg/456/sps/test-pool", true)]
    [InlineData("fake-test-host.io", "https://fake-test-host-1.io/subscriptions/123/rg/456/sps/test-pool", false)]
    [InlineData("fake-test-host.io", "https://www.fake-test-host.io/subscriptions/123/rg/456/sps/test-pool", false)]
    [InlineData("www.fake-test-host.io", "https://fake-test-host.io/subscriptions/123/rg/456/sps/test-pool", false)]
    public async Task ItShouldRespectAllowedDomainsAsync(string allowedDomain, string actualEndpoint, bool isAllowed)
    {
        // Arrange
        this._defaultSettings.AllowedDomains = [allowedDomain];
        this._defaultSettings.Endpoint = new Uri(actualEndpoint);

        this._messageHandlerStub.ResponseToReturn = new HttpResponseMessage(HttpStatusCode.OK)
        {
            Content = new StringContent(File.ReadAllText(ListFilesTestDataFilePath)),
        };

        var sut = new SessionsPythonPlugin(this._defaultSettings, this._httpClientFactory);

        // Act and assert
        if (isAllowed)
        {
            await sut.ListFilesAsync();
        }
        else
        {
            await Assert.ThrowsAsync<InvalidOperationException>(() => sut.ListFilesAsync());
        }
    }

    [Fact]
    public async Task ItShouldDenyRequestsWhenAllowedDomainsIsNullAsync()
    {
        // Arrange
        this._defaultSettings.AllowedDomains = null;
        this._defaultSettings.Endpoint = new Uri("http://169.254.169.254/metadata/instance");
        var sut = new SessionsPythonPlugin(this._defaultSettings, this._httpClientFactory);

        // Act and assert
        await Assert.ThrowsAsync<InvalidOperationException>(() => sut.ListFilesAsync());
    }

    [Fact]
    public async Task ItShouldDenyRequestsWhenAllowedDomainsIsEmptyAsync()
    {
        // Arrange
        this._defaultSettings.AllowedDomains = [];
        this._defaultSettings.Endpoint = new Uri("http://169.254.169.254/metadata/instance");
        var sut = new SessionsPythonPlugin(this._defaultSettings, this._httpClientFactory);

        // Act and assert
        await Assert.ThrowsAsync<InvalidOperationException>(() => sut.ListFilesAsync());
    }

    [Fact]
    public async Task ItShouldRejectRedirectResponseFromNonRedirectingClientAsync()
    {
        // Arrange
        await using var server = new RedirectLoopbackServer("metadata/instance", "application/json", []);
        using var httpClientHandler = new HttpClientHandler { AllowAutoRedirect = false, CheckCertificateRevocationList = true };
        using var nonRedirectingClient = new HttpClient(httpClientHandler);
        var httpClientFactoryMock = new Mock<IHttpClientFactory>();
        httpClientFactoryMock.Setup(f => f.CreateClient(It.IsAny<string>())).Returns(nonRedirectingClient);
        var settings = new SessionsPythonSettings(
            sessionId: Guid.NewGuid().ToString(),
            endpoint: new Uri(server.BaseUri, "start"))
        {
            AllowedDomains = [server.BaseUri.Host],
            CodeExecutionType = SessionsPythonSettings.CodeExecutionTypeSetting.Synchronous,
            CodeInputType = SessionsPythonSettings.CodeInputTypeSetting.Inline
        };
        var sut = new SessionsPythonPlugin(settings, httpClientFactoryMock.Object);

        // Act and assert
        await Assert.ThrowsAsync<HttpOperationException>(() => sut.ListFilesAsync());
        Assert.False(server.RedirectTargetContacted, "The redirect target should not have been contacted.");
    }

    [Fact]
    public async Task ItShouldAddHeadersAsync()
    {
        // Arrange
        var responseContent = await File.ReadAllTextAsync(UpdaloadFileTestDataFilePath);

        this._messageHandlerStub.ResponseToReturn = new HttpResponseMessage(HttpStatusCode.OK)
        {
            Content = new StringContent(responseContent),
        };

        var plugin = new SessionsPythonPlugin(this._settingsWithFileOperationsEnabled, this._httpClientFactory, (_) => Task.FromResult("test-auth-token"));

        // Act
        var result = await plugin.UploadFileAsync("test-file.txt", FileTestDataFilePath);

        // Assert
        Assert.NotNull(this._messageHandlerStub.RequestHeaders);

        var userAgentHeaderValues = this._messageHandlerStub.RequestHeaders.GetValues("User-Agent").ToArray();
        Assert.Equal(2, userAgentHeaderValues.Length);
        Assert.Equal($"{HttpHeaderConstant.Values.UserAgent}/{s_assemblyVersion}", userAgentHeaderValues[0]);
        Assert.Equal("(Language=dotnet)", userAgentHeaderValues[1]);

        var authorizationHeaderValues = this._messageHandlerStub.RequestHeaders.GetValues("Authorization");
        Assert.Single(authorizationHeaderValues, value => value == "Bearer test-auth-token");
    }

    [Fact]
    public async Task ItShouldDenyUploadWhenFileOperationsDisabledAsync()
    {
        // Arrange - default settings have EnableDangerousFileUploads = false
        var plugin = new SessionsPythonPlugin(this._defaultSettings, this._httpClientFactory);

        // Act & Assert
        var exception = await Assert.ThrowsAsync<InvalidOperationException>(
            () => plugin.UploadFileAsync("test.txt", FileTestDataFilePath));

        Assert.Contains("EnableDangerousFileUploads", exception.Message);
    }

    [Fact]
    public async Task ItShouldDenyUploadWhenAllowedDirectoriesNotConfiguredAsync()
    {
        // Arrange - EnableDangerousFileUploads is true but AllowedUploadDirectories is null
        var settings = new SessionsPythonSettings(
            sessionId: Guid.NewGuid().ToString(),
            endpoint: new Uri("http://localhost:8888"))
        {
            EnableDangerousFileUploads = true,
            AllowedUploadDirectories = null
        };

        var plugin = new SessionsPythonPlugin(settings, this._httpClientFactory);

        // Act & Assert
        var exception = await Assert.ThrowsAsync<InvalidOperationException>(
            () => plugin.UploadFileAsync("test.txt", FileTestDataFilePath));

        Assert.Contains("AllowedUploadDirectories", exception.Message);
    }

    [Fact]
    public async Task ItShouldDenyUploadOutsideAllowedDirectoriesAsync()
    {
        // Arrange
        var settings = new SessionsPythonSettings(
            sessionId: Guid.NewGuid().ToString(),
            endpoint: new Uri("http://localhost:8888"))
        {
            EnableDangerousFileUploads = true,
            AllowedUploadDirectories = new[] { "/some/allowed/directory" }
        };

        var plugin = new SessionsPythonPlugin(settings, this._httpClientFactory);

        // Act & Assert - FileTestDataFilePath is not in /some/allowed/directory
        var exception = await Assert.ThrowsAsync<InvalidOperationException>(
            () => plugin.UploadFileAsync("test.txt", FileTestDataFilePath));

        Assert.Contains("not within allowed directories", exception.Message);
        Assert.Null(this._messageHandlerStub.RequestUri);
    }

    [Fact]
    public async Task ItShouldDenyDownloadOutsideAllowedDirectoriesAsync()
    {
        // Arrange - AllowedDownloadDirectories is configured, so path validation applies
        var settings = new SessionsPythonSettings(
            sessionId: Guid.NewGuid().ToString(),
            endpoint: new Uri("http://localhost:8888"))
        {
            AllowedDownloadDirectories = new[] { "/some/allowed/directory" }
        };

        this._messageHandlerStub.ResponseToReturn = new HttpResponseMessage(HttpStatusCode.OK)
        {
            Content = new ByteArrayContent(new byte[] { 1, 2, 3 }),
        };

        var plugin = new SessionsPythonPlugin(settings, this._httpClientFactory);
        var downloadPath = Path.Combine(Path.GetTempPath(), "test_download.txt");

        // Act & Assert
        var exception = await Assert.ThrowsAsync<InvalidOperationException>(
            () => plugin.DownloadFileAsync("test.txt", downloadPath));

        Assert.Contains("not within allowed download directories", exception.Message);
    }

    [Fact]
    public async Task ItShouldDenyDownloadThroughSymlinkOutsideAllowedDirectoriesAsync()
    {
        // Arrange
        var tempDir = Path.Combine(Path.GetTempPath(), $"SessionsPythonPluginTests_{Guid.NewGuid():N}");
        var allowedDir = Path.Combine(tempDir, "allowed");
        var outsideDir = Path.Combine(tempDir, "outside");
        Directory.CreateDirectory(allowedDir);
        Directory.CreateDirectory(outsideDir);

        try
        {
            var outsideFile = Path.Combine(outsideDir, "download.txt");
            await File.WriteAllTextAsync(outsideFile, "existing");

            var symlinkPath = Path.Combine(allowedDir, "download.txt");
            try
            {
                File.CreateSymbolicLink(symlinkPath, outsideFile);
            }
            catch (Exception ex) when (ex is IOException or UnauthorizedAccessException)
            {
                // Skip: this environment does not permit symbolic link creation (e.g., Windows without the required privilege).
                return;
            }

            var settings = new SessionsPythonSettings(
                sessionId: Guid.NewGuid().ToString(),
                endpoint: new Uri("http://localhost:8888"))
            {
                AllowedDownloadDirectories = new[] { allowedDir }
            };

            var plugin = new SessionsPythonPlugin(settings, this._httpClientFactory);

            // Act & Assert
            var exception = await Assert.ThrowsAsync<InvalidOperationException>(
                () => plugin.DownloadFileAsync("test.txt", symlinkPath));

            Assert.Contains("not within allowed download directories", exception.Message);
        }
        finally
        {
            TryDeleteDirectory(tempDir);
        }
    }

    [Fact]
    public async Task ItShouldDenyDownloadWhenFileIsReplacedBySymlinkAfterValidationAsync()
    {
        // Arrange
        var tempDir = Path.Combine(Path.GetTempPath(), $"SessionsPythonPluginTests_{Guid.NewGuid():N}");
        var allowedDir = Path.Combine(tempDir, "allowed");
        var outsideDir = Path.Combine(tempDir, "outside");
        Directory.CreateDirectory(allowedDir);
        Directory.CreateDirectory(outsideDir);

        try
        {
            var downloadPath = Path.Combine(allowedDir, "download.txt");
            var outsideFile = Path.Combine(outsideDir, "outside.txt");
            await File.WriteAllTextAsync(downloadPath, "safe");
            await File.WriteAllTextAsync(outsideFile, "outside");

            using var messageHandler = new BlockingHttpMessageHandler(new byte[] { 1, 2, 3 });
            using var httpClient = new HttpClient(messageHandler, disposeHandler: false);
            var httpClientFactoryMock = new Mock<IHttpClientFactory>();
            httpClientFactoryMock.Setup(f => f.CreateClient(It.IsAny<string>())).Returns(httpClient);

            var settings = new SessionsPythonSettings(
                sessionId: Guid.NewGuid().ToString(),
                endpoint: new Uri("http://localhost:8888"))
            {
                AllowedDomains = ["localhost"],
                AllowedDownloadDirectories = new[] { allowedDir }
            };

            var plugin = new SessionsPythonPlugin(settings, httpClientFactoryMock.Object);
            var downloadTask = plugin.DownloadFileAsync("test.txt", downloadPath);
            await messageHandler.RequestReceived;

            File.Delete(downloadPath);
            try
            {
                File.CreateSymbolicLink(downloadPath, outsideFile);
            }
            catch (Exception ex) when (ex is IOException or UnauthorizedAccessException)
            {
                messageHandler.ReleaseResponse();
                await downloadTask;
                return;
            }

            // Act
            messageHandler.ReleaseResponse();
            var exception = await Assert.ThrowsAsync<InvalidOperationException>(() => downloadTask);

            // Assert
            Assert.Contains("Failed to write file to disk", exception.Message);
            Assert.Equal("outside", await File.ReadAllTextAsync(outsideFile));
        }
        finally
        {
            TryDeleteDirectory(tempDir);
        }
    }

    [Fact]
    public async Task ItShouldAllowDownloadDirectlyInsideAllowedDirectoryAsync()
    {
        // Arrange
        var tempDir = Path.Combine(Path.GetTempPath(), $"SessionsPythonPluginTests_{Guid.NewGuid():N}");
        Directory.CreateDirectory(tempDir);

        try
        {
            var responseContent = new byte[] { 1, 2, 3 };
            this._messageHandlerStub.ResponseToReturn = new HttpResponseMessage(HttpStatusCode.OK)
            {
                Content = new ByteArrayContent(responseContent),
            };

            var settings = new SessionsPythonSettings(
                sessionId: Guid.NewGuid().ToString(),
                endpoint: new Uri("http://localhost:8888"))
            {
                AllowedDomains = ["localhost"],
                AllowedDownloadDirectories = new[] { tempDir }
            };

            var plugin = new SessionsPythonPlugin(settings, this._httpClientFactory);
            var downloadPath = Path.Combine(tempDir, "download.txt");

            // Act
            var result = await plugin.DownloadFileAsync("test.txt", downloadPath);

            // Assert
            Assert.Equal(responseContent, result);
            Assert.Equal(responseContent, await File.ReadAllBytesAsync(downloadPath));
        }
        finally
        {
            TryDeleteDirectory(tempDir);
        }
    }

    [Fact]
    public async Task ItShouldDenyUploadWithDifferentPathCasingOnLinuxAsync()
    {
        if (!RuntimeInformation.IsOSPlatform(OSPlatform.Linux))
        {
            return;
        }

        // Arrange
        var tempDir = Path.Combine(Path.GetTempPath(), $"SessionsPythonPluginTests_{Guid.NewGuid():N}");
        var allowedDir = Path.Combine(tempDir, "Allowed");
        var disallowedDir = Path.Combine(tempDir, "allowed");
        Directory.CreateDirectory(allowedDir);
        Directory.CreateDirectory(disallowedDir);

        try
        {
            var disallowedFile = Path.Combine(disallowedDir, "secret.txt");
            await File.WriteAllTextAsync(disallowedFile, "secret");

            var settings = new SessionsPythonSettings(
                sessionId: Guid.NewGuid().ToString(),
                endpoint: new Uri("http://localhost:8888"))
            {
                EnableDangerousFileUploads = true,
                AllowedUploadDirectories = new[] { allowedDir }
            };

            var plugin = new SessionsPythonPlugin(settings, this._httpClientFactory);

            // Act & Assert
            var exception = await Assert.ThrowsAsync<InvalidOperationException>(
                () => plugin.UploadFileAsync("test.txt", disallowedFile));

            Assert.Contains("not within allowed directories", exception.Message);
            Assert.Null(this._messageHandlerStub.RequestUri);
        }
        finally
        {
            TryDeleteDirectory(tempDir);
        }
    }

    [Fact]
    public async Task ItShouldDenyUploadWithPathTraversalAsync()
    {
        // Arrange
        var settings = new SessionsPythonSettings(
            sessionId: Guid.NewGuid().ToString(),
            endpoint: new Uri("http://localhost:8888"))
        {
            EnableDangerousFileUploads = true,
            AllowedUploadDirectories = new[] { Path.GetDirectoryName(Path.GetFullPath(FileTestDataFilePath))! }
        };

        var plugin = new SessionsPythonPlugin(settings, this._httpClientFactory);

        // Attempt path traversal
        var traversalPath = Path.Combine(
            Path.GetDirectoryName(Path.GetFullPath(FileTestDataFilePath))!,
            "..",
            "..",
            "etc",
            "passwd");

        // Act & Assert
        var exception = await Assert.ThrowsAsync<InvalidOperationException>(
            () => plugin.UploadFileAsync("test.txt", traversalPath));

        Assert.Contains("not within allowed directories", exception.Message);
        Assert.Null(this._messageHandlerStub.RequestUri);
    }

    public void Dispose()
    {
        this._httpClient.Dispose();
        this._messageHandlerStub.Dispose();
    }

    private static void TryDeleteDirectory(string path)
    {
        try
        {
            Directory.Delete(path, recursive: true);
        }
        catch (IOException)
        {
        }
        catch (UnauthorizedAccessException)
        {
        }
    }

    private sealed class BlockingHttpMessageHandler(byte[] responseContent) : HttpMessageHandler
    {
        private readonly TaskCompletionSource _requestReceived =
            new(TaskCreationOptions.RunContinuationsAsynchronously);
        private readonly TaskCompletionSource _releaseResponse =
            new(TaskCreationOptions.RunContinuationsAsynchronously);

        internal Task RequestReceived => this._requestReceived.Task;

        internal void ReleaseResponse() => this._releaseResponse.TrySetResult();

        protected override async Task<HttpResponseMessage> SendAsync(
            HttpRequestMessage request,
            CancellationToken cancellationToken)
        {
            this._requestReceived.TrySetResult();
            await this._releaseResponse.Task.WaitAsync(cancellationToken);

            return new HttpResponseMessage(HttpStatusCode.OK)
            {
                Content = new ByteArrayContent(responseContent),
            };
        }
    }
}
