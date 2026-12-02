// Copyright (c) Microsoft. All rights reserved.

using System;
using System.Collections.Generic;
using System.Linq;

namespace Microsoft.SemanticKernel.Plugins.OpenApi;

internal sealed class RestApiParameterExclusions
{
    // Keep the original model instances so that members sharing an argument name remain distinct.
    public HashSet<RestApiParameter> Parameters { get; } = [];

    public HashSet<RestApiPayloadProperty> PayloadProperties { get; } = [];

    public bool Payload { get; set; }

    public bool ContentType { get; set; }

    public bool MatchesExcludedArgument(string argumentName) => this.Parameters.Any(parameter =>
        string.Equals(parameter.Name, argumentName, StringComparison.OrdinalIgnoreCase) ||
        string.Equals(parameter.ArgumentName, argumentName, StringComparison.OrdinalIgnoreCase));
}
