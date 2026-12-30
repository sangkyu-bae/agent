using System.Text.Json;
using System.Text.Json.Serialization;

namespace IdtDesktop.Core;

// Design Ref: windows-desktop-agent §3.1 — 백엔드와 같은 JSON. 모르는 필드와 동작은 읽는 단계에서 거부한다.

public enum StepOp { Window, SetValue, Select, Invoke, Read, Expect }

public enum ParamType { String, Date, Enum }

public enum TargetControlType { Button, CheckBox, ComboBox, Edit, List, ListItem, MenuItem, RadioButton, TabItem, Text }

public sealed record Procedure
{
    public required ProcedureTarget Target { get; init; }
    public required IReadOnlyList<ParamSpec> Params { get; init; }
    public required IReadOnlyList<Step> Steps { get; init; }
}

public sealed record ProcedureTarget
{
    public required string Process { get; init; }
    public required string Window { get; init; }
}

public sealed record ParamSpec
{
    public required string Name { get; init; }
    public required string Label { get; init; }
    public required ParamType Type { get; init; }
    public string? Pattern { get; init; }
    public IReadOnlyList<string>? Options { get; init; }
    public required bool Required { get; init; }

    /// <summary>값이 요청문에 실제로 있어야 하는가. LLM 결과를 받는 백엔드가 검사한다.</summary>
    public bool MustAppear { get; init; }
}

public sealed record TargetSpec
{
    public string? AutomationId { get; init; }
    public string? Name { get; init; }
    public TargetControlType? ControlType { get; init; }
}

public sealed record Step
{
    public const int DefaultTimeoutSeconds = 10;

    public required StepOp Op { get; init; }
    public TargetSpec? Target { get; init; }
    public string? Window { get; init; }
    public string? Value { get; init; }
    public string? Item { get; init; }
    public string? Label { get; init; }

    [JsonPropertyName("equals")]
    public string? ExpectedText { get; init; }

    public bool? Confirm { get; init; }
    public int TimeoutSeconds { get; init; } = DefaultTimeoutSeconds;
}

public static class ProcedureJson
{
    internal static readonly JsonSerializerOptions Options = new()
    {
        PropertyNamingPolicy = JsonNamingPolicy.SnakeCaseLower,
        UnmappedMemberHandling = JsonUnmappedMemberHandling.Disallow,
        RespectNullableAnnotations = true,
        AllowDuplicateProperties = false,
        Converters = { new JsonStringEnumConverter(JsonNamingPolicy.SnakeCaseLower, allowIntegerValues: false) },
    };

    public static Procedure Parse(string json) => Read<Procedure>(json);

    public static ParamSpec ParseParam(string json) => Read<ParamSpec>(json);

    private static T Read<T>(string json)
    {
        try
        {
            return JsonSerializer.Deserialize<T>(json, Options) ?? throw new JsonException("null");
        }
        catch (JsonException e)
        {
            throw new InvalidProcedureException([new Violation("R1", null, $"형식 오류: {e.Path}")]);
        }
    }
}

/// <param name="Step">1부터 시작하는 단계 번호. 절차 전체의 문제면 null.</param>
public sealed record Violation(string Rule, int? Step, string Message);

public sealed class InvalidProcedureException(IReadOnlyList<Violation> violations)
    : Exception(string.Join("; ", violations.Select(v => $"{v.Rule}({v.Step}): {v.Message}")))
{
    public IReadOnlyList<Violation> Violations { get; } = violations;
}
