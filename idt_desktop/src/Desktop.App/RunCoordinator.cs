using IdtDesktop.Core;

namespace IdtDesktop.App;

/// <param name="Problems">서버가 비운 값의 이유. 이름 → missing | invalid_format | not_in_request</param>
public sealed record PreparedRun(
    string RunId, ProcedureInfo Procedure, IReadOnlyDictionary<string, string?> Values,
    IReadOnlyDictionary<string, string> Problems, string? RequestText, bool FromLlm);

public sealed record RunOutcome(RunResult Result, StopCause? Cause);

public sealed record LlmAvailability(string Boundary, string? Model, bool CanSend)
{
    public static readonly LlmAvailability Unknown = new("unknown", null, false);

    // Plan SC: SC-6 — 외부 모델은 서버와 PC 정책이 모두 허용할 때만 쓴다. 모르는 위치는 막는다.
    public static LlmAvailability From(LlmStatus status, DataBoundary pc) => new(status.Boundary, status.Model,
        status.Allowed && status.Boundary switch
        {
            "internal" => true,
            "external" => pc == DataBoundary.ExternalTest,
            _ => false,
        });
}

/// <summary>요청 해석과 실행 1회를 처음부터 끝까지 이어 준다. 화면을 모른다.</summary>
// Design Ref: windows-desktop-agent §2.2
public sealed class RunCoordinator(
    IBackend backend, IUiDriver ui, PcPolicy policy, DataBoundary boundary, RunJournal journal, string deviceId,
    Func<Action<StopCause>, IDisposable> openSignals, IClock clock)
{
    private readonly Lock _lock = new();
    private Active? _active;
    private LlmAvailability _llm = LlmAvailability.Unknown;

    private sealed class Active { public readonly CancellationTokenSource Stop = new(); public StopCause? Cause; }

    public async Task<LlmAvailability> RefreshLlmAsync(CancellationToken stop)
    {
        _llm = LlmAvailability.Unknown;
        return _llm = LlmAvailability.From(await backend.GetStatusAsync(deviceId, stop), boundary);
    }

    /// <returns>맞는 절차가 없으면 null.</returns>
    public async Task<PreparedRun?> InterpretAsync(string text, CancellationToken stop)
    {
        // FR-08 — PC 정책이 허용하지 않으면 요청문을 서버에도 보내지 않는다.
        if (!_llm.CanSend) throw new InvalidOperationException("llm_not_available");
        var r = await backend.InterpretAsync(new InterpretRequest(text, deviceId, boundary == DataBoundary.ExternalTest), stop);
        if (r.Outcome == "no_procedure") return null;
        if (r is not { RunId: { } runId, Procedure: { } procedure }) throw new BackendException(200, "INVALID_RESPONSE");
        return new PreparedRun(runId, procedure,
            r.Values.ToDictionary(v => v.Name, v => v.Problem is null ? v.Value : null),
            r.Values.Where(v => v.Problem is not null).ToDictionary(v => v.Name, v => v.Problem!), text, FromLlm: true);
    }

    public async Task<PreparedRun> PrepareManualAsync(ProcedureInfo procedure, CancellationToken stop) =>
        new(await backend.CreateRunAsync(procedure.Id, deviceId, stop), procedure,
            new Dictionary<string, string?>(), new Dictionary<string, string>(), null, FromLlm: false);

    public void Stop() => Stop(StopCause.Button);

    private void Stop(StopCause cause)
    {
        lock (_lock)
        {
            if (_active is null) return;
            _active.Cause ??= cause;
            _active.Stop.Cancel();
        }
    }

    public async Task<RunOutcome> RunAsync(PreparedRun run, IUserConfirmation confirm, Action<int> onStep)
    {
        var active = new Active();
        lock (_lock)
        {
            if (_active is not null) throw new InvalidOperationException("already_running");
            _active = active;
        }
        try
        {
            var log = new RunLog(backend, journal, run.RunId, run.Procedure.ProcedureKey, run.Procedure.Version, () => active.Cause, onStep);
            var result = await ExecuteAsync(run, new EditWatcher(confirm, run, log), log, active.Stop.Token);
            return new RunOutcome(result, result.Status is RunStatus.StoppedByUser or RunStatus.ResultUnknown ? active.Cause : null);
        }
        finally
        {
            lock (_lock) _active = null;
            active.Stop.Dispose();
        }
    }

    private async Task<RunResult> ExecuteAsync(PreparedRun run, IUserConfirmation confirm, RunLog log, CancellationToken stop)
    {
        Procedure procedure;
        IDisposable signals;
        try
        {
            procedure = ProcedureJson.Parse(run.Procedure.Definition.GetRawText());
            signals = openSignals(Stop);
        }
        catch (InvalidProcedureException)
        {
            return await RefuseAsync(log, "invalid_procedure");
        }
        catch (StopUnavailableException e)
        {
            return await RefuseAsync(log, e.Message);
        }
        using (signals)
        {
            var runner = new ProcedureRunner(ui, confirm, log, policy, clock);
            // 앱 화면이 바빠도 실행과 중지가 늦어지지 않게 화면 스레드에서 떼어 놓는다.
            return await Task.Run(() => runner.RunAsync(new RunRequest(run.Procedure.Name, procedure, run.Values, run.RequestText), stop));
        }
    }

    private static async Task<RunResult> RefuseAsync(RunLog log, string reason)
    {
        var result = new RunResult(RunStatus.BlockedByPolicy, null, reason, []);
        try { await log.FinishedAsync(result); }
        catch (Exception) { return result with { FinishLogged = false }; }
        return result;
    }

    /// <summary>직원이 LLM 이 정한 값을 바꿨는지만 기록한다.</summary>
    private sealed class EditWatcher(IUserConfirmation inner, PreparedRun run, RunLog log) : IUserConfirmation
    {
        public async Task<IReadOnlyDictionary<string, string?>?> StartAsync(StartPrompt prompt, CancellationToken stop)
        {
            var confirmed = await inner.StartAsync(prompt, stop);
            log.ValuesEdited = run.FromLlm && confirmed is not null
                && prompt.Params.Any(p => confirmed.GetValueOrDefault(p.Name) != run.Values.GetValueOrDefault(p.Name));
            return confirmed;
        }

        public Task<bool> CommitAsync(CommitPrompt prompt, CancellationToken stop) => inner.CommitAsync(prompt, stop);
    }
}
