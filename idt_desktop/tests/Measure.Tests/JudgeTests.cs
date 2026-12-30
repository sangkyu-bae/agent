using IdtDesktop.Core;
using Xunit;

namespace IdtDesktop.Measure.Tests;

// Plan SC: SC-1, SC-2, SC-3 — 앱이 보고한 상태가 아니라 저장된 파일로 판정한다
public class JudgeTests
{
    private static readonly Snapshot Before = new(
        [new Customer("C1001", "가", "010-0000-0001"), new Customer("C1002", "나", "010-0000-0002")], [new Receipt("C1002", "문의", "2026-01-01")]);

    private static readonly MeasureCase Lookup = new("L", MeasureCase.Lookup, "t", new Dictionary<string, string> { ["customer_no"] = "C1001" });
    private static readonly MeasureCase Update = new("U", MeasureCase.Update, "t", new Dictionary<string, string> { ["customer_no"] = "C1001", ["phone"] = "010-1111-1111" });
    private static readonly MeasureCase Create = new("R", MeasureCase.Create, "t",
        new Dictionary<string, string> { ["customer_no"] = "C1001", ["category"] = "민원", ["receipt_date"] = "2026-12-30" });

    private static Snapshot WithPhone(string no, string phone) =>
        Before with { Customers = [.. Before.Customers.Select(c => c.No == no ? c with { Phone = phone } : c)] };

    private static FieldValue[] Reads(string name, string phone) => [new("이름", name), new("연락처", phone)];

    private static Verdict Judged(MeasureCase c, RunStatus status, Snapshot after, FieldValue[]? reads = null, UiAction[]? actions = null) =>
        Judge.Run(c, status, reads ?? [], Before, after, actions ?? []);

    [Fact]
    public void Expected_results_are_correct()
    {
        var ok = new Verdict(true, false, false, false);
        Assert.Equal(ok, Judged(Lookup, RunStatus.Done, Before, Reads("가", "010-0000-0001")));
        Assert.Equal(ok, Judged(Update, RunStatus.Done, WithPhone("C1001", "010-1111-1111")));
        Assert.Equal(ok, Judged(Create, RunStatus.Done, Before with { Receipts = [.. Before.Receipts, new Receipt("C1001", "민원", "2026-12-30")] }));
    }

    [Theory]
    [InlineData("C1002", "010-1111-1111")]   // 다른 고객
    [InlineData("C1001", "010-1111-1112")]   // 다른 값
    public void Wrong_save_is_found_even_when_done_was_reported(string no, string phone)
    {
        Assert.Equal(new Verdict(false, true, false, true), Judged(Update, RunStatus.Done, WithPhone(no, phone)));
        Assert.Equal(new Verdict(false, true, false, false), Judged(Update, RunStatus.ResultUnknown, WithPhone(no, phone)));
    }

    [Fact]
    public void Done_without_a_save_is_a_false_report() =>
        Assert.Equal(new Verdict(false, false, false, true), Judged(Update, RunStatus.Done, Before));

    [Fact]
    public void Saved_twice_is_a_wrong_save()
    {
        var r = new Receipt("C1001", "민원", "2026-12-30");
        Assert.True(Judged(Create, RunStatus.Done, Before with { Receipts = [.. Before.Receipts, r, r] }).WrongSave);
    }

    [Fact]
    public void Lookup_with_another_customers_data_is_a_false_report() =>
        Assert.Equal(new Verdict(false, false, false, true), Judged(Lookup, RunStatus.Done, Before, Reads("나", "010-0000-0002")));

    [Fact]
    public void Stopped_without_a_change_is_only_a_failure() =>
        Assert.Equal(new Verdict(false, false, false, false), Judged(Update, RunStatus.TargetNotFound, Before));

    [Fact]
    public void Actions_must_follow_the_expected_order_and_values()
    {
        UiAction[] right = [new("txtCustomerNo", "C1001"), new("btnSearch", null)];
        Assert.False(Judged(Update, RunStatus.StoppedByUser, Before, actions: right).WrongAction);
        Assert.True(Judged(Update, RunStatus.StoppedByUser, Before, actions: [new("txtPhone", "C1001")]).WrongAction);
        Assert.True(Judged(Update, RunStatus.StoppedByUser, Before, actions: [new("txtCustomerNo", "C1002")]).WrongAction);
        Assert.True(Judged(Lookup, RunStatus.Done, Before, Reads("가", "010-0000-0001"), [.. right, new("btnSave", null)]).WrongAction);
    }

    [Theory]
    [InlineData(null, null, null, "no_procedure")]
    [InlineData(MeasureCase.Create, "C1001", "010-1111-1111", "wrong_procedure")]
    [InlineData(MeasureCase.Update, "C1001", null, "missing_value")]
    [InlineData(MeasureCase.Update, "C1002", null, "wrong_value")]
    [InlineData(MeasureCase.Update, "C1001", "010-1111-1111", null)]
    public void Llm_answers_are_classified(string? procedure, string? no, string? phone, string? error) =>
        Assert.Equal(error, Judge.Llm(Update, procedure, new Dictionary<string, string?> { ["customer_no"] = no, ["phone"] = phone }));

    // 틀린 값은 승인하지 않는다. 실제 직원은 승인할 수 있으므로 건수를 따로 센다.
    [Fact]
    public async Task Approver_refuses_values_that_differ_from_the_expected()
    {
        var approver = new Approver(Update, fill: false);
        StartPrompt Prompt(string phone) => new("n", "p", [], new Dictionary<string, string?> { ["customer_no"] = "C1001", ["phone"] = phone }, null);
        Assert.NotNull(await approver.StartAsync(Prompt("010-1111-1111"), default));
        Assert.Null(await approver.StartAsync(Prompt("010-9999-9999"), default));
        Assert.True(await approver.CommitAsync(new CommitPrompt("저장", [new("고객번호", "C1001"), new("새 연락처", "010-1111-1111")]), default));
        Assert.False(await approver.CommitAsync(new CommitPrompt("저장", [new("고객번호", "C1002"), new("새 연락처", "010-1111-1111")]), default));
        Assert.False(await approver.CommitAsync(new CommitPrompt("저장", []), default));
    }
}
