using System.Diagnostics;
using System.Text.Json;
using IdtDesktop.Core;
using IdtDesktop.Uia;

namespace IdtDesktop.Measure;

/// <summary>실행마다 연습용 프로그램을 새 데이터로 띄운다. 자신이 띄운 프로세스만 종료한다.</summary>
internal sealed class PracticeSession : IDisposable
{
    public static readonly string ExePath = Path.Combine(AppContext.BaseDirectory, "PracticeApp.exe");

    private readonly string _folder = Directory.CreateTempSubdirectory("measure-").FullName;
    private readonly Process _process;
    private readonly FlaUiDriver _driver = new();

    public PracticeSession(params string[] args)
    {
        if (Process.GetProcessesByName("PracticeApp").Length > 0)
            throw new InvalidOperationException("연습용 프로그램이 이미 실행 중이다. 닫고 다시 실행한다");
        _process = Process.Start(new ProcessStartInfo(ExePath, ["--offscreen", "--data", _folder, .. args]))!;
        Ui = new RecordingDriver(_driver);
        var watch = Stopwatch.StartNew();
        while (_driver.FindWindows("PracticeApp").Count == 0)
        {
            if (watch.Elapsed > TimeSpan.FromSeconds(15)) throw new TimeoutException("연습용 프로그램이 뜨지 않는다");
            Thread.Sleep(50);
        }
    }

    public RecordingDriver Ui { get; }

    public Snapshot Read() => new(ReadFile<Customer>("customers.json"), ReadFile<Receipt>("receipts.json"));

    private List<T> ReadFile<T>(string name) => JsonSerializer.Deserialize<List<T>>(File.ReadAllText(Path.Combine(_folder, name)))!;

    public void Dispose()
    {
        _process.Kill();
        _process.WaitForExit();
        _process.Dispose();
        _driver.Dispose();
        Directory.Delete(_folder, recursive: true);
    }
}
