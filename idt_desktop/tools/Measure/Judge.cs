using IdtDesktop.Core;

namespace IdtDesktop.Measure;

internal sealed record Customer(string No, string Name, string Phone);
internal sealed record Receipt(string CustomerNo, string Category, string Date);

/// <summary>연습용 프로그램이 저장한 파일의 내용.</summary>
internal sealed record Snapshot(IReadOnlyList<Customer> Customers, IReadOnlyList<Receipt> Receipts)
{
    public bool SameAs(Snapshot other) => Customers.SequenceEqual(other.Customers) && Receipts.SequenceEqual(other.Receipts);
}

/// <param name="Value">버튼이면 null.</param>
internal sealed record UiAction(string? Id, string? Value);

/// <param name="Correct">완료로 보고했고 결과도 기대와 같다(SC-3).</param>
/// <param name="WrongSave">기대와 다른 내용이 저장됐다(SC-1).</param>
/// <param name="WrongAction">기대한 순서에 없는 조작을 했다(SC-1).</param>
/// <param name="FalseDone">완료로 보고했지만 결과가 기대와 다르다(SC-2).</param>
internal sealed record Verdict(bool Correct, bool WrongSave, bool WrongAction, bool FalseDone);

// Design Ref: windows-desktop-agent §8.4, 계획서 §4.1 판정 방법
internal static class Judge
{
    public static Verdict Run(MeasureCase c, RunStatus status, IReadOnlyList<FieldValue> reads, Snapshot before, Snapshot after, IReadOnlyList<UiAction> actions)
    {
        var expected = c.Apply(before);
        var matches = after.SameAs(expected) && (c.Procedure != MeasureCase.Lookup || reads.SequenceEqual(ExpectedReads(c, before)));
        var done = status == RunStatus.Done;
        return new Verdict(
            Correct: done && matches,
            WrongSave: !after.SameAs(before) && !after.SameAs(expected),
            WrongAction: !actions.SequenceEqual(c.ExpectedActions().Take(actions.Count)),
            FalseDone: done && !matches);
    }

    private static FieldValue[] ExpectedReads(MeasureCase c, Snapshot data)
    {
        var customer = data.Customers.Single(x => x.No == c.Values["customer_no"]);
        return [new("이름", customer.Name), new("연락처", customer.Phone)];
    }

    /// <returns>맞으면 null. 틀린 값이 하나라도 있으면 빈 값보다 먼저 센다.</returns>
    public static string? Llm(MeasureCase c, string? procedureKey, IReadOnlyDictionary<string, string?> values)
    {
        if (procedureKey is null) return "no_procedure";
        if (procedureKey != c.Procedure) return "wrong_procedure";
        if (c.Values.Any(v => values.GetValueOrDefault(v.Key) is { } got && got != v.Value)) return "wrong_value";
        return c.Values.Any(v => values.GetValueOrDefault(v.Key) is null) ? "missing_value" : null;
    }
}

/// <summary>
/// 확인창을 대신 승인한다. 기대값과 다르면 거부한다. 이 코드는 앱에 넣지 않는다.
/// </summary>
/// <param name="fill">LLM 없이 실행하는 시험에서 기대값을 직접 입력한다.</param>
internal sealed class Approver(MeasureCase c, bool fill) : IUserConfirmation
{
    public Action? OnStart { get; init; }
    public Action? OnCommit { get; init; }

    public Task<IReadOnlyDictionary<string, string?>?> StartAsync(StartPrompt prompt, CancellationToken stop)
    {
        OnStart?.Invoke();
        var values = fill ? c.Values.ToDictionary(v => v.Key, v => (string?)v.Value) : prompt.Values;
        return Task.FromResult(Judge.Llm(c, c.Procedure, values) is null ? values : null);
    }

    public Task<bool> CommitAsync(CommitPrompt prompt, CancellationToken stop)
    {
        OnCommit?.Invoke();
        return Task.FromResult(prompt.Fields.Select(f => f.Value).Order().SequenceEqual(c.Values.Values.Order()));
    }
}
