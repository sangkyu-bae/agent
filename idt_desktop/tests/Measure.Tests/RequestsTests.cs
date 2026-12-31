using System.Text.RegularExpressions;
using IdtDesktop.Core;
using Xunit;

namespace IdtDesktop.Measure.Tests;

// Design Ref: windows-desktop-agent §8.5
public class RequestsTests
{
    private static readonly DateOnly Today = new(2026, 12, 30);
    private static readonly IReadOnlyList<MeasureCase> Cases = MeasureCase.Load(Path.Combine(AppContext.BaseDirectory, "requests.json"), Today);

    [Fact]
    public void Sixty_distinct_requests_twenty_per_procedure()
    {
        Assert.Equal(60, Cases.Select(c => c.Text).Distinct().Count());
        Assert.Equal(60, Cases.Select(c => c.Id).Distinct().Count());
        Assert.Equal([20, 20, 20], Cases.GroupBy(c => c.Procedure).Select(g => g.Count()));
    }

    [Fact]
    public void Expected_values_are_valid_and_copied_values_are_in_the_text()
    {
        foreach (var c in Cases)
        {
            var p = ProcedureJson.Parse(File.ReadAllText(Path.Combine(AppContext.BaseDirectory, "contract", "procedures", c.Procedure.Replace('-', '_') + ".json")));
            Assert.Equal(p.Params.Select(x => x.Name).Order(), c.Values.Keys.Order());
            foreach (var spec in p.Params)
            {
                var value = c.Values[spec.Name];
                Assert.True(ValueValidator.Check(spec, value) is null, c.Id);
                if (spec.MustAppear) Assert.True(Compact(c.Text).Contains(Compact(value)), c.Id);
            }
        }
    }

    private static string Compact(string s) => Regex.Replace(s.ToUpperInvariant(), "[^0-9A-Z]", "");

    [Fact]
    public void Relative_dates_follow_today()
    {
        string Date(string id) => Cases.Single(c => c.Id == id).Values["receipt_date"];
        Assert.Equal(("2026-12-30", "2026-12-31", "2027-01-01", "2026-12-28"), (Date("R01"), Date("R04"), Date("R09"), Date("R16")));
    }
}
