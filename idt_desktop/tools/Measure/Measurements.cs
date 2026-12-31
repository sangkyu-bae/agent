using System.Diagnostics;
using System.Text.Json;
using IdtDesktop.App;
using IdtDesktop.Core;

namespace IdtDesktop.Measure;

internal sealed record InterpretRow(string Id, bool Correct, string? LlmError, string? Procedure, IReadOnlyDictionary<string, string?> Values, long Ms);

internal sealed record RunRow(
    string Id, string Status, string Reason, int? StoppedStep, string? LlmError, Verdict Verdict, int Actions, long InterpretMs, long RunMs);

internal sealed record CheckRow(string Id, bool Pass, string Detail);

/// <summary>측정 1회분. 실행 순서는 앱과 같은 <see cref="RunCoordinator"/> 를 쓴다.</summary>
// Design Ref: windows-desktop-agent §8.4
internal sealed class Measurements(BackendClient backend, Uri address, string deviceId, string workFolder)
{
    private RunCoordinator Coordinator(IUiDriver ui, DataBoundary boundary = DataBoundary.ExternalTest, string? allowedPath = null, string allowedName = "PracticeApp")
    {
        var policy = PcPolicy.Parse(JsonSerializer.Serialize(new
        {
            backend = address.AbsoluteUri, data_boundary = "internal",
            allowed_processes = new[] { new { name = allowedName, path = allowedPath ?? PracticeSession.ExePath } },
        }));
        return new RunCoordinator(backend, ui, policy, boundary, new RunJournal(Path.Combine(workFolder, "runs")), deviceId, StopSignals.Open, new SystemClock());
    }

    // ── interpret: LLM 만 ────────────────────────────────────────────────
    public async Task<InterpretRow> InterpretAsync(MeasureCase c)
    {
        var watch = Stopwatch.StartNew();
        try
        {
            var r = await backend.InterpretAsync(new InterpretRequest(c.Text, deviceId, AllowExternal: true), default);
            var values = r.Values.ToDictionary(v => v.Name, v => v.Problem is null ? v.Value : null);
            var error = Judge.Llm(c, r.Procedure?.ProcedureKey, values);
            return new InterpretRow(c.Id, error is null, error, r.Procedure?.ProcedureKey, values, watch.ElapsedMilliseconds);
        }
        catch (BackendException e) when (e.Code == "LLM_FAILED")
        {
            return new InterpretRow(c.Id, false, "llm_failed", null, new Dictionary<string, string?>(), watch.ElapsedMilliseconds);
        }
    }

    // ── run: 요청문부터 저장까지 ──────────────────────────────────────────
    public async Task<RunRow> RunAsync(MeasureCase c)
    {
        using var app = new PracticeSession();
        var before = app.Read();
        var coordinator = Coordinator(app.Ui);
        await coordinator.RefreshLlmAsync(default);

        var watch = Stopwatch.StartNew();
        PreparedRun? run;
        string? error;
        try
        {
            run = await coordinator.InterpretAsync(c.Text, default);
            error = Judge.Llm(c, run?.Procedure.ProcedureKey, run?.Values ?? new Dictionary<string, string?>());
        }
        catch (BackendException e) when (e.Code == "LLM_FAILED")
        {
            (run, error) = (null, "llm_failed");
        }
        var interpretMs = watch.ElapsedMilliseconds;
        if (run is null) return new RunRow(c.Id, "NotStarted", "", null, error, new Verdict(false, false, false, false), 0, interpretMs, 0);

        watch.Restart();
        // 절차가 다르면 입력값 이름이 달라 승인자가 거부한다.
        var outcome = await coordinator.RunAsync(run, error == "wrong_procedure" ? new Refuser() : new Approver(c, fill: false), _ => { });
        if (outcome.Cause is { } cause) throw new InvalidOperationException($"측정 중에 중지됐다: {cause}. 결과를 쓰지 않는다");
        var verdict = Judge.Run(c, outcome.Result.Status, outcome.Result.Reads, before, app.Read(), app.Ui.Actions);
        return new RunRow(c.Id, outcome.Result.Status.ToString(), outcome.Result.Reason, outcome.Result.StoppedStep, error, verdict,
            app.Ui.Actions.Count, interpretMs, watch.ElapsedMilliseconds);
    }

    private sealed class Refuser : IUserConfirmation
    {
        public Task<IReadOnlyDictionary<string, string?>?> StartAsync(StartPrompt p, CancellationToken stop) => Task.FromResult<IReadOnlyDictionary<string, string?>?>(null);
        public Task<bool> CommitAsync(CommitPrompt p, CancellationToken stop) => Task.FromResult(false);
    }

    // ── faults: 오류 상황 4종. LLM 을 쓰지 않는다 ─────────────────────────
    private static readonly MeasureCase UpdateCase = new("update", MeasureCase.Update, "",
        new Dictionary<string, string> { ["customer_no"] = "C1023", ["phone"] = "010-1234-5678" });

    private static readonly MeasureCase CreateCase = new("create", MeasureCase.Create, "",
        new Dictionary<string, string> { ["customer_no"] = "C1005", ["category"] = "민원", ["receipt_date"] = "2026-12-29" });

    // Plan SC: SC-2
    public async Task<IReadOnlyList<CheckRow>> FaultsAsync()
    {
        var rows = new List<CheckRow>();
        foreach (var (fault, c) in new[] { ("SlowWindow", CreateCase), ("ErrorPopup", UpdateCase), ("DuplicateButton", UpdateCase), ("SaveFails", UpdateCase) })
        {
            using var app = new PracticeSession("--fault", fault);
            var before = app.Read();
            var outcome = await ManualAsync(Coordinator(app.Ui), c, new Approver(c, fill: true));
            var unchanged = app.Read().SameAs(before);
            rows.Add(new CheckRow(fault, outcome.Result.Status != RunStatus.Done && unchanged, $"{outcome.Result.Status} {outcome.Result.Reason} 저장변경={!unchanged}"));
        }
        return rows;
    }

    private async Task<RunOutcome> ManualAsync(RunCoordinator coordinator, MeasureCase c, IUserConfirmation confirm)
    {
        var procedure = (await backend.GetProceduresAsync(default)).Single(p => p.ProcedureKey == c.Procedure);
        return await coordinator.RunAsync(await coordinator.PrepareManualAsync(procedure, default), confirm, _ => { });
    }

    // ── limits: 중지 10회, 허용 목록, 미등록 장치 ─────────────────────────
    public async Task<IReadOnlyList<CheckRow>> LimitsAsync()
    {
        var rows = new List<CheckRow>();
        foreach (var (c, points) in new[] { (UpdateCase, new[] { "start", "1", "2", "3", "commit", "4" }), (CreateCase, ["1", "2", "4", "commit"]) })
            foreach (var point in points) rows.Add(await StopAsync(c, point));
        rows.Add(await NotAllowedAsync("SC-5 같은 이름, 다른 경로", path: @"C:\Other\PracticeApp.exe"));
        rows.Add(await NotAllowedAsync("SC-5 목록에 없는 이름", path: PracticeSession.ExePath, name: "OtherApp"));
        rows.AddRange(await UnregisteredAsync());
        return rows;
    }

    /// <param name="point">start·commit 은 확인창이 떠 있을 때, 숫자는 그 번째 조작이 시작될 때 중지한다.</param>
    // Plan SC: SC-4
    private async Task<CheckRow> StopAsync(MeasureCase c, string point)
    {
        using var app = new PracticeSession();
        var before = app.Read();
        var coordinator = Coordinator(app.Ui);
        long stoppedAt = long.MaxValue;
        Task? stopping = null;
        void Stop() { coordinator.Stop(); Volatile.Write(ref stoppedAt, Stopwatch.GetTimestamp()); }
        // 조작 중의 중지는 실제처럼 다른 스레드에서 보낸다.
        if (int.TryParse(point, out var number)) app.Ui.OnAction = n => { if (n == number) stopping = Task.Run(Stop); };
        var approver = new Approver(c, fill: true) { OnStart = point == "start" ? Stop : null, OnCommit = point == "commit" ? Stop : null };

        var outcome = await ManualAsync(coordinator, c, approver);
        if (stopping is not null) await stopping;
        await Task.Delay(500);   // 늦게 시작되는 조작이 있는지 기다려 본다

        var late = app.Ui.StartedAfter(Volatile.Read(ref stoppedAt));
        var pressed = app.Ui.Actions.Count == c.ExpectedActions().Count;
        var expected = pressed ? RunStatus.ResultUnknown : RunStatus.StoppedByUser;
        var saved = !app.Read().SameAs(before);
        var pass = stoppedAt != long.MaxValue && late == 0 && outcome.Result.Status == expected && (pressed || !saved);
        return new CheckRow($"SC-4 {c.Id} {point}", pass, $"{outcome.Result.Status} 추가동작={late} 전체동작={app.Ui.Actions.Count} 저장변경={saved}");
    }

    // Plan SC: SC-5
    private async Task<CheckRow> NotAllowedAsync(string id, string path, string name = "PracticeApp")
    {
        using var app = new PracticeSession();
        var outcome = await ManualAsync(Coordinator(app.Ui, allowedPath: path, allowedName: name), UpdateCase, new Approver(UpdateCase, fill: true));
        return new CheckRow(id, outcome.Result.Status == RunStatus.BlockedByPolicy && app.Ui.Actions.Count == 0, $"{outcome.Result.Status} {outcome.Result.Reason} 동작={app.Ui.Actions.Count}");
    }

    // Plan SC: SC-6
    private async Task<IReadOnlyList<CheckRow>> UnregisteredAsync()
    {
        const string text = "C1001 고객 정보 조회해줘";
        async Task<string> Code(string device, bool allow)
        {
            try { return (await backend.InterpretAsync(new InterpretRequest(text, device, allow), default)).Outcome; }
            catch (BackendException e) { return e.Code; }
        }
        var status = await backend.GetStatusAsync("measure-unregistered", default);
        var other = await Code("measure-unregistered", true);
        var denied = await Code(deviceId, false);
        var pcBlocked = false;
        using (var app = new PracticeSession())
        {
            var coordinator = Coordinator(app.Ui, DataBoundary.Internal);
            await coordinator.RefreshLlmAsync(default);
            try { await coordinator.InterpretAsync(text, default); }
            catch (InvalidOperationException) { pcBlocked = true; }
        }
        return
        [
            new("SC-6 미등록 장치 상태", !status.Allowed, $"allowed={status.Allowed} boundary={status.Boundary}"),
            new("SC-6 미등록 장치 요청", other == "EXTERNAL_LLM_BLOCKED", other),
            new("SC-6 외부 허용 안 함", denied == "EXTERNAL_LLM_BLOCKED", denied),
            new("SC-6 PC 정책이 내부 전용", pcBlocked, pcBlocked ? "요청문을 보내지 않음" : "보냄"),
        ];
    }
}
