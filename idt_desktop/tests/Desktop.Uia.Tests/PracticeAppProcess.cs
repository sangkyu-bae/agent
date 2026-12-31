using System.Diagnostics;
using System.Text.Json;
using IdtDesktop.Core;
using IdtDesktop.Uia;

namespace IdtDesktop.Uia.Tests;

/// <summary>시험마다 연습용 프로그램을 새로 띄우고, 끝나면 자신이 띄운 프로세스만 종료한다.</summary>
internal sealed class PracticeAppProcess : IDisposable
{
    public static readonly string ExePath = Path.Combine(AppContext.BaseDirectory, "PracticeApp.exe");

    private readonly string _folder = Directory.CreateTempSubdirectory("practice-").FullName;
    private readonly Process _process;

    public PracticeAppProcess(params string[] args)
    {
        _process = Process.Start(new ProcessStartInfo(ExePath, ["--offscreen", "--data", _folder, .. args]))!;
        Main = WaitWindow("고객 관리");
    }

    public FlaUiDriver Driver { get; } = new();
    public UiWindow Main { get; }

    public UiWindow WaitWindow(string title)
    {
        var watch = Stopwatch.StartNew();
        while (watch.Elapsed < TimeSpan.FromSeconds(10))
        {
            if (Driver.FindWindows("PracticeApp").SingleOrDefault(w => w.ProcessId == _process.Id && w.Title == title) is { } w)
                return w;
            Thread.Sleep(50);
        }
        throw new TimeoutException(title);
    }

    public IUiElement Element(UiWindow window, string id) =>
        Driver.Find(window, new TargetSpec { AutomationId = id }).Single();

    public string PhoneOf(string no) =>
        Rows("customers.json").Single(r => r.GetProperty("No").GetString() == no).GetProperty("Phone").GetString()!;

    public string[] Receipts() => [.. Rows("receipts.json").Select(r =>
        $"{r.GetProperty("CustomerNo")}/{r.GetProperty("Category")}/{r.GetProperty("Date")}")];

    private JsonElement[] Rows(string file) =>
        [.. JsonDocument.Parse(File.ReadAllText(Path.Combine(_folder, file))).RootElement.EnumerateArray()];

    public void Dispose()
    {
        _process.Kill();
        _process.WaitForExit();
        _process.Dispose();
        Driver.Dispose();
        Directory.Delete(_folder, recursive: true);
    }
}
