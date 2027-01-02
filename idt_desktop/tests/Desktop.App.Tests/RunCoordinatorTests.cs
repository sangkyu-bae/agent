using System.IO;
using System.Text.Json;
using IdtDesktop.Core;
using IdtDesktop.Core.Tests;
using Xunit;

namespace IdtDesktop.App.Tests;

// Design Ref: windows-desktop-agent §2.2, §8.3 3·9·10
public sealed class RunCoordinatorTests : IDisposable
{
    private readonly TempFolder _folder = new();
    private readonly FakeUi _ui = new();
    private readonly FakeBackend _backend = new();
    private readonly FakeConfirm _confirm = new();
    private readonly FakeElement _no = new("no"), _save = new("save", "저장"), _status = new("status");
    private Action<StopCause> _signal = _ => { };
    private Exception? _signalError;
    private int _signalsOpen;

    public RunCoordinatorTests()
    {
        _ui.AddWindow("W").AddRange([_no, _save, _status]);
        _save.OnInvoke = () => _status.Text = "ok";
    }

    public void Dispose() => _folder.Dispose();

    private sealed class Closer(Action close) : IDisposable { public void Dispose() => close(); }

    private RunCoordinator Create(DataBoundary boundary = DataBoundary.ExternalTest)
    {
        var policy = PcPolicy.Parse("""
            { "backend": "https://a.test", "data_boundary": "internal",
              "allowed_processes": [ { "name": "PracticeApp", "path": "C:\\Apps\\PracticeApp.exe" } ] }
            """);
        return new RunCoordinator(_backend, _ui, policy, boundary, new RunJournal(Path.Combine(_folder.Path, "runs")), "dev",
            onStop =>
            {
                if (_signalError is { } e) throw e;
                _signal = onStop;
                _signalsOpen++;
                return new Closer(() => _signalsOpen--);
            }, new FakeClock());
    }

    private const string Definition = """
        { "target": { "process": "PracticeApp", "window": "W" },
          "params": [ { "name": "no", "label": "번호", "type": "string", "required": true } ],
          "steps": [
            { "op": "set_value", "target": { "automation_id": "no" }, "value": "{no}" },
            { "op": "expect", "target": { "automation_id": "no" }, "equals": "{no}" },
            { "op": "invoke", "target": { "automation_id": "save" }, "confirm": true },
            { "op": "expect", "target": { "automation_id": "status" }, "equals": "ok" } ] }
        """;

    private static PreparedRun Prepared(string definition = Definition) => new("R",
        new ProcedureInfo("P", "key", 1, "절차", "설명", JsonDocument.Parse(definition).RootElement),
        new Dictionary<string, string?> { ["no"] = "C1" }, new Dictionary<string, string>(), "요청", FromLlm: true);

    private Task<RunOutcome> Run(RunCoordinator c, PreparedRun? run = null) => c.RunAsync(run ?? Prepared(), _confirm, _ => { });

    [Fact]
    public async Task Completes_and_reports()
    {
        var r = await Run(Create());
        Assert.Equal((RunStatus.Done, null), (r.Result.Status, r.Cause));
        Assert.Equal(["R running  False", "R done  False"], _backend.Calls);
        Assert.Equal(0, _signalsOpen);
    }

    [Theory]
    [InlineData(StopUnavailableException.Hotkey)]
    [InlineData(StopUnavailableException.Locked)]
    public async Task Does_not_start_without_a_way_to_stop(string reason)
    {
        _signalError = new StopUnavailableException(reason);
        var r = await Run(Create());
        Assert.Equal((RunStatus.BlockedByPolicy, reason), (r.Result.Status, r.Result.Reason));
        Assert.Empty(_ui.Actions);
        Assert.Equal(["R blocked_by_policy  False"], _backend.Calls);
    }

    // 사용자 결정(2026-12-30): 화면이 잠기면 멈추고 자동으로 이어서 실행하지 않는다. Plan SC: SC-4
    [Fact]
    public async Task Screen_lock_before_the_button_stops_the_run()
    {
        _no.OnSet = _ => _signal(StopCause.SessionLocked);
        var r = await Run(Create());
        Assert.Equal((RunStatus.StoppedByUser, StopCause.SessionLocked), (r.Result.Status, r.Cause));
        Assert.Equal(["set no"], _ui.Actions);
        Assert.Equal("R stopped_by_user 1 False", _backend.Calls[^1]);
    }

    // Plan SC: SC-2
    [Fact]
    public async Task Screen_lock_after_the_button_is_result_unknown()
    {
        _save.OnInvoke = () => _signal(StopCause.SessionLocked);
        var r = await Run(Create());
        Assert.Equal((RunStatus.ResultUnknown, StopCause.SessionLocked), (r.Result.Status, r.Cause));
        Assert.Equal("R result_unknown 3 False", _backend.Calls[^1]);
    }

    [Fact]
    public async Task Screen_lock_while_confirming_does_not_press()
    {
        _confirm.OnCommit = _ => { _signal(StopCause.SessionLocked); return true; };
        Assert.Equal(RunStatus.StoppedByUser, (await Run(Create())).Result.Status);
        Assert.DoesNotContain("invoke save", _ui.Actions);
    }

    [Fact]
    public async Task Stop_button_stops_and_later_signals_keep_the_first_cause()
    {
        var c = Create();
        _no.OnSet = _ => { c.Stop(); _signal(StopCause.SessionLocked); };
        Assert.Equal(StopCause.Button, (await Run(c)).Cause);
        c.Stop();   // 실행 중이 아니면 아무 일도 없다
    }

    [Fact]
    public async Task Server_refusing_the_start_means_no_action()
    {
        _backend.OnUpdate = u => u.Status == "running" ? new BackendException(null, BackendException.Unreachable) : null;
        Assert.Equal(RunStatus.Failed, (await Run(Create())).Result.Status);
        Assert.Empty(_ui.Actions);
    }

    [Fact]
    public async Task Edited_value_is_reported_without_the_value()
    {
        _confirm.OnStart = _ => new Dictionary<string, string?> { ["no"] = "C2" };
        await Run(Create());
        Assert.Equal(["R running  True", "R done  True"], _backend.Calls);
    }

    [Fact]
    public async Task Values_typed_for_a_manual_run_are_not_edits()
    {
        _confirm.OnStart = _ => new Dictionary<string, string?> { ["no"] = "C2" };
        await Run(Create(), Prepared() with { FromLlm = false });
        Assert.Equal("R done  False", _backend.Calls[^1]);
    }

    [Fact]
    public async Task Unknown_operation_from_the_backend_is_blocked()
    {
        var r = await Run(Create(), Prepared(Definition.Replace("\"set_value\"", "\"run_shell\"")));
        Assert.Equal((RunStatus.BlockedByPolicy, "invalid_procedure"), (r.Result.Status, r.Result.Reason));
        Assert.Empty(_ui.Actions);
        Assert.Equal(["R blocked_by_policy  False"], _backend.Calls);
    }

    [Fact]
    public async Task Second_run_is_refused_while_one_is_active()
    {
        var c = Create();
        Task<RunOutcome>? second = null;
        _no.OnSet = _ => second = Run(c);
        await Run(c);
        await Assert.ThrowsAsync<InvalidOperationException>(() => second!);
    }

    // Plan SC: SC-6
    [Theory]
    [InlineData("external", true, DataBoundary.ExternalTest, true)]
    [InlineData("external", true, DataBoundary.Internal, false)]
    [InlineData("external", false, DataBoundary.ExternalTest, false)]
    [InlineData("internal", true, DataBoundary.Internal, true)]
    [InlineData("none", false, DataBoundary.ExternalTest, false)]
    [InlineData("something", true, DataBoundary.ExternalTest, false)]
    public async Task Text_is_sent_only_when_both_sides_allow(string where, bool allowed, DataBoundary pc, bool sent)
    {
        _backend.Llm = new LlmStatus(where, "M", allowed);
        var c = Create(pc);
        Assert.Equal(sent, (await c.RefreshLlmAsync(default)).CanSend);
        if (sent) await c.InterpretAsync("문장", default);
        else await Assert.ThrowsAsync<InvalidOperationException>(() => c.InterpretAsync("문장", default));
        Assert.Equal(sent ? 1 : 0, _backend.Interprets.Count);
        if (sent) Assert.Equal(pc == DataBoundary.ExternalTest, _backend.Interprets[0].AllowExternal);
    }

    [Fact]
    public async Task Text_is_not_sent_before_the_status_is_known() =>
        await Assert.ThrowsAsync<InvalidOperationException>(() => Create().InterpretAsync("문장", default));

    [Fact]
    public async Task Manual_run_is_created_on_the_server()
    {
        var run = await Create().PrepareManualAsync(Prepared().Procedure, default);
        Assert.Equal(("run-m", false, null), (run.RunId, run.FromLlm, run.RequestText));
        Assert.Equal(["create P"], _backend.Calls);
    }
}
