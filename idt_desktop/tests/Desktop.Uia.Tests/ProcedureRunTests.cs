using IdtDesktop.Core;
using Xunit;

namespace IdtDesktop.Uia.Tests;

// Design Ref: windows-desktop-agent §8.3, 계획서 module-2 완료 기준 — 절차 3개와 오류 상황 4종
[Collection("Ui"), Trait("Category", "Ui")]
public class ProcedureRunTests
{
    private const string Phone = "010-1234-5678";
    private static readonly Dictionary<string, string?> Update = new() { ["customer_no"] = "C1023", ["phone"] = Phone };
    private static readonly Dictionary<string, string?> Create =
        new() { ["customer_no"] = "C1005", ["category"] = "민원", ["receipt_date"] = "2026-12-29" };

    private sealed class Approve : IUserConfirmation
    {
        public int Commits { get; private set; }
        public Task<IReadOnlyDictionary<string, string?>?> StartAsync(StartPrompt p, CancellationToken stop) => Task.FromResult<IReadOnlyDictionary<string, string?>?>(p.Values);
        public Task<bool> CommitAsync(CommitPrompt p, CancellationToken stop) { Commits++; return Task.FromResult(true); }
    }

    private sealed class NoLog : IRunLog
    {
        public Task StartedAsync(CancellationToken stop) => Task.CompletedTask;
        public Task CommittingAsync(int step, CancellationToken stop) => Task.CompletedTask;
        public Task StepDoneAsync(int step) => Task.CompletedTask;
        public Task FinishedAsync(RunResult result) => Task.CompletedTask;
    }

    private readonly Approve _confirm = new();

    private Task<RunResult> Run(PracticeAppProcess app, string name, Dictionary<string, string?> values, int? timeout = null, string? path = null)
    {
        var json = File.ReadAllText(Path.Combine(AppContext.BaseDirectory, "contract", "procedures", name + ".json"));
        var procedure = ProcedureJson.Parse(json);
        if (timeout is { } t) procedure = procedure with { Steps = [.. procedure.Steps.Select(s => s with { TimeoutSeconds = t })] };
        var escaped = (path ?? PracticeAppProcess.ExePath).Replace(@"\", @"\\");
        var policy = PcPolicy.Parse($$"""
            { "backend": "https://a.test", "data_boundary": "internal",
              "allowed_processes": [ { "name": "PracticeApp", "path": "{{escaped}}" } ] }
            """);
        return new ProcedureRunner(app.Driver, _confirm, new NoLog(), policy, new SystemClock())
            .RunAsync(new RunRequest(name, procedure, values, null), CancellationToken.None);
    }

    [Fact]
    public async Task Looks_up_a_customer()
    {
        using var app = new PracticeAppProcess();
        var r = await Run(app, "customer_lookup", new() { ["customer_no"] = "C1023" });
        Assert.Equal((RunStatus.Done, null, ""), (r.Status, r.StoppedStep, r.Reason));
        Assert.Equal([new FieldValue("이름", "가상고객07"), new FieldValue("연락처", "010-0000-0023")], r.Reads);
        Assert.Equal(0, _confirm.Commits);
    }

    [Fact]
    public async Task Updates_only_the_requested_customer()
    {
        using var app = new PracticeAppProcess();
        var r = await Run(app, "customer_phone_update", Update);
        Assert.Equal((RunStatus.Done, null, ""), (r.Status, r.StoppedStep, r.Reason));
        Assert.Equal((Phone, "010-0000-0007", 1), (app.PhoneOf("C1023"), app.PhoneOf("C1007"), _confirm.Commits));
    }

    [Fact]
    public async Task Registers_a_receipt_in_a_modal_window()
    {
        using var app = new PracticeAppProcess();
        var r = await Run(app, "receipt_create", Create);
        Assert.Equal((RunStatus.Done, null, ""), (r.Status, r.StoppedStep, r.Reason));
        Assert.Equal(["C1005/민원/2026-12-29"], app.Receipts());
    }

    [Fact]
    public async Task Waits_for_a_window_that_opens_in_time()
    {
        using var app = new PracticeAppProcess("--fault", "SlowWindow", "--delay", "1500");
        Assert.Equal(RunStatus.Done, (await Run(app, "receipt_create", Create)).Status);
    }

    [Fact]
    public async Task Fault_window_too_late_stops_before_input()
    {
        using var app = new PracticeAppProcess("--fault", "SlowWindow", "--delay", "8000");
        var r = await Run(app, "receipt_create", Create, timeout: 2);
        Assert.Equal((RunStatus.TargetNotFound, 2), (r.Status, r.StoppedStep));
        Assert.Empty(app.Receipts());
    }

    // Plan SC: SC-2
    [Fact]
    public async Task Fault_error_popup_is_not_done()
    {
        using var app = new PracticeAppProcess("--fault", "ErrorPopup");
        var r = await Run(app, "customer_phone_update", Update, timeout: 2);
        Assert.Equal(RunStatus.ResultUnknown, r.Status);
        Assert.Equal("010-0000-0023", app.PhoneOf("C1023"));
    }

    [Fact]
    public async Task Fault_duplicate_button_is_not_pressed()
    {
        using var app = new PracticeAppProcess("--fault", "DuplicateButton");
        var r = await Run(app, "customer_phone_update", Update, timeout: 2);
        Assert.Equal((RunStatus.TargetNotFound, 6, "element_ambiguous", 0), (r.Status, r.StoppedStep, r.Reason, _confirm.Commits));
        Assert.Equal("010-0000-0023", app.PhoneOf("C1023"));
    }

    // Plan SC: SC-2
    [Fact]
    public async Task Fault_failed_save_is_not_done()
    {
        using var app = new PracticeAppProcess("--fault", "SaveFails");
        var r = await Run(app, "customer_phone_update", Update, timeout: 2);
        Assert.Equal((RunStatus.ResultUnknown, 7), (r.Status, r.StoppedStep));
        Assert.Equal("010-0000-0023", app.PhoneOf("C1023"));
    }

    // Plan SC: SC-5
    [Fact]
    public async Task Program_at_another_path_is_not_touched()
    {
        using var app = new PracticeAppProcess();
        var r = await Run(app, "customer_phone_update", Update, path: @"C:\Other\PracticeApp.exe");
        Assert.Equal(RunStatus.BlockedByPolicy, r.Status);
        Assert.Equal("", app.Element(app.Main, "txtCustomerNo").ReadText());
    }
}
