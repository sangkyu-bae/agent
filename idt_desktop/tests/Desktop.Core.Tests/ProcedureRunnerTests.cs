using IdtDesktop.Core;
using Xunit;

namespace IdtDesktop.Core.Tests;

// Design Ref: windows-desktop-agent §8.3 1~9, §6.3
public class ProcedureRunnerTests
{
    private readonly FakeUi _ui = new();
    private readonly FakeConfirm _confirm = new();
    private readonly FakeLog _log = new();
    private readonly FakeClock _clock = new();
    private readonly CancellationTokenSource _stop = new();
    private readonly FakeElement _no = new("no"), _phone = new("phone"), _save = new("save", "저장"), _status = new("status");

    public ProcedureRunnerTests()
    {
        _ui.AddWindow("W").AddRange([_no, _phone, _save, _status]);
        _save.OnInvoke = () => _status.Text = "ok";
    }

    private static readonly Dictionary<string, string?> Values = new() { ["no"] = "C1", ["phone"] = "010" };

    private const string Steps = """
        { "op": "set_value", "target": { "automation_id": "no" }, "value": "{no}" },
        { "op": "set_value", "target": { "automation_id": "phone" }, "value": "{phone}" },
        { "op": "expect", "target": { "automation_id": "no" }, "equals": "{no}" },
        { "op": "invoke", "target": { "automation_id": "save" }, "confirm": true },
        { "op": "expect", "target": { "automation_id": "status" }, "equals": "ok" }
        """;

    private Task<RunResult> Run(string steps = Steps, Dictionary<string, string?>? values = null)
    {
        var procedure = ProcedureJson.Parse($$"""
            { "target": { "process": "PracticeApp", "window": "W" },
              "params": [ { "name": "no", "label": "번호", "type": "string", "required": true },
                          { "name": "phone", "label": "연락처", "type": "string", "required": true },
                          { "name": "memo", "label": "메모", "type": "string", "required": false } ],
              "steps": [ {{steps}} ] }
            """);
        var policy = PcPolicy.Parse("""
            { "backend": "https://a.test", "data_boundary": "internal", "extra_risky_words": [],
              "allowed_processes": [ { "name": "PracticeApp", "path": "C:\\Apps\\PracticeApp.exe" } ] }
            """);
        return new ProcedureRunner(_ui, _confirm, _log, policy, _clock)
            .RunAsync(new RunRequest("절차", procedure, values ?? Values, "요청"), _stop.Token);
    }

    private void AssertStopped(RunResult r, RunStatus status, int? step, int actions)
    {
        Assert.Equal((status, step), (r.Status, r.StoppedStep));
        Assert.Equal(actions, _ui.Actions.Count);
    }

    [Fact]
    public async Task Completes_and_logs_in_order()
    {
        var r = await Run();
        AssertStopped(r, RunStatus.Done, null, 3);
        Assert.Equal(["started", "step 1", "step 2", "step 3", "committing 4", "step 4", "step 5", "finished Done"], _log.Entries);
        var commit = Assert.Single(_confirm.Commits);
        Assert.Equal("저장", commit.ButtonName);
        Assert.Equal([new FieldValue("번호", "C1"), new FieldValue("연락처", "010")], commit.Fields);
    }

    [Fact]
    public async Task Missing_element_stops_without_action()
    {
        _ui.Windows[0].Elements.Remove(_no);
        AssertStopped(await Run(), RunStatus.TargetNotFound, 1, 0);
    }

    [Fact]
    public async Task Two_matching_elements_stop_without_action()
    {
        _ui.Windows[0].Elements.Add(new FakeElement("no"));
        AssertStopped(await Run(), RunStatus.TargetNotFound, 1, 0);
    }

    [Fact]
    public async Task Element_that_appears_late_is_used()
    {
        _ui.Windows[0].Elements.Remove(_no);
        _clock.OnDelay = () => { if (_clock.Now.ToUnixTimeSeconds() == 5 && !_ui.Windows[0].Elements.Contains(_no)) _ui.Windows[0].Elements.Add(_no); };
        Assert.Equal(RunStatus.Done, (await Run()).Status);
    }

    [Fact]
    public async Task Disabled_element_is_not_used()
    {
        _no.IsEnabled = false;
        AssertStopped(await Run(), RunStatus.TargetNotFound, 1, 0);
    }

    [Fact]
    public async Task Two_windows_with_the_same_title_stop_without_action()
    {
        _ui.AddWindow("W", pid: 2);
        AssertStopped(await Run(), RunStatus.TargetNotFound, 1, 0);
    }

    [Fact]
    public async Task Value_that_does_not_stick_stops_the_run()
    {
        _no.OnSet = _ => _no.Text = "other";
        AssertStopped(await Run(), RunStatus.VerifyFailed, 1, 1);
    }

    // Plan SC: SC-4
    [Fact]
    public async Task Stop_between_steps()
    {
        _phone.OnSet = _ => _stop.Cancel();
        AssertStopped(await Run(), RunStatus.StoppedByUser, 2, 2);
    }

    [Fact]
    public async Task Stop_just_before_an_action()
    {
        _ui.OnFind = _stop.Cancel;
        AssertStopped(await Run(), RunStatus.StoppedByUser, 1, 0);
    }

    [Fact]
    public async Task Stop_while_the_confirmation_is_open_wins_over_approval()
    {
        _confirm.OnCommit = _ => { _stop.Cancel(); return true; };
        AssertStopped(await Run(), RunStatus.StoppedByUser, 4, 2);
    }

    [Fact]
    public async Task Stop_while_waiting()
    {
        _ui.Windows[0].Elements.Remove(_no);
        _clock.OnDelay = _stop.Cancel;
        AssertStopped(await Run(), RunStatus.StoppedByUser, 1, 0);
    }

    [Fact]
    public async Task Denied_at_start_does_nothing()
    {
        _confirm.OnStart = _ => null;
        AssertStopped(await Run(), RunStatus.DeniedByUser, null, 0);
        Assert.DoesNotContain("started", _log.Entries);
    }

    [Fact]
    public async Task Denied_at_commit_does_not_press()
    {
        _confirm.OnCommit = _ => false;
        AssertStopped(await Run(), RunStatus.DeniedByUser, 4, 2);
    }

    [Fact]
    public async Task Edited_values_are_used()
    {
        _confirm.OnStart = _ => new Dictionary<string, string?> { ["no"] = "C2", ["phone"] = "011" };
        Assert.Equal(RunStatus.Done, (await Run()).Status);
        Assert.Equal("C2", _no.Text);
    }

    [Fact]
    public async Task Edited_values_are_checked_again()
    {
        _confirm.OnStart = _ => new Dictionary<string, string?> { ["no"] = "", ["phone"] = "011" };
        AssertStopped(await Run(), RunStatus.BlockedByPolicy, null, 0);
    }

    [Fact]
    public async Task Risky_button_name_asks_even_without_confirm()
    {
        _save.Name = "삭제";
        Assert.Equal(RunStatus.Done, (await Run(Steps.Replace(", \"confirm\": true", ""))).Status);
        Assert.Single(_confirm.Commits);
    }

    [Fact]
    public async Task Risky_button_without_a_later_check_is_not_pressed()
    {
        var steps = """{ "op": "invoke", "target": { "automation_id": "save" } }""";
        AssertStopped(await Run(steps), RunStatus.BlockedByPolicy, 1, 0);
    }

    [Fact]
    public async Task Screen_changed_after_approval_is_not_saved()
    {
        _confirm.OnCommit = _ => { _phone.Text = "999"; return true; };
        AssertStopped(await Run(), RunStatus.VerifyFailed, 4, 2);
    }

    [Fact]
    public async Task Button_changed_after_approval_is_not_pressed()
    {
        _confirm.OnCommit = _ => { _save.Name = "삭제"; return true; };
        AssertStopped(await Run(), RunStatus.VerifyFailed, 4, 2);
    }

    // Plan SC: SC-2. 이전 저장의 완료 문구가 남아 있으면 이번 저장의 근거가 되지 못한다.
    [Fact]
    public async Task Completion_text_already_on_screen_blocks_the_press()
    {
        _status.Text = "ok";
        AssertStopped(await Run(), RunStatus.VerifyFailed, 4, 2);
    }

    private const string SaveThenResultWindow = """
        { "op": "set_value", "target": { "automation_id": "no" }, "value": "{no}" },
        { "op": "expect", "target": { "automation_id": "no" }, "equals": "{no}" },
        { "op": "invoke", "target": { "automation_id": "save" }, "confirm": true },
        { "op": "window", "window": "결과" },
        { "op": "expect", "target": { "automation_id": "msg" }, "equals": "ok" }
        """;

    // Plan SC: SC-2. 이전 저장의 결과 창이 남아 있으면 이번 저장의 근거가 되지 못한다.
    [Fact]
    public async Task Result_window_left_open_blocks_the_press()
    {
        _save.OnInvoke = null;
        _ui.AddWindow("결과").Add(new FakeElement("msg", text: "ok"));
        AssertStopped(await Run(SaveThenResultWindow), RunStatus.VerifyFailed, 3, 1);
    }

    [Fact]
    public async Task Result_window_opened_by_the_press_is_accepted()
    {
        _save.OnInvoke = () => _ui.AddWindow("결과").Add(new FakeElement("msg", text: "ok"));
        Assert.Equal(RunStatus.Done, (await Run(SaveThenResultWindow)).Status);
    }

    // 저장한 뒤 원래 떠 있던 창으로 돌아가는 절차는 막지 않는다.
    [Fact]
    public async Task Window_already_open_without_the_completion_text_is_accepted()
    {
        var msg = new FakeElement("msg");
        _ui.AddWindow("결과").Add(msg);
        _save.OnInvoke = () => msg.Text = "ok";
        Assert.Equal(RunStatus.Done, (await Run(SaveThenResultWindow)).Status);
    }

    // Plan SC: SC-1. 확인창이 떠 있는 동안 다른 고객을 불러오면 저장하지 않는다.
    [Fact]
    public async Task Record_changed_after_approval_is_not_saved()
    {
        var shown = new FakeElement("shown", text: "C1");
        _ui.Windows[0].Elements.Add(shown);
        _confirm.OnCommit = _ => { shown.Text = "C2"; return true; };
        var steps = Steps.Replace("""{ "op": "expect", "target": { "automation_id": "no" }""", """{ "op": "expect", "target": { "automation_id": "shown" }""");
        AssertStopped(await Run(steps), RunStatus.VerifyFailed, 4, 2);
    }

    [Fact]
    public async Task Commit_shows_the_checked_record_and_values_from_earlier_windows()
    {
        _ui.AddWindow("다음").AddRange([new FakeElement("shown", text: "C1"), _save, _status]);
        var steps = """
            { "op": "set_value", "target": { "automation_id": "phone" }, "value": "{phone}" },
            { "op": "window", "window": "다음" },
            { "op": "expect", "target": { "automation_id": "shown" }, "equals": "{no}" },
            { "op": "invoke", "target": { "automation_id": "save" }, "confirm": true },
            { "op": "expect", "target": { "automation_id": "status" }, "equals": "ok" }
            """;
        Assert.Equal(RunStatus.Done, (await Run(steps)).Status);
        Assert.Equal([new FieldValue("연락처 (앞 창에서 입력)", "010"), new FieldValue("번호", "C1")], Assert.Single(_confirm.Commits).Fields);
    }

    [Fact]
    public async Task Empty_optional_value_leaves_the_screen_as_it_is()
    {
        var memo = new FakeElement("memo", text: "기존 메모");
        _ui.Windows[0].Elements.Add(memo);
        var steps = """
            { "op": "set_value", "target": { "automation_id": "memo" }, "value": "{memo}" },
            { "op": "expect", "target": { "automation_id": "memo" }, "equals": "{memo}" },
            """ + Steps;
        AssertStopped(await Run(steps), RunStatus.Done, null, 3);
        Assert.Equal("기존 메모", memo.Text);
    }

    // 값이 비어 확인 단계가 없어지면 저장을 확인할 수 없으므로 누르지 않는다.
    [Theory]
    [InlineData("{memo}", "ok", "no_check_before_risky_button")]
    [InlineData("C1", "{memo}", "no_check_after_risky_button")]
    public async Task Press_needs_checks_that_are_not_skipped(string before, string after, string reason)
    {
        _no.Text = "C1";
        var steps = """
            { "op": "expect", "target": { "automation_id": "no" }, "equals": "BEFORE" },
            { "op": "invoke", "target": { "automation_id": "save" }, "confirm": true },
            { "op": "expect", "target": { "automation_id": "status" }, "equals": "AFTER" }
            """.Replace("BEFORE", before).Replace("AFTER", after);
        var r = await Run(steps);
        AssertStopped(r, RunStatus.BlockedByPolicy, 2, 0);
        Assert.Equal(reason, r.Reason);
    }

    // Plan SC: SC-2
    [Fact]
    public async Task Unconfirmed_save_is_unknown_and_not_retried()
    {
        _save.OnInvoke = null;
        AssertStopped(await Run(), RunStatus.ResultUnknown, 5, 3);
    }

    [Fact]
    public async Task Stop_after_the_press_is_unknown()
    {
        _save.OnInvoke = _stop.Cancel;
        var r = await Run();
        Assert.Equal((RunStatus.ResultUnknown, 3), (r.Status, _ui.Actions.Count));
    }

    [Fact]
    public async Task Error_during_the_press_is_unknown()
    {
        _save.OnInvoke = () => throw new InvalidOperationException("비밀 값");
        var r = await Run();
        AssertStopped(r, RunStatus.ResultUnknown, 4, 3);
        Assert.DoesNotContain("비밀", r.Reason);
    }

    [Fact]
    public async Task Press_that_never_returns_is_unknown()
    {
        using var release = new ManualResetEventSlim();
        _save.OnInvoke = release.Wait;
        var steps = Steps.Replace("\"confirm\": true", "\"confirm\": true, \"timeout_seconds\": 1");
        AssertStopped(await Run(steps), RunStatus.ResultUnknown, 4, 3);
        release.Set();
    }

    [Fact]
    public async Task Error_before_the_press_is_failed()
    {
        _no.OnSet = _ => throw new InvalidOperationException();
        AssertStopped(await Run(), RunStatus.Failed, 1, 1);
    }

    // Plan SC: SC-5
    [Fact]
    public async Task Same_name_from_another_path_is_blocked()
    {
        _ui.Windows.Clear();
        _ui.AddWindow("W", path: @"C:\Temp\PracticeApp.exe").Add(_no);
        AssertStopped(await Run(), RunStatus.BlockedByPolicy, 1, 0);
    }

    [Fact]
    public async Task Process_not_on_the_list_is_blocked_before_asking()
    {
        var asked = false;
        _confirm.OnStart = p => { asked = true; return p.Values; };
        var procedure = ProcedureJson.Parse("""
            { "target": { "process": "Bank", "window": "W" }, "params": [],
              "steps": [ { "op": "read", "target": { "name": "n" }, "label": "l" } ] }
            """);
        var policy = PcPolicy.Parse("""{ "backend": "https://a.test", "data_boundary": "internal", "allowed_processes": [] }""");
        var r = await new ProcedureRunner(_ui, _confirm, _log, policy, _clock)
            .RunAsync(new RunRequest("n", procedure, new Dictionary<string, string?>(), null), _stop.Token);
        AssertStopped(r, RunStatus.BlockedByPolicy, null, 0);
        Assert.False(asked);
    }

    [Fact]
    public async Task Invalid_procedure_is_blocked_on_the_pc() =>
        AssertStopped(await Run("""{ "op": "invoke", "target": { "automation_id": "save" }, "confirm": true }"""),
            RunStatus.BlockedByPolicy, null, 0);

    [Fact]
    public async Task Start_that_cannot_be_logged_does_nothing()
    {
        _log.FailStart = true;
        AssertStopped(await Run(), RunStatus.Failed, null, 0);
    }

    [Fact]
    public async Task Press_that_cannot_be_logged_is_not_done()
    {
        _log.FailCommitting = true;
        AssertStopped(await Run(), RunStatus.Failed, 4, 2);
    }

    [Fact]
    public async Task Failing_to_log_the_end_keeps_the_result()
    {
        _log.FailFinish = true;
        var r = await Run();
        Assert.Equal((RunStatus.Done, false), (r.Status, r.FinishLogged));
    }

    [Fact]
    public async Task Next_window_must_belong_to_the_same_process()
    {
        _ui.AddWindow("Next", pid: 2).Add(new FakeElement("n", text: "v"));
        var steps = """
            { "op": "read", "target": { "automation_id": "no" }, "label": "번호" },
            { "op": "window", "window": "Next" },
            { "op": "read", "target": { "automation_id": "n" }, "label": "값" }
            """;
        AssertStopped(await Run(steps), RunStatus.TargetNotFound, 2, 0);
    }

    [Fact]
    public async Task Reads_are_returned_and_placeholders_are_filled_once()
    {
        var steps = """
            { "op": "set_value", "target": { "automation_id": "no" }, "value": "{no}" },
            { "op": "read", "target": { "automation_id": "no" }, "label": "번호" }
            """;
        var r = await Run(steps, new() { ["no"] = "{phone}", ["phone"] = "x" });
        Assert.Equal([new FieldValue("번호", "{phone}")], r.Reads);
    }
}
