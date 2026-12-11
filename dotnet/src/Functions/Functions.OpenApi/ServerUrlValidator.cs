// Copyright (c) Microsoft. All rights reserved.

using System;
using System.Collections.Generic;
using System.Net;
using System.Threading;
using System.Threading.Tasks;
using Microsoft.SemanticKernel.Http;

namespace Microsoft.SemanticKernel.Plugins.OpenApi;

/// <summary>
/// Classifies URLs against a <see cref="RestApiOperationServerUrlValidationOptions"/> policy
/// to prevent Server-Side Request Forgery (SSRF) via untrusted OpenAPI server URLs.
/// </summary>
internal static class ServerUrlValidator
{
    private const string ImplicitAllowedScheme = "https";

    /// <summary>
    /// Validates the given URL against the supplied policy and throws
    /// <see cref="InvalidOperationException"/> if the URL is not permitted.
    /// </summary>
    /// <param name="url">The fully resolved request URL to validate.</param>
    /// <param name="options">The validation policy. If <see langword="null"/>, the secure
    /// default policy (https-only and private/loopback/link-local IPs blocked) is applied.</param>
    /// <param name="dnsResolver">Optional DNS resolver for testing. When <see langword="null"/>,
    /// <see cref="Dns.GetHostAddressesAsync(string)"/> is used.</param>
    /// <param name="cancellationToken">Cancellation token for the asynchronous DNS resolution.</param>
    /// <returns>The validated DNS addresses to bind to the connection, or an empty array when DNS validation is bypassed.</returns>
    /// <exception cref="PlatformNotSupportedException">The URL has a hostname that must be validated,
    /// and the current target cannot bind HTTP connections to validated addresses.</exception>
    public static async Task<IPAddress[]> ValidateAsync(
        Uri url,
        RestApiOperationServerUrlValidationOptions? options,
        Func<string, CancellationToken, Task<IPAddress[]>>? dnsResolver = null,
        CancellationToken cancellationToken = default)
    {
        if (url is null)
        {
            throw new ArgumentNullException(nameof(url));
        }

        // Treat null as a default-constructed instance so protection is on by default.
        options ??= new RestApiOperationServerUrlValidationOptions();

        // 1. Explicit allow: a matching AllowedBaseUrls entry bypasses the implicit gates.
        if (TryMatchAllowedBaseUrl(url, options.AllowedBaseUrls))
        {
            return [];
        }

        // If the caller set AllowedBaseUrls and the URL didn't match, reject before further
        // checks so the failure message points the developer at the right knob.
        if (options.AllowedBaseUrls is { Count: > 0 })
        {
            throw new InvalidOperationException(
                $"The request URI '{url}' is not allowed. It does not match any of the allowed base URLs.");
        }

        // 2. Implicit scheme gate: only https is allowed by default.
        if (!string.Equals(url.Scheme, ImplicitAllowedScheme, StringComparison.OrdinalIgnoreCase))
        {
            throw new InvalidOperationException(
                $"The request URI scheme '{url.Scheme}' is not allowed. " +
                $"Only '{ImplicitAllowedScheme}' is permitted by default. " +
                "To allow this URL, add it to " +
                $"{nameof(RestApiOperationServerUrlValidationOptions)}.{nameof(RestApiOperationServerUrlValidationOptions.AllowedBaseUrls)}.");
        }

        // 3. Implicit private-IP gate.
        if (options.AllowPrivateNetworkAccess)
        {
            return [];
        }

#if !NET
        // This target cannot bind the connection to the addresses validated below, and the
        // HTTP client would resolve the hostname again when sending the request.
        if (url.HostNameType is not (UriHostNameType.IPv4 or UriHostNameType.IPv6))
        {
            throw new PlatformNotSupportedException(
                $"The request URI '{url}' is not allowed: requests to hostnames require a .NET target that supports " +
                "binding HTTP connections to validated addresses. To allow this URL, add it to " +
                $"{nameof(RestApiOperationServerUrlValidationOptions)}.{nameof(RestApiOperationServerUrlValidationOptions.AllowedBaseUrls)} " +
                $"or set {nameof(RestApiOperationServerUrlValidationOptions)}.{nameof(RestApiOperationServerUrlValidationOptions.AllowPrivateNetworkAccess)} = true.");
        }
#endif

        return await PublicNetworkAddressValidator.ValidateAsync(
            url,
            dnsResolver,
            "To allow this URL, add it to " +
            $"{nameof(RestApiOperationServerUrlValidationOptions)}.{nameof(RestApiOperationServerUrlValidationOptions.AllowedBaseUrls)} " +
            $"or set {nameof(RestApiOperationServerUrlValidationOptions)}.{nameof(RestApiOperationServerUrlValidationOptions.AllowPrivateNetworkAccess)} = true.",
            cancellationToken).ConfigureAwait(false);
    }

    private static bool TryMatchAllowedBaseUrl(Uri url, IReadOnlyList<Uri>? allowedBaseUrls)
    {
        if (allowedBaseUrls is not { Count: > 0 })
        {
            return false;
        }

        // Dot-segments (raw or percent-encoded, e.g. "..%2f") may be resolved by downstream
        // servers or proxies and escape the allowed path, so such URLs never match.
        if (RestApiOperation.ContainsDotSegment(url.AbsolutePath))
        {
            return false;
        }

        var urlPath = NormalizePercentEncodingCase(url.AbsolutePath);

        foreach (var baseUrl in allowedBaseUrls)
        {
            if (baseUrl is null)
            {
                continue;
            }

            // Scheme, host, and port must all match for the explicit allow to apply.
            if (!string.Equals(url.Scheme, baseUrl.Scheme, StringComparison.OrdinalIgnoreCase) ||
                !string.Equals(url.Host, baseUrl.Host, StringComparison.OrdinalIgnoreCase) ||
                url.Port != baseUrl.Port)
            {
                continue;
            }

            // Paths are case-sensitive (RFC 3986 section 6.2.2.1), so compare them ordinally.
            var baseUrlPath = NormalizePercentEncodingCase(baseUrl.AbsolutePath);
            var baseUrlWithSlash = baseUrlPath.EndsWith("/", StringComparison.Ordinal)
                ? baseUrlPath
                : baseUrlPath + "/";

            if (string.Equals(urlPath, baseUrlPath, StringComparison.Ordinal) ||
                urlPath.StartsWith(baseUrlWithSlash, StringComparison.Ordinal))
            {
                return true;
            }
        }

        return false;
    }

    /// <summary>
    /// Uppercases the hex digits of percent-encoded triplets (e.g. "%2f" to "%2F") so that
    /// equivalent encodings compare equal (RFC 3986 section 6.2.2.1). Nothing is decoded, so
    /// reserved characters such as an encoded "/" stay distinct from the literal separator.
    /// </summary>
    private static string NormalizePercentEncodingCase(string path)
    {
        if (path.IndexOf('%') < 0)
        {
            return path;
        }

        var chars = path.ToCharArray();
        for (int i = 0; i + 2 < chars.Length; i++)
        {
            if (chars[i] == '%' && IsHexDigit(chars[i + 1]) && IsHexDigit(chars[i + 2]))
            {
                chars[i + 1] = char.ToUpperInvariant(chars[i + 1]);
                chars[i + 2] = char.ToUpperInvariant(chars[i + 2]);
                i += 2;
            }
        }

        return new string(chars);
    }

    private static bool IsHexDigit(char c) =>
        (c >= '0' && c <= '9') || (c >= 'a' && c <= 'f') || (c >= 'A' && c <= 'F');
}
