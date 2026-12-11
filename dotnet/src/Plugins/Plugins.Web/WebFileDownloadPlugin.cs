// Copyright (c) Microsoft. All rights reserved.

using System;
using System.Buffers;
using System.Collections.Generic;
using System.ComponentModel;
using System.IO;
using System.Net;
using System.Net.Http;
using System.Security;
using System.Threading;
using System.Threading.Tasks;
using Microsoft.Extensions.Logging;
using Microsoft.Extensions.Logging.Abstractions;
using Microsoft.SemanticKernel.Http;

namespace Microsoft.SemanticKernel.Plugins.Web;

/// <summary>
/// Plugin to download web files.
/// </summary>
/// <remarks>
/// <para>
/// This plugin is secure by default. Both <see cref="AllowedDomains"/> and <see cref="AllowedFolders"/>
/// must be explicitly configured before any downloads are permitted. By default, all domains and all
/// file paths are denied.
/// </para>
/// <para>
/// When exposing this plugin to an LLM via auto function calling, ensure that
/// <see cref="AllowedDomains"/> and <see cref="AllowedFolders"/> are restricted to trusted
/// values only. Unrestricted configuration may allow unintended downloads to
/// local paths.
/// </para>
/// <para>
/// The default HTTP client does not follow redirects to prevent bypassing the allow-list.
/// </para>
/// <para>
/// Only <c>http</c> and <c>https</c> URLs are allowed. Allowed hosts are resolved before each request
/// and non-public addresses are rejected unless <see cref="AllowPrivateNetworkAccess"/> is explicitly
/// enabled. The built-in client binds the connection to the validated addresses, and DNS failures are rejected.
/// </para>
/// </remarks>
public sealed class WebFileDownloadPlugin
{
    /// <summary>
    /// Plugin parameter: where to save file.
    /// </summary>
    public const string FilePathParamName = "filePath";

    /// <summary>
    /// Initializes a new instance of the <see cref="WebFileDownloadPlugin"/> class.
    /// </summary>
    /// <param name="loggerFactory">The <see cref="ILoggerFactory"/> to use for logging. If null, no logging will be performed.</param>
    public WebFileDownloadPlugin(ILoggerFactory? loggerFactory = null) :
        this(HttpClientProvider.GetValidatedNonRedirectingHttpClient(), loggerFactory, clientSupportsValidatedAddresses: true)
    {
    }

    /// <summary>
    /// Initializes a new instance of the <see cref="WebFileDownloadPlugin"/> class.
    /// </summary>
    /// <param name="httpClient">The HTTP client to use for making requests.</param>
    /// <param name="loggerFactory">The <see cref="ILoggerFactory"/> to use for logging. If null, no logging will be performed.</param>
    /// <remarks>
    /// <para>
    /// Prefer the constructor without an <see cref="HttpClient"/>. The built-in client does not follow redirects
    /// and connects only to addresses that the plugin has checked are public.
    /// </para>
    /// <para>
    /// Downloads with a custom client require <see cref="AllowPrivateNetworkAccess"/> to be set to <see langword="true"/>,
    /// because the plugin cannot verify how the client follows redirects or resolves host names. When it is enabled the
    /// plugin no longer checks addresses, so the client itself must enforce the network restrictions. Recommended settings:
    /// </para>
    /// <list type="bullet">
    /// <item><description>Set <c>AllowAutoRedirect = false</c> on the handler, so a redirect cannot reach a host outside <see cref="AllowedDomains"/>.</description></item>
    /// <item><description>Use a <c>SocketsHttpHandler.ConnectCallback</c> that resolves the host, rejects loopback, private, link-local,
    /// and other non-public addresses, and connects only to an address it has checked.</description></item>
    /// <item><description>Set <c>UseProxy = false</c>, or use only a proxy that enforces the same restrictions, because a
    /// <c>ConnectCallback</c> sees the proxy address rather than the destination address.</description></item>
    /// <item><description>Set <c>UseCookies = false</c>, so cookies are not shared between downloads.</description></item>
    /// <item><description>Set <see cref="HttpClient.Timeout"/> to a value suitable for the expected file sizes.</description></item>
    /// </list>
    /// </remarks>
    public WebFileDownloadPlugin(HttpClient httpClient, ILoggerFactory? loggerFactory = null) :
        this(httpClient, loggerFactory, clientSupportsValidatedAddresses: false)
    {
    }

    private WebFileDownloadPlugin(HttpClient httpClient, ILoggerFactory? loggerFactory, bool clientSupportsValidatedAddresses)
    {
        this._httpClient = httpClient;
        this._logger = loggerFactory?.CreateLogger(typeof(WebFileDownloadPlugin)) ?? NullLogger.Instance;
        this._clientSupportsValidatedAddresses = clientSupportsValidatedAddresses;
    }

    /// <summary>
    /// List of allowed domains to download from.
    /// </summary>
    /// <remarks>
    /// Defaults to an empty collection (no domains allowed). Must be explicitly populated
    /// with trusted domains before any downloads will succeed.
    /// HTTP redirects are not followed to prevent bypassing the allow-list.
    /// </remarks>
    public IEnumerable<string>? AllowedDomains
    {
        get => this._allowedDomains;
        set => this._allowedDomains = value is null ? null : new HashSet<string>(value, StringComparer.OrdinalIgnoreCase);
    }

    /// <summary>
    /// Gets or sets whether allowed domains may resolve to private, loopback, link-local,
    /// or other non-public addresses. Defaults to <see langword="false"/>.
    /// </summary>
    /// <remarks>
    /// Enable only for trusted internal endpoints. Domain restrictions still apply and
    /// the default HTTP client still rejects redirects.
    /// This must be enabled to download with a custom <see cref="HttpClient"/>. The client is then responsible
    /// for blocking non-public addresses; see <see cref="WebFileDownloadPlugin(HttpClient, ILoggerFactory)"/> for recommended settings.
    /// </remarks>
    public bool AllowPrivateNetworkAccess { get; set; }

    /// <summary>
    /// List of allowed folders to download to. Subdirectories of allowed folders are also permitted.
    /// </summary>
    /// <remarks>
    /// Defaults to an empty collection (no folders allowed). Must be explicitly populated
    /// with trusted directory paths before any downloads will succeed.
    /// Paths are canonicalized before validation to prevent directory traversal.
    /// </remarks>
    public IEnumerable<string>? AllowedFolders
    {
        get => this._allowedFolders;
        set => this._allowedFolders = value is null ? null : new HashSet<string>(value, StringComparer.OrdinalIgnoreCase);
    }

    /// <summary>
    /// Set to false to allow overwriting existing files.
    /// </summary>
    /// <remarks>
    /// Defaults to <c>true</c> (overwriting is disabled).
    /// </remarks>
    public bool DisableFileOverwrite { get; set; } = true;

    /// <summary>
    /// Set the maximum allowed download size.
    /// </summary>
    /// <remarks>
    /// Defaults to 10 MB.
    /// </remarks>
    public long MaximumDownloadSize { get; set; } = 10 * 1024 * 1024;

    /// <summary>
    /// Downloads a file to a local file path.
    /// </summary>
    /// <param name="url">URI of file to download</param>
    /// <param name="filePath">Path where to save file locally</param>
    /// <param name="cancellationToken">The token to use to request cancellation.</param>
    /// <returns>Task.</returns>
    /// <exception cref="KeyNotFoundException">Thrown when the location where to download the file is not provided</exception>
    [KernelFunction, Description("Downloads a file to local storage")]
    public async Task DownloadToFileAsync(
        [Description("URL of file to download")] Uri url,
        [Description("Path where to save file locally")] string filePath,
        CancellationToken cancellationToken = default)
    {
        this._logger.LogDebug($"{nameof(this.DownloadToFileAsync)} got called");
        this._logger.LogDebug("Sending GET request for {0}", url);

        if (!this.IsUriAllowed(url))
        {
            throw new InvalidOperationException("Downloading from the provided location is not allowed.");
        }

        if (!this.TryGetAllowedFilePath(filePath, out var expandedFilePath))
        {
            throw new InvalidOperationException("Downloading to the provided location is not allowed.");
        }

        if (this.DisableFileOverwrite && File.Exists(expandedFilePath))
        {
            throw new InvalidOperationException("Overwriting existing files is disabled.");
        }

        IPAddress[] validatedAddresses = [];
        if (!this.AllowPrivateNetworkAccess)
        {
            validatedAddresses = await PublicNetworkAddressValidator.ValidateAsync(
                url,
                configurationHint: $"To allow trusted internal endpoints, set {nameof(this.AllowPrivateNetworkAccess)} = true.",
                cancellationToken: cancellationToken).ConfigureAwait(false);

            if (!this._clientSupportsValidatedAddresses)
            {
                throw new InvalidOperationException(
                    $"Downloads require the built-in HTTP client when {nameof(this.AllowPrivateNetworkAccess)} is false. " +
                    "A custom client may follow redirects to unchecked destinations.");
            }
        }

        using HttpRequestMessage request = new(HttpMethod.Get, url);
#if NET
        if (validatedAddresses.Length > 0)
        {
            request.Options.Set(HttpClientProvider.ValidatedAddressesKey, validatedAddresses);
        }
#else
        if (validatedAddresses.Length > 0)
        {
            throw new PlatformNotSupportedException(
                $"Requests to hostnames with {nameof(this.AllowPrivateNetworkAccess)} set to false require a .NET target that supports binding HTTP connections to validated addresses.");
        }
#endif

        using HttpResponseMessage response = await this._httpClient.SendWithSuccessCheckAsync(request, HttpCompletionOption.ResponseHeadersRead, cancellationToken).ConfigureAwait(false);

        // Check the content length if provided
        if (response.Content.Headers.ContentLength.HasValue && response.Content.Headers.ContentLength.Value > this.MaximumDownloadSize)
        {
            throw new InvalidOperationException($"The file size exceeds the maximum allowed size of {this.MaximumDownloadSize} bytes.");
        }

        this._logger.LogDebug("Response received: {0}", response.StatusCode);

        var fileMode = this.DisableFileOverwrite ? FileMode.CreateNew : FileMode.Create;

        using Stream source = await response.Content.ReadAsStreamAndTranslateExceptionAsync(cancellationToken).ConfigureAwait(false);
        using FileStream destination = this.OpenDestination(expandedFilePath, fileMode);

        int bufferSize = 81920;
        byte[] buffer = ArrayPool<byte>.Shared.Rent(81920);
        try
        {
            long totalBytesWritten = 0;
            int bytesRead;
#if NET
            while ((bytesRead = await source.ReadAsync(buffer.AsMemory(0, bufferSize), cancellationToken).ConfigureAwait(false)) != 0)
#else
            while ((bytesRead = await source.ReadAsync(buffer, 0, bufferSize, cancellationToken).ConfigureAwait(false)) != 0)
#endif
            {
                if (totalBytesWritten + bytesRead > this.MaximumDownloadSize)
                {
                    throw new InvalidOperationException($"The file size exceeds the maximum allowed size of {this.MaximumDownloadSize} bytes.");
                }
#if NET
                await destination.WriteAsync(buffer.AsMemory(0, bytesRead), cancellationToken).ConfigureAwait(false);
#else
                await destination.WriteAsync(buffer, 0, bytesRead, cancellationToken).ConfigureAwait(false);
#endif
                totalBytesWritten += bytesRead;
            }
        }
        finally
        {
            ArrayPool<byte>.Shared.Return(buffer);
        }
    }

    #region private
    private readonly ILogger _logger;
    private readonly HttpClient _httpClient;
    private readonly bool _clientSupportsValidatedAddresses;
    private HashSet<string>? _allowedDomains = [];
    private HashSet<string>? _allowedFolders = [];

    private FileStream OpenDestination(string path, FileMode mode)
    {
        try
        {
            return SecureFileSystem.OpenWrite(path, this._allowedFolders, out _, mode, FileShare.None);
        }
        catch (SecureFileSystem.FileAlreadyExistsException ex)
        {
            throw new InvalidOperationException("Overwriting existing files is disabled.", ex);
        }
    }

    /// <summary>
    /// If a list of allowed domains has been provided, the host of the provided uri is checked
    /// to verify it is in the allowed domain list.
    /// </summary>
    private bool IsUriAllowed(Uri uri)
    {
        Verify.NotNull(uri);

        return (uri.Scheme == Uri.UriSchemeHttp || uri.Scheme == Uri.UriSchemeHttps)
            && this._allowedDomains is not null
            && this._allowedDomains.Count > 0
            && this._allowedDomains.Contains(uri.Host);
    }

    private static bool IsUncOrExtendedPath(string path) =>
        path.Length >= 2 &&
        (path[0] is '/' or '\\') &&
        (path[1] is '/' or '\\');

    /// <summary>
    /// If a list of allowed folder has been provided, the folder of the provided filePath is checked
    /// to verify it is in the allowed folder list. Paths are canonicalized before comparison.
    /// Subdirectories of allowed folders are also permitted.
    /// </summary>
    private bool TryGetAllowedFilePath(string path, out string canonicalPath)
    {
        Verify.NotNullOrWhiteSpace(path);

        // String-only normalization: expands environment variables and rejects UNC paths without touching the filesystem.
        canonicalPath = SecureFileSystem.NormalizePath(path, expandEnvironmentVariables: true);

        if (IsUncOrExtendedPath(canonicalPath))
        {
            throw new ArgumentException("Invalid file path, UNC paths are not supported.", nameof(path));
        }

        if (string.IsNullOrEmpty(Path.GetDirectoryName(canonicalPath)))
        {
            throw new ArgumentException("Invalid file path, a fully qualified file location must be specified.", nameof(path));
        }

        // Avoid probing the filesystem when no folders are allowed.
        if (this._allowedFolders is null || this._allowedFolders.Count == 0)
        {
            return false;
        }

        try
        {
            canonicalPath = PathUtilities.GetSafeFullPath(canonicalPath);
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException or InvalidOperationException or SecurityException)
        {
            // Caller-path resolution failures must not disclose filesystem details.
            return false;
        }

        var canonicalDir = Path.GetDirectoryName(canonicalPath);
        if (string.IsNullOrEmpty(canonicalDir))
        {
            throw new ArgumentException("Invalid file path, a fully qualified file location must be specified.", nameof(path));
        }

        foreach (var allowedFolder in this._allowedFolders)
        {
            var canonicalAllowed = PathUtilities.GetSafeFullPath(SecureFileSystem.NormalizePath(allowedFolder));
            var separator = Path.DirectorySeparatorChar.ToString();
            if (!canonicalAllowed.EndsWith(separator, PathUtilities.PathComparison))
            {
                canonicalAllowed += separator;
            }

            if (canonicalDir.StartsWith(canonicalAllowed, PathUtilities.PathComparison)
                || (canonicalDir + separator).Equals(canonicalAllowed, PathUtilities.PathComparison))
            {
                return true;
            }
        }

        return false;
    }
    #endregion
}
