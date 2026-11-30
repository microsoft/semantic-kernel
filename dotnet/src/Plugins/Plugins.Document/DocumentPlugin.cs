// Copyright (c) Microsoft. All rights reserved.

using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.IO;
using System.Security;
using System.Threading;
using System.Threading.Tasks;
using Microsoft.Extensions.Logging;
using Microsoft.Extensions.Logging.Abstractions;
using Microsoft.SemanticKernel.Plugins.Document.FileSystem;

namespace Microsoft.SemanticKernel.Plugins.Document;

//**********************************************************************************************************************
// EXAMPLE USAGE
// Option #1: as a standalone C# function
//
// DocumentPlugin documentPlugin = new(new WordDocumentConnector(), new LocalDriveConnector());
// string filePath = "PATH_TO_DOCX_FILE.docx";
// string text = await documentPlugin.ReadTextAsync(filePath);
// Console.WriteLine(text);
//
//
// Option #2: with the Semantic Kernel
//
// DocumentPlugin documentPlugin = new(new WordDocumentConnector(), new LocalDriveConnector());
// string filePath = "PATH_TO_DOCX_FILE.docx";
// ISemanticKernel kernel = SemanticKernel.Build();
// var result = await kernel.RunAsync(
//      filePath,
//      documentPlugin.ReadTextAsync);
// Console.WriteLine(result);
//**********************************************************************************************************************

/// <summary>
/// Plugin for interacting with documents (e.g. Microsoft Word)
/// </summary>
/// <remarks>
/// <para>
/// This plugin is secure by default. <see cref="AllowedDirectories"/> must be explicitly configured
/// before any file operations are permitted. By default, all file paths are denied.
/// </para>
/// <para>
/// When exposing this plugin to an LLM via auto function calling, ensure that
/// <see cref="AllowedDirectories"/> is restricted to trusted values only.
/// </para>
/// </remarks>
public sealed class DocumentPlugin
{
    private readonly IDocumentConnector _documentConnector;
    private readonly IFileSystemConnector _fileSystemConnector;
    private readonly ILogger _logger;

    /// <summary>
    /// Initializes a new instance of the <see cref="DocumentPlugin"/> class.
    /// </summary>
    /// <param name="documentConnector">Document connector</param>
    /// <param name="fileSystemConnector">File system connector</param>
    /// <param name="loggerFactory">The <see cref="ILoggerFactory"/> to use for logging. If null, no logging will be performed.</param>
    public DocumentPlugin(IDocumentConnector documentConnector, IFileSystemConnector fileSystemConnector, ILoggerFactory? loggerFactory = null)
    {
        this._documentConnector = documentConnector ?? throw new ArgumentNullException(nameof(documentConnector));
        this._fileSystemConnector = fileSystemConnector ?? throw new ArgumentNullException(nameof(fileSystemConnector));
        this._logger = loggerFactory?.CreateLogger(typeof(DocumentPlugin)) ?? NullLogger.Instance;
    }

    /// <summary>
    /// List of allowed directories for file operations. Subdirectories of allowed directories are also permitted.
    /// </summary>
    /// <remarks>
    /// Defaults to an empty collection (no directories allowed). Must be explicitly populated
    /// with trusted directory paths before any file operations will succeed.
    /// Paths are canonicalized before validation to prevent directory traversal.
    /// </remarks>
    public IEnumerable<string>? AllowedDirectories
    {
        get => this._allowedDirectories;
        set => this._allowedDirectories = value is null ? null : new HashSet<string>(value, StringComparer.OrdinalIgnoreCase);
    }

    /// <summary>
    /// Read all text from a document, using the filePath argument as the file path.
    /// </summary>
    [KernelFunction, Description("Read all text from a document")]
    public async Task<string> ReadTextAsync(
        [Description("Path to the file to read")] string filePath,
        CancellationToken cancellationToken = default)
    {
        if (!this.TryGetAllowedFilePath(filePath, out var canonicalPath))
        {
            throw new InvalidOperationException("Reading from the provided location is not allowed.");
        }

        this._logger.LogDebug("Reading text from {0}", canonicalPath);

        using var stream = await this._fileSystemConnector.GetFileContentStreamAsync(
            canonicalPath, this._allowedDirectories!, cancellationToken).ConfigureAwait(false);
        return this._documentConnector.ReadText(stream);
    }

    /// <summary>
    /// Append the text specified by the text argument to a document. If the document doesn't exist, it will be created.
    /// </summary>
    [KernelFunction, Description("Append text to a document. If the document doesn't exist, it will be created.")]
    public async Task AppendTextAsync(
        [Description("Text to append")] string text,
        [Description("Destination file path")] string filePath,
        CancellationToken cancellationToken = default)
    {
        if (!this.TryGetAllowedFilePath(filePath, out var canonicalPath))
        {
            throw new InvalidOperationException("Writing to the provided location is not allowed.");
        }

        var opened = await this._fileSystemConnector.OpenUpdateAsync(
            canonicalPath, this._allowedDirectories!, cancellationToken).ConfigureAwait(false);
        using var stream = opened.Stream;
        if (opened.Created)
        {
            this._logger.LogDebug("File does not exist. Creating file at {0}", canonicalPath);
            this._documentConnector.Initialize(stream);
        }

        this._logger.LogDebug("Writing text to {0}", canonicalPath);
        this._documentConnector.AppendText(stream, text);
    }

    #region private
    private HashSet<string>? _allowedDirectories = [];

    /// <summary>
    /// Expands environment variables, resolves the path to its canonical form and checks whether it
    /// falls within one of the allowed directories. Subdirectories of allowed directories are also permitted.
    /// The connector must still enforce the allowed directories when opening the file.
    /// </summary>
    private bool TryGetAllowedFilePath(string path, out string canonicalPath)
    {
        // String-only normalization: expands environment variables and rejects UNC paths without touching the filesystem.
        canonicalPath = SecureFileSystem.NormalizePath(path, expandEnvironmentVariables: true);

        if (string.IsNullOrEmpty(Path.GetDirectoryName(canonicalPath)))
        {
            throw new ArgumentException("Invalid file path, a fully qualified file location must be specified.", nameof(path));
        }

        // Avoid probing the filesystem when no directories are allowed.
        if (this._allowedDirectories is null || this._allowedDirectories.Count == 0)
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

        var directoryPath = Path.GetDirectoryName(canonicalPath);
        if (string.IsNullOrEmpty(directoryPath))
        {
            throw new ArgumentException("Invalid file path, a fully qualified file location must be specified.", nameof(path));
        }

        foreach (var allowedDirectory in this._allowedDirectories)
        {
            var canonicalAllowed = PathUtilities.GetSafeFullPath(SecureFileSystem.NormalizePath(allowedDirectory));
            var separator = Path.DirectorySeparatorChar.ToString();
            if (!canonicalAllowed.EndsWith(separator, PathUtilities.PathComparison))
            {
                canonicalAllowed += separator;
            }

            if (directoryPath.StartsWith(canonicalAllowed, PathUtilities.PathComparison)
                || (directoryPath + separator).Equals(canonicalAllowed, PathUtilities.PathComparison))
            {
                return true;
            }
        }

        return false;
    }
    #endregion
}
