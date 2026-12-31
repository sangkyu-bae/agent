namespace IdtDesktop.Core;

// Design Ref: windows-desktop-agent §2.2, §6.3, §11.1 — 검사는 모두 조작 직전에 한다.
public sealed class ProcedureRunner(IUiDriver ui, IUserConfirmation confirm, IRunLog log, PcPolicy policy, IClock clock)
{
    public async Task<RunResult> RunAsync(RunRequest request, CancellationToken stop)
    {
        var reads = new List<FieldValue>();
        var gate = new ActionGate();
        // Cancel() 이 반환되기 전에 문이 닫히므로 그 뒤에는 새 동작이 시작되지 않는다.
        using var onStop = stop.Register(gate.Close);
        var step = 0;
        RunResult result;
        try
        {
            var values = await PrepareAsync(request, stop);
            var session = new StepExecutor(ui, confirm, log, policy, clock, gate, request.Procedure, values, reads);
            for (step = 1; step <= request.Procedure.Steps.Count; step++)
            {
                stop.ThrowIfCancellationRequested();
                await session.ExecuteAsync(step, stop);
                await IgnoreFailure(log.StepDoneAsync, step);
            }
            result = new RunResult(RunStatus.Done, null, "", reads);
        }
        catch (Exception e)
        {
            var (status, reason) = Describe(e, stop);
            if (gate.CloseAndReadCommitted()) status = RunStatus.ResultUnknown;
            result = new RunResult(status, step == 0 ? null : step, reason, reads);
        }
        return result with { FinishLogged = await IgnoreFailure(log.FinishedAsync, result) };
    }

    private async Task<IReadOnlyDictionary<string, string?>> PrepareAsync(RunRequest request, CancellationToken stop)
    {
        var procedure = request.Procedure;
        if (ProcedureValidator.Validate(procedure) is [var first, ..])
            throw new RunStoppedException(RunStatus.BlockedByPolicy, $"invalid_procedure_{first.Rule}");
        if (!policy.IsListed(procedure.Target.Process))
            throw new RunStoppedException(RunStatus.BlockedByPolicy, "process_not_allowed");

        var prompt = new StartPrompt(request.ProcedureName, procedure.Target.Process, procedure.Params, request.Values, request.RequestText);
        var values = await confirm.StartAsync(prompt, stop)
            ?? throw new RunStoppedException(RunStatus.DeniedByUser, "denied_at_start");
        stop.ThrowIfCancellationRequested();
        if (procedure.Params.Any(p => ValueValidator.Check(p, values.GetValueOrDefault(p.Name)) is not null))
            throw new RunStoppedException(RunStatus.BlockedByPolicy, "invalid_value");

        await log.StartedAsync(stop);
        return procedure.Params.ToDictionary(p => p.Name, p => values.GetValueOrDefault(p.Name));
    }

    // 예외 메시지에는 화면 값이 섞일 수 있어 종류만 남긴다.
    private static (RunStatus, string) Describe(Exception e, CancellationToken stop) => e switch
    {
        _ when stop.IsCancellationRequested => (RunStatus.StoppedByUser, "stopped"),
        RunStoppedException s => (s.Status, s.Message),
        _ => (RunStatus.Failed, e.GetType().Name),
    };

    private static async Task<bool> IgnoreFailure<T>(Func<T, Task> write, T value)
    {
        try { await write(value); return true; }
        catch (Exception) { return false; }
    }
}
