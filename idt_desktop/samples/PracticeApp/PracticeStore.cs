using System.Text.Encodings.Web;
using System.Text.Json;

namespace PracticeApp;

internal sealed record Customer(string No, string Name, string Phone);

internal sealed record Receipt(string CustomerNo, string Category, string Date);

/// <summary>가상 고객 30명과 접수 내역을 JSON 파일로 저장한다. 측정 도구가 이 파일을 직접 읽어 결과를 판정한다.</summary>
internal sealed class PracticeStore
{
    private static readonly JsonSerializerOptions Json =
        new() { WriteIndented = true, Encoder = JavaScriptEncoder.UnsafeRelaxedJsonEscaping };

    private readonly string _customersFile;
    private readonly string _receiptsFile;
    private readonly List<Customer> _customers;
    private readonly List<Receipt> _receipts;

    public PracticeStore(string folder)
    {
        Directory.CreateDirectory(folder);
        _customersFile = Path.Combine(folder, "customers.json");
        _receiptsFile = Path.Combine(folder, "receipts.json");
        _customers = Read<Customer>(_customersFile) ?? [.. Enumerable.Range(1, 30).Select(Create)];
        _receipts = Read<Receipt>(_receiptsFile) ?? [];
        Write(_customersFile, _customers);
        Write(_receiptsFile, _receipts);
    }

    public Customer? Find(string no) => _customers.Find(c => c.No == no);

    public void UpdatePhone(string no, string phone)
    {
        var i = _customers.FindIndex(c => c.No == no);
        _customers[i] = _customers[i] with { Phone = phone };
        Write(_customersFile, _customers);
    }

    public void Add(Receipt receipt)
    {
        _receipts.Add(receipt);
        Write(_receiptsFile, _receipts);
    }

    // 7번과 23번은 이름이 같다.
    private static Customer Create(int i) =>
        new($"C{1000 + i}", $"가상고객{(i == 23 ? 7 : i):00}", $"010-0000-{i:0000}");

    private static List<T>? Read<T>(string file) =>
        File.Exists(file) ? JsonSerializer.Deserialize<List<T>>(File.ReadAllText(file)) : null;

    private static void Write<T>(string file, List<T> rows) => File.WriteAllText(file, JsonSerializer.Serialize(rows, Json));
}
