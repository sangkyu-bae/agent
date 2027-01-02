using System.IO;
using System.Windows;
using IdtDesktop.App.Views;
using IdtDesktop.Core;
using IdtDesktop.Uia;

namespace IdtDesktop.App;

// Design Ref: windows-desktop-agent §2.1, §7.3 — 조립 지점
public partial class App : Application
{
    private Mutex? _single;

    protected override async void OnStartup(StartupEventArgs e)
    {
        base.OnStartup(e);
        try
        {
            // 다른 창이 실행 중인 기록을 비정상 종료로 잘못 적지 않도록 하나만 띄운다.
            _single = new Mutex(initiallyOwned: true, @"Local\idt-desktop-app", out var first);
            if (!first) Fail("이미 실행 중입니다.");
            else await StartAsync();
        }
        catch (Exception error)
        {
            Fail($"앱을 시작하지 못했습니다: {error.GetType().Name}");
        }
    }

    private async Task StartAsync()
    {
        if (LoadPolicy() is not { } policy) return;
        var data = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "IdtDesktop");
        var deviceId = DeviceId.LoadOrCreate(Path.Combine(data, "device"));
        var journal = new RunJournal(Path.Combine(data, "runs"));
        journal.DeleteExpired();
        journal.CloseInterrupted();

        var backend = new BackendClient(policy.Backend, new TokenStore(Path.Combine(data, "token"), policy.Backend));
        var driver = new FlaUiDriver();
        Exit += (_, _) => { backend.Dispose(); driver.Dispose(); };
        if (!await SignInAsync(backend)) { Shutdown(); return; }

        var coordinator = new RunCoordinator(backend, driver, policy, policy.DataBoundary, journal, deviceId, StopSignals.Open, new SystemClock());
        ShutdownMode = ShutdownMode.OnMainWindowClose;
        MainWindow = new MainWindow(backend, coordinator, journal, deviceId);
        MainWindow.Show();
    }

    private static async Task<bool> SignInAsync(BackendClient backend)
    {
        var message = "";
        try
        {
            if (await backend.ResumeAsync(CancellationToken.None)) return true;
        }
        catch (BackendException e)
        {
            message = Texts.Error(e);
        }
        return new LoginWindow(backend, message).ShowDialog() == true;
    }

    private PcPolicy? LoadPolicy()
    {
        var path = Path.Combine(AppContext.BaseDirectory, "policy.json");
        try
        {
            return PcPolicy.Parse(File.ReadAllText(path));
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or InvalidDataException)
        {
            Fail($"정책 파일을 읽지 못해 시작하지 않습니다.\n{path}\n{(e is InvalidDataException ? e.Message : "")}");
            return null;
        }
    }

    private void Fail(string message)
    {
        MessageBox.Show(message, "PC 작업", MessageBoxButton.OK, MessageBoxImage.Error);
        Shutdown();
    }
}
