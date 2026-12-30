using System.Net;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Threading;
using IdtDesktop.App.Views;
using IdtDesktop.Core;
using Xunit;

namespace IdtDesktop.App.Tests;

// Design Ref: windows-desktop-agent §5.4, §6.1
[Collection("Wpf")]
public sealed class MainWindowTests : IDisposable
{
    private readonly TempFolder _folder = new();
    private readonly StubHttp _http = new();
    private readonly BackendClient _backend;
    private volatile int _status = 200;   // 상태 조회가 돌려줄 HTTP 코드
    private int _logins;

    public MainWindowTests()
    {
        var url = new Uri("http://localhost:8000");
        _backend = new BackendClient(url, new TokenStore(System.IO.Path.Combine(_folder.Path, "token"), url), _http);
        _http.Reply = (line, _) => line switch
        {
            "POST /api/v1/auth/login" => (HttpStatusCode.OK, """{"access_token":"a","refresh_token":"r"}"""),
            "POST /api/v1/auth/refresh" => ((HttpStatusCode)(_status == 401 ? 401 : 200), """{"access_token":"b"}"""),
            "GET /api/v1/auth/me" => (HttpStatusCode.OK, """{"id":7}"""),
            _ when line.StartsWith("GET /api/v1/desktop/status") => ((HttpStatusCode)_status, Contract.Read("api/status_external.json")),
            _ => (HttpStatusCode.InternalServerError, "{}"),
        };
        Login();
    }

    public void Dispose() { _backend.Dispose(); _folder.Dispose(); }

    private void Login() => Task.Run(() => _backend.LoginAsync("e", "p", default)).GetAwaiter().GetResult();

    private MainWindow Create()
    {
        var policy = PcPolicy.Parse("""{ "backend": "http://localhost:8000", "data_boundary": "internal", "allowed_processes": [] }""");
        var journal = new RunJournal(System.IO.Path.Combine(_folder.Path, "runs"));
        var coordinator = new RunCoordinator(_backend, null!, policy, DataBoundary.ExternalTest, journal, "dev", _ => throw new NotSupportedException(), new SystemClock());
        return new MainWindow(_backend, coordinator, journal, "dev")
        {
            Login = _ => { _logins++; _status = 200; Login(); return true; },
        };
    }

    private static Button Send(Window w) => (Button)w.FindName("SendButton");

    private static void Until(Func<bool> done)
    {
        var frame = new DispatcherFrame();
        var until = DateTime.UtcNow.AddSeconds(5);
        var timer = new DispatcherTimer(TimeSpan.FromMilliseconds(20), DispatcherPriority.Background,
            (_, _) => { if (done() || DateTime.UtcNow > until) frame.Continue = false; }, Dispatcher.CurrentDispatcher);
        Dispatcher.PushFrame(frame);
        timer.Stop();
        Assert.True(done());
    }

    private static void Type(Window w) => ((TextBox)w.FindName("RequestBox")).Text = "요청";

    [Fact]
    public void Can_send_again_after_logging_in_again() => WindowTests.OnScreen(Create, w =>
    {
        Type(w);
        Until(() => Send(w).IsEnabled);
        _status = 401;
        Send(w).RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
        Until(() => _logins == 1 && ((Button)w.FindName("PickButton")).IsEnabled);
        Assert.True(Send(w).IsEnabled);
        Assert.Contains("다시 보내세요", ((TextBox)w.FindName("ResultText")).Text);
    });

    [Fact]
    public void Can_send_after_the_backend_comes_back() => WindowTests.OnScreen(() => { _status = 500; return Create(); }, w =>
    {
        Type(w);
        Until(() => ((Button)w.FindName("PickButton")).IsEnabled);
        Assert.False(Send(w).IsEnabled);
        _status = 200;
        _ = ((MainWindow)w).OnTickAsync();
        Until(() => Send(w).IsEnabled);
    });
}
