using System.Text.Json;
using IdtDesktop.Core;
using Xunit;

namespace IdtDesktop.Core.Tests;

// Design Ref: windows-desktop-agent §8.5 — 백엔드 pytest 와 같은 파일을 읽는다.
public class ContractFixtureTests
{
    private static string PathOf(string name) => Path.Combine(AppContext.BaseDirectory, "contract", name);

    private static JsonElement[] Load(string name) =>
        [.. JsonDocument.Parse(File.ReadAllText(PathOf(name))).RootElement.EnumerateArray()];

    public static TheoryData<string> Names(string file) =>
        [.. Load(file).Select(c => c.GetProperty("case").GetString()!)];

    private static JsonElement Case(string file, string name) =>
        Load(file).Single(c => c.GetProperty("case").GetString() == name);

    [Theory]
    [InlineData("customer_lookup")]
    [InlineData("customer_phone_update")]
    [InlineData("receipt_create")]
    public void Valid_procedures_are_accepted(string name)
    {
        var json = File.ReadAllText(PathOf(Path.Combine("procedures", name + ".json")));
        Assert.Empty(ProcedureValidator.Validate(ProcedureJson.Parse(json)));
    }

    [Theory]
    [MemberData(nameof(Names), "invalid_procedures.json")]
    public void Invalid_procedures_report_the_rule_and_step(string name)
    {
        var c = Case("invalid_procedures.json", name);
        var violations = Violations(c.GetProperty("definition").GetRawText());
        var step = c.GetProperty("step");
        int? expectedStep = step.ValueKind == JsonValueKind.Null ? null : step.GetInt32();
        Assert.Contains(violations, v => v.Rule == c.GetProperty("rule").GetString()
            && (expectedStep is null || v.Step == expectedStep));
    }

    private static IReadOnlyList<Violation> Violations(string json)
    {
        try { return ProcedureValidator.Validate(ProcedureJson.Parse(json)); }
        catch (InvalidProcedureException e) { return e.Violations; }
    }

    [Theory]
    [MemberData(nameof(Names), "values.json")]
    public void Values_are_checked_like_the_backend(string name)
    {
        var c = Case("values.json", name);
        var spec = ProcedureJson.ParseParam(c.GetProperty("spec").GetRawText());
        var expected = c.GetProperty("problem").GetString();
        // 요청문에 있는 값인지는 LLM 결과를 받는 백엔드만 검사한다. 직원이 직접 입력한 값은 대상이 아니다.
        if (expected == "not_in_request") expected = null;
        Assert.Equal(expected, ValueValidator.Check(spec, c.GetProperty("value").GetString()));
    }
}
