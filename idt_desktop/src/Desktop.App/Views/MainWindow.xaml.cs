using System.ComponentModel;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Threading;
using IdtDesktop.Core;

namespace IdtDesktop.App.Views;

// Design Ref: windows-desktop-agent §5.4
public partial class MainWindow : Window
{
    private static readonly TimeSpan ResendInterval = TimeSpan.FromMinutes(1);

    private readonly BackendClient _backend;
    private readonly RunCoordinator _coordinator;
    private readonly RunJournal _journal;
    private readonly string _deviceId;
    private readonly DispatcherTimer _resend = new() { Interval = ResendInterval };
    private LlmAvailability _llm = LlmAvailability.Unknown;
    private bool _busy;
    private bool _running;
    private bool _closeWhenDone;

    public MainWindow(BackendClient backend, RunCoordinator coordinator, RunJournal journal, string deviceId)
    {
        InitializeComponent();
        (_backend, _coordinator, _journal, _deviceId) = (backend, coordinator, journal, deviceId);
        ShowState();
        Loaded += async (_, _) => await GuardAsync(ConnectAsync);
        Login = reason => new LoginWindow(_backend, reason) { Owner = this }.ShowDialog() == true;
        _resend.Tick += async (_, _) => await OnTickAsync();
        _resend.Start();
        Closed += (_, _) => _resend.Stop();
    }

    /// <summary>로그인 창을 띄운다. 로그인했으면 true.</summary>
    internal Func<string, bool> Login { get; init; }

    /// <summary>1분마다 못 보낸 결과를 보내고, 끊겼던 백엔드가 돌아왔는지 확인한다.</summary>
    internal async Task OnTickAsync()
    {
        if (_busy) return;
        try
        {
            if (_llm == LlmAvailability.Unknown) await ConnectAsync();
            else await ResendAsync();
        }
        catch (Exception) { }   // 화면을 방해하지 않고 다음 주기에 다시 시도한다
    }

    private async Task ConnectAsync()
    {
        DeviceLine.Text = $"장치 {_deviceId}";
        // 외부 LLM 예외에 등록할 때 필요한 값(사용자ID:장치ID)
        DeviceLine.Text = $"사용자:장치 {await _backend.GetUserIdAsync(CancellationToken.None)}:{_deviceId}";
        await ResendAsync();
        await RefreshLlmAsync();
    }

    private async Task RefreshLlmAsync()
    {
        _llm = LlmAvailability.Unknown;
        try { _llm = await _coordinator.RefreshLlmAsync(CancellationToken.None); }
        finally { ShowState(); }
    }

    private async Task ResendAsync()
    {
        try { await _journal.ResendAsync(_backend, CancellationToken.None); }
        catch (SessionExpiredException) { }   // 다음 요청에서 로그인 창을 띄운다
    }

    private async void OnSend(object sender, RoutedEventArgs e) => await GuardAsync(async () =>
    {
        var text = RequestBox.Text.Trim();
        ResultText.Text = "";
        // 모델 설정이 바뀌었을 수 있으므로 보내기 직전에 위치를 다시 확인한다.
        await RefreshLlmAsync();
        if (!_llm.CanSend)
        {
            ResultText.Text = Texts.Llm(_llm);
            return;
        }
        ProgressText.Text = "요청을 해석하고 있습니다";
        var run = await _coordinator.InterpretAsync(text, CancellationToken.None);
        if (run is null) ResultText.Text = "요청에 맞는 절차가 없습니다. 직접 선택을 이용하세요.";
        else await RunAsync(run);
    });

    private async void OnPick(object sender, RoutedEventArgs e) => await GuardAsync(async () =>
    {
        ResultText.Text = "";
        var picker = new ProcedurePickerWindow(await _backend.GetProceduresAsync(CancellationToken.None)) { Owner = this };
        if (picker.ShowDialog() == true && picker.Selected is { } procedure)
            await RunAsync(await _coordinator.PrepareManualAsync(procedure, CancellationToken.None));
    });

    private async Task RunAsync(PreparedRun run)
    {
        _running = true;
        ShowState();
        try
        {
            var confirm = new DialogConfirmation(this, Dispatcher, run.Problems);
            var outcome = await _coordinator.RunAsync(run, confirm, step => Dispatcher.BeginInvoke(() => ShowStep(run.Procedure, step)));
            var reads = string.Concat(outcome.Result.Reads.Select(r => $"\n{r.Label}: {r.Value}"));
            ResultText.Text = $"{run.Procedure.Name}\n{Texts.Result(outcome)}{reads}";
        }
        finally
        {
            _running = false;
        }
    }

    private void ShowStep(ProcedureInfo info, int step)
    {
        if (!_running) return;
        var procedure = ProcedureJson.Parse(info.Definition.GetRawText());
        if (step <= procedure.Steps.Count) ProgressText.Text = $"진행 {step}/{procedure.Steps.Count}  {Texts.Step(procedure, step)}";
    }

    /// <summary>한 번에 하나만 처리하고, 오류는 화면에 보여 준다. 로그인이 만료되면 로그인 창을 띄운다.</summary>
    private async Task GuardAsync(Func<Task> work)
    {
        if (_busy) return;
        _busy = true;
        ShowState();
        try
        {
            await work();
        }
        catch (SessionExpiredException e)
        {
            ResultText.Text = Texts.Error(e);
            if (Login(Texts.Error(e))) await ReconnectAsync();
        }
        catch (Exception e)
        {
            ResultText.Text = Texts.Error(e);
        }
        finally
        {
            _busy = false;
            ProgressText.Text = "";
            ShowState();
            if (_closeWhenDone) Close();
        }
    }

    private async Task ReconnectAsync()
    {
        try
        {
            await ConnectAsync();
            ResultText.Text = "로그인했습니다. 요청을 다시 보내세요.";
        }
        catch (Exception e) { ResultText.Text = Texts.Error(e); }
    }

    private void ShowState()
    {
        LlmLabel.Text = Texts.Llm(_llm);
        ExternalNotice.Visibility = _llm is { Boundary: "external", CanSend: true } ? Visibility.Visible : Visibility.Collapsed;
        RequestBox.IsEnabled = !_busy && _llm.CanSend;
        SendButton.IsEnabled = !_busy && _llm.CanSend && !string.IsNullOrWhiteSpace(RequestBox.Text);
        PickButton.IsEnabled = !_busy;
        StopButton.IsEnabled = _running;
    }

    private void OnRequestChanged(object sender, TextChangedEventArgs e) => ShowState();

    private void OnStop(object sender, RoutedEventArgs e) => _coordinator.Stop();

    // 실행 중에 닫으면 먼저 중지하고, 결과를 기록한 뒤에 닫는다.
    protected override void OnClosing(CancelEventArgs e)
    {
        if (_running)
        {
            e.Cancel = true;
            _closeWhenDone = true;
            _coordinator.Stop();
        }
        base.OnClosing(e);
    }
}
