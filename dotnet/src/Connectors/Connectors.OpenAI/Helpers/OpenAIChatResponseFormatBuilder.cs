// Copyright (c) Microsoft. All rights reserved.

using System;
using System.ClientModel.Primitives;
using System.Collections.Generic;
using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;
using OpenAI.Chat;

namespace Microsoft.SemanticKernel.Connectors.OpenAI;

/// <summary>
/// Helper class to build <see cref="ChatResponseFormat"/> object.
/// </summary>
internal static class OpenAIChatResponseFormatBuilder
{
    /// <summary>
    /// <see cref="Microsoft.Extensions.AI.AIJsonSchemaCreateOptions"/> for JSON schema format for structured outputs.
    /// </summary>
    private static readonly Microsoft.Extensions.AI.AIJsonSchemaCreateOptions s_jsonSchemaCreateOptions = new()
    {
        TransformOptions = new()
        {
            DisallowAdditionalProperties = true,
            RequireAllProperties = true,
            MoveDefaultKeywordToDescription = true,
        }
    };

    /// <summary>
    /// Gets instance of <see cref="ChatResponseFormat"/> object for JSON schema format for structured outputs from <see cref="JsonElement"/>.
    /// </summary>
    internal static ChatResponseFormat GetJsonSchemaResponseFormat(JsonElement responseFormatElement)
    {
        const string DefaultSchemaName = "JsonSchema";

        if (responseFormatElement.TryGetProperty("type", out var typeProperty) &&
            typeProperty.GetString()?.Equals("json_schema", StringComparison.Ordinal) is true &&
            responseFormatElement.TryGetProperty("json_schema", out var jsonSchemaProperty))
        {
            string schema = jsonSchemaProperty.TryGetProperty("schema", out var schemaProperty) ? schemaProperty.ToString() : throw new ArgumentException("Property 'schema' is not initialized in JSON schema response format.");
            string? schemaName = jsonSchemaProperty.TryGetProperty("name", out var nameProperty) ? nameProperty.GetString() : DefaultSchemaName;
            string? schemaDescription = jsonSchemaProperty.TryGetProperty("description", out var descriptionProperty) && descriptionProperty.ValueKind == JsonValueKind.String ? descriptionProperty.GetString() : null;
            bool? isStrict = jsonSchemaProperty.TryGetProperty("strict", out var isStrictProperty) && isStrictProperty.ValueKind == JsonValueKind.True ? true : null;

            BinaryData schemaBinaryData = new(Encoding.UTF8.GetBytes(schema));

            return ChatResponseFormat.CreateJsonSchemaFormat(schemaName, schemaBinaryData, schemaDescription, isStrict);
        }

        return ChatResponseFormat.CreateJsonSchemaFormat(
            DefaultSchemaName,
            new BinaryData(Encoding.UTF8.GetBytes(responseFormatElement.ToString())));
    }

    /// <summary>
    /// Gets instance of <see cref="ChatResponseFormat"/> object for JSON schema format for structured outputs from type.
    /// </summary>
    internal static ChatResponseFormat GetJsonSchemaResponseFormat(Type formatObjectType)
    {
        var type = formatObjectType.IsGenericType && formatObjectType.GetGenericTypeDefinition() == typeof(Nullable<>) ? Nullable.GetUnderlyingType(formatObjectType)! : formatObjectType;

        var schema = KernelJsonSchemaBuilder.Build(type, configuration: s_jsonSchemaCreateOptions);
        var schemaBinaryData = BinaryData.FromString(NormalizeGeneratedSchema(schema));

        var typeName = GetTypeName(type);

        return ChatResponseFormat.CreateJsonSchemaFormat(typeName, schemaBinaryData, jsonSchemaIsStrict: true);
    }

    /// <summary>
    /// Gets the <see cref="ChatResponseFormat"/> for a response format value when it is a strict JSON schema; otherwise, <see langword="null"/>.
    /// </summary>
    internal static ChatResponseFormat? GetStrictJsonSchemaResponseFormat(object? responseFormat)
    {
        switch (responseFormat)
        {
            case Type formatObjectType:
                // Type-based formats are always created as strict JSON schemas.
                return GetJsonSchemaResponseFormat(formatObjectType);

            case ChatResponseFormat formatObject:
                // ChatResponseFormat does not expose its strictness, so inspect its OpenAI wire representation.
                using (JsonDocument document = JsonDocument.Parse(ModelReaderWriter.Write(formatObject).ToMemory()))
                {
                    return IsStrictJsonSchema(document.RootElement) ? formatObject : null;
                }

            case JsonElement formatElement when IsStrictJsonSchema(formatElement):
                // Only well-formed strict envelopes are converted, so malformed values keep their existing behavior.
                return GetJsonSchemaResponseFormat(formatElement);

            default:
                return null;
        }
    }

    /// <summary>
    /// Normalizes local references in a generated schema to top-level $defs entries.
    /// </summary>
    internal static string NormalizeGeneratedSchema(KernelJsonSchema schema)
    {
        string schemaText = schema.ToString();
        if (!ContainsNestedReference(schema.RootElement))
        {
            return schemaText;
        }

        if (JsonNode.Parse(schemaText) is not JsonObject root)
        {
            return schemaText;
        }

        Dictionary<JsonNode, string> targets = new();
        List<(JsonObject Schema, string DefinitionName)> references = [];
        HashSet<string> usedDefinitionNames = new(StringComparer.Ordinal);

        if (root.TryGetPropertyValue("$defs", out JsonNode? existingDefinitions) && existingDefinitions is JsonObject definitions)
        {
            foreach (var definition in definitions)
            {
                usedDefinitionNames.Add(definition.Key);
            }
        }

        // Resolve every reference against the original tree before replacing any targets.
        CollectNestedReferences(root, root, targets, references, usedDefinitionNames);
        if (references.Count == 0)
        {
            return schemaText;
        }

        foreach (var (referenceSchema, definitionName) in references)
        {
            referenceSchema["$ref"] = GetDefinitionReference(definitionName);
        }

        // Process descendants before their ancestors so a moved parent references
        // independently moved child schemas instead of duplicating them.
        Dictionary<string, JsonNode> movedDefinitions = new(StringComparer.Ordinal);
        MoveReferenceTargets(root, targets, movedDefinitions);

        JsonObject topLevelDefinitions = GetOrCreateDefinitions(root);
        foreach (var definition in movedDefinitions)
        {
            topLevelDefinitions[definition.Key] = definition.Value;
        }

        return root.ToJsonString();
    }

    #region private

    /// <summary>
    /// Determines whether a JSON value is a <c>json_schema</c> response format envelope with a schema and <c>strict</c> set to <see langword="true"/>.
    /// </summary>
    private static bool IsStrictJsonSchema(JsonElement responseFormat) =>
        responseFormat.ValueKind == JsonValueKind.Object &&
        responseFormat.TryGetProperty("type", out JsonElement type) &&
        type.ValueKind == JsonValueKind.String &&
        type.ValueEquals("json_schema") &&
        responseFormat.TryGetProperty("json_schema", out JsonElement jsonSchema) &&
        jsonSchema.ValueKind == JsonValueKind.Object &&
        jsonSchema.TryGetProperty("schema", out _) &&
        jsonSchema.TryGetProperty("strict", out JsonElement strict) &&
        strict.ValueKind == JsonValueKind.True;

    /// <summary>
    /// Returns a type name concatenated with generic argument type names if they exist.
    /// </summary>
    private static string GetTypeName(Type type)
    {
        if (!type.IsGenericType)
        {
            return type.Name;
        }

        // If type is generic, base name is followed by ` character.
        string baseName = type.Name.Substring(0, type.Name.IndexOf('`'));

        Type[] typeArguments = type.GetGenericArguments();
        string argumentNames = string.Concat(Array.ConvertAll(typeArguments, GetTypeName));

        return $"{baseName}{argumentNames}";
    }

    private static bool ContainsNestedReference(JsonElement schema)
    {
        switch (schema.ValueKind)
        {
            case JsonValueKind.Object:
                if (schema.TryGetProperty("$ref", out JsonElement reference) &&
                    reference.ValueKind == JsonValueKind.String &&
                    TryGetNestedReferenceSegments(reference.GetString()!, out _))
                {
                    return true;
                }

                foreach (JsonProperty property in schema.EnumerateObject())
                {
                    if (ContainsNestedReference(property.Value))
                    {
                        return true;
                    }
                }

                break;

            case JsonValueKind.Array:
                foreach (JsonElement item in schema.EnumerateArray())
                {
                    if (ContainsNestedReference(item))
                    {
                        return true;
                    }
                }

                break;
        }

        return false;
    }

    private static void CollectNestedReferences(
        JsonNode? schema,
        JsonObject root,
        Dictionary<JsonNode, string> targets,
        List<(JsonObject Schema, string DefinitionName)> references,
        HashSet<string> usedDefinitionNames)
    {
        switch (schema)
        {
            case JsonObject schemaObject:
                if (schemaObject.TryGetPropertyValue("$ref", out JsonNode? referenceNode) &&
                    referenceNode?.GetValueKind() == JsonValueKind.String &&
                    TryGetNestedReferenceSegments(referenceNode.GetValue<string>(), out string[] segments) &&
                    ResolveJsonPointer(root, segments) is JsonNode target)
                {
                    if (!targets.TryGetValue(target, out string? definitionName))
                    {
                        definitionName = CreateDefinitionName(segments, usedDefinitionNames);
                        targets.Add(target, definitionName);
                    }

                    references.Add((schemaObject, definitionName));
                }

                foreach (var property in schemaObject)
                {
                    CollectNestedReferences(property.Value, root, targets, references, usedDefinitionNames);
                }

                break;

            case JsonArray schemaArray:
                foreach (JsonNode? item in schemaArray)
                {
                    CollectNestedReferences(item, root, targets, references, usedDefinitionNames);
                }

                break;
        }
    }

    private static JsonNode? MoveReferenceTargets(JsonNode? schema, Dictionary<JsonNode, string> targets, Dictionary<string, JsonNode> definitions)
    {
        switch (schema)
        {
            case JsonObject schemaObject:
                foreach (var property in new List<KeyValuePair<string, JsonNode?>>(schemaObject))
                {
                    JsonNode? replacement = MoveReferenceTargets(property.Value, targets, definitions);
                    if (!ReferenceEquals(replacement, property.Value))
                    {
                        schemaObject[property.Key] = replacement;
                    }
                }

                break;

            case JsonArray schemaArray:
                for (int i = 0; i < schemaArray.Count; i++)
                {
                    JsonNode? replacement = MoveReferenceTargets(schemaArray[i], targets, definitions);
                    if (!ReferenceEquals(replacement, schemaArray[i]))
                    {
                        schemaArray[i] = replacement;
                    }
                }

                break;
        }

        if (schema is not null && targets.TryGetValue(schema, out string? definitionName))
        {
            definitions[definitionName] = schema.DeepClone();
            return new JsonObject { ["$ref"] = GetDefinitionReference(definitionName) };
        }

        return schema;
    }

    private static bool TryGetNestedReferenceSegments(string reference, out string[] segments)
    {
        segments = [];
        if (!reference.StartsWith("#", StringComparison.Ordinal))
        {
            return false;
        }

        // RFC 6901 URI fragment representation: decode the fragment before splitting
        // pointer tokens, then unescape ~1 and ~0 in each token.
        string pointer = Uri.UnescapeDataString(reference.Substring(1));
        if (!pointer.StartsWith("/", StringComparison.Ordinal))
        {
            return false;
        }

        segments = Array.ConvertAll(pointer.Substring(1).Split('/'), UnescapeJsonPointerSegment);
        return segments.Length != 2 ||
            (!StringComparer.Ordinal.Equals(segments[0], "$defs") && !StringComparer.Ordinal.Equals(segments[0], "definitions"));
    }

    private static JsonObject GetOrCreateDefinitions(JsonObject root)
    {
        if (root.TryGetPropertyValue("$defs", out JsonNode? definitionsNode) && definitionsNode is JsonObject definitions)
        {
            return definitions;
        }

        definitions = [];
        root["$defs"] = definitions;

        return definitions;
    }

    private static JsonNode? ResolveJsonPointer(JsonNode root, string[] segments)
    {
        JsonNode? current = root;

        foreach (string segment in segments)
        {
            switch (current)
            {
                case JsonObject currentObject when currentObject.TryGetPropertyValue(segment, out JsonNode? propertyValue):
                    current = propertyValue;
                    break;

                case JsonArray currentArray when int.TryParse(segment, out int index) &&
                    StringComparer.Ordinal.Equals(index.ToString(System.Globalization.CultureInfo.InvariantCulture), segment) &&
                    index >= 0 && index < currentArray.Count:
                    current = currentArray[index];
                    break;

                default:
                    return null;
            }
        }

        return current;
    }

    private static string CreateDefinitionName(string[] segments, HashSet<string> usedDefinitionNames)
    {
        StringBuilder nameBuilder = new();

        foreach (string segment in segments)
        {
            if (StringComparer.Ordinal.Equals(segment, "properties"))
            {
                continue;
            }

            bool capitalizeNext = true;
            foreach (char character in segment)
            {
                if (!char.IsLetterOrDigit(character))
                {
                    capitalizeNext = true;
                    continue;
                }

                nameBuilder.Append(capitalizeNext ? char.ToUpperInvariant(character) : character);
                capitalizeNext = false;
            }
        }

        string baseName = nameBuilder.Length > 0 ? nameBuilder.ToString() : "SchemaDefinition";
        string name = baseName;
        int suffix = 2;

        while (!usedDefinitionNames.Add(name))
        {
            name = $"{baseName}{suffix++}";
        }

        return name;
    }

    private static string GetDefinitionReference(string definitionName)
        => $"#/$defs/{Uri.EscapeDataString(definitionName.Replace("~", "~0").Replace("/", "~1"))}";

    private static string UnescapeJsonPointerSegment(string segment)
        => segment.Replace("~1", "/").Replace("~0", "~");

    #endregion
}
