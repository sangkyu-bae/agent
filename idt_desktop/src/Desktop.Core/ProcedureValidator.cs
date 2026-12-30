using System.Text.RegularExpressions;

namespace IdtDesktop.Core;

// Design Ref: windows-desktop-agent §3.2 R1~R6 — 백엔드가 검사한 절차도 PC 가 다시 검사한다.
public static partial class ProcedureValidator
{
    public const int MaxSteps = 50;
    public const int MaxTimeoutSeconds = 60;
    public const int MaxPatternLength = 200;

    [GeneratedRegex(@"^[a-z][a-z0-9_]*\z")]
    private static partial Regex ParamName();

    public static IReadOnlyList<Violation> Validate(Procedure procedure)
    {
        var found = new List<Violation>();
        CheckParams(procedure.Params, found);
        if (procedure.Steps.Count is 0 or > MaxSteps)
            found.Add(new("R5", null, $"단계는 1~{MaxSteps}개여야 한다"));

        var names = procedure.Params.Select(p => p.Name).ToHashSet();
        CheckNoBrace(null, found, procedure.Target.Process, procedure.Target.Window);
        for (var i = 0; i < procedure.Steps.Count; i++)
        {
            CheckFields(procedure.Steps[i], i + 1, found);
            CheckPlaceholders(procedure.Steps[i], i + 1, names, found);
        }
        CheckConfirmSteps(procedure.Steps, found);
        return found;
    }

    private static void CheckParams(IReadOnlyList<ParamSpec> specs, List<Violation> found)
    {
        if (specs.Select(p => p.Name).Distinct().Count() != specs.Count)
            found.Add(new("R2", null, "입력값 이름이 겹친다"));
        foreach (var p in specs)
        {
            if (!ParamName().IsMatch(p.Name)) found.Add(new("R2", null, $"입력값 이름 형식: {p.Name}"));
            if (p.Type == ParamType.Enum && p.Options is not { Count: > 0 })
                found.Add(new("R1", null, $"{p.Name}: options 가 필요하다"));
            if (p.Pattern is not null && !IsPattern(p.Pattern))
                found.Add(new("R6", null, $"{p.Name}: pattern 을 해석할 수 없거나 너무 길다"));
        }
    }

    private static bool IsPattern(string pattern)
    {
        if (pattern.Length > MaxPatternLength) return false;
        try { _ = new Regex(pattern); return true; }
        catch (ArgumentException) { return false; }
    }

    private static void CheckFields(Step s, int n, List<Violation> found)
    {
        if (s.TimeoutSeconds is < 1 or > MaxTimeoutSeconds)
            found.Add(new("R5", n, $"timeout_seconds 는 1~{MaxTimeoutSeconds}"));

        Field("window", s.Window, s.Op == StepOp.Window);
        Field("value", s.Value, s.Op == StepOp.SetValue);
        Field("item", s.Item, s.Op == StepOp.Select);
        Field("label", s.Label, s.Op == StepOp.Read);
        Field("equals", s.ExpectedText, s.Op == StepOp.Expect);
        if (s.Confirm is not null && s.Op != StepOp.Invoke) found.Add(new("R1", n, "confirm 은 invoke 에만 쓴다"));

        if (s.Op == StepOp.Window && s.Target is not null) found.Add(new("R1", n, "window 에는 target 을 쓰지 않는다"));
        // 종류만으로는 어떤 요소인지 알 수 없으므로 이름이나 ID 를 요구한다.
        if (s.Op != StepOp.Window && string.IsNullOrWhiteSpace(s.Target?.AutomationId) && string.IsNullOrWhiteSpace(s.Target?.Name))
            found.Add(new("R3", n, "target 에 automation_id 나 name 이 필요하다"));

        void Field(string name, string? value, bool expected)
        {
            if (value is null == expected) found.Add(new("R1", n, expected ? $"{name} 이 필요하다" : $"{name} 을 쓸 수 없다"));
        }
    }

    private static void CheckPlaceholders(Step s, int n, HashSet<string> names, List<Violation> found)
    {
        foreach (var text in new[] { s.Value, s.Item, s.ExpectedText }.OfType<string>())
        {
            if (Template.HasStrayBrace(text)) found.Add(new("R2", n, "짝이 맞지 않는 중괄호"));
            foreach (var name in Template.Names(text).Where(x => !names.Contains(x)))
                found.Add(new("R2", n, $"선언하지 않은 입력값: {name}"));
        }
        CheckNoBrace(n, found, s.Window, s.Label, s.Target?.AutomationId, s.Target?.Name);
    }

    // 입력값이 조작 대상을 바꾸지 못하게 한다.
    private static void CheckNoBrace(int? n, List<Violation> found, params string?[] texts)
    {
        if (texts.OfType<string>().Any(t => t.AsSpan().ContainsAny('{', '}')))
            found.Add(new("R2", n, "이 필드에는 입력값을 쓸 수 없다"));
    }

    private static void CheckConfirmSteps(IReadOnlyList<Step> steps, List<Violation> found)
    {
        for (var i = 0; i < steps.Count; i++)
        {
            if (steps[i] is not { Op: StepOp.Invoke, Confirm: true }) continue;
            if (!steps.Take(i).Any(s => s.Op == StepOp.Expect)) found.Add(new("R4", i + 1, "앞에 expect 가 필요하다"));
            if (!steps.Skip(i + 1).Any(s => s.Op == StepOp.Expect)) found.Add(new("R4", i + 1, "뒤에 expect 가 필요하다"));
        }
    }
}
