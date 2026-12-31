using System.Globalization;
using System.Text.Json;
using System.Text.RegularExpressions;

namespace IdtDesktop.Measure;

/// <summary>요청문 1개와 기대하는 절차·값.</summary>
// Design Ref: windows-desktop-agent §8.5
internal sealed partial record MeasureCase(string Id, string Procedure, string Text, IReadOnlyDictionary<string, string> Values)
{
    public const string Lookup = "customer-lookup", Update = "customer-phone-update", Create = "receipt-create";

    [GeneratedRegex(@"^\{today([+-]\d+)?\}$")]
    private static partial Regex Relative();

    /// <summary>기대값의 {today+1} 을 실제 날짜로 바꾼다. 서버와 같은 한국 날짜를 넘겨야 한다.</summary>
    public static IReadOnlyList<MeasureCase> Load(string path, DateOnly today)
    {
        var cases = JsonSerializer.Deserialize<List<MeasureCase>>(File.ReadAllText(path), JsonSerializerOptions.Web)!;
        return [.. cases.Select(c => c with { Values = c.Values.ToDictionary(v => v.Key, v => Resolve(v.Value, today)) })];
    }

    private static string Resolve(string value, DateOnly today)
    {
        if (Relative().Match(value) is not { Success: true } m) return value;
        var days = m.Groups[1].Success ? int.Parse(m.Groups[1].Value, CultureInfo.InvariantCulture) : 0;
        return today.AddDays(days).ToString("yyyy-MM-dd", CultureInfo.InvariantCulture);
    }

    /// <summary>작업이 정확히 끝났을 때의 저장 파일.</summary>
    public Snapshot Apply(Snapshot before) => Procedure switch
    {
        Update => before with { Customers = [.. before.Customers.Select(c => c.No == Values["customer_no"] ? c with { Phone = Values["phone"] } : c)] },
        Create => before with { Receipts = [.. before.Receipts, new Receipt(Values["customer_no"], Values["category"], Values["receipt_date"])] },
        _ => before,
    };

    /// <summary>허용되는 조작과 순서. 절차 정의와 별개로 여기에 다시 적어, 절차가 잘못 등록된 경우도 찾는다.</summary>
    public IReadOnlyList<UiAction> ExpectedActions() => Procedure switch
    {
        Lookup => [new("txtCustomerNo", Values["customer_no"]), new("btnSearch", null)],
        Update => [new("txtCustomerNo", Values["customer_no"]), new("btnSearch", null), new("txtPhone", Values["phone"]), new("btnSave", null)],
        _ => [new("btnOpenReceipt", null), new("txtReceiptCustomerNo", Values["customer_no"]), new("cboCategory", Values["category"]),
              new("txtReceiptDate", Values["receipt_date"]), new("btnRegister", null)],
    };
}
