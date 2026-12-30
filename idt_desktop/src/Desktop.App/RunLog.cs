using System.Text.Json;
using IdtDesktop.Core;

namespace IdtDesktop.App;

internal static class StatusName
{
    public const string Running = "running";
    public static string Of(RunStatus status) => JsonNamingPolicy.SnakeCaseLower.ConvertName(status.ToString());
}

/// <summary>실행 기록을 로컬에 먼저 쓰고 서버에 알린다. 서버에는 값을 보내지 않는다(FR-18).</summary>
/// <param name="onStep">지금 처리할 단계 번호.</param>
public sealed class RunLog(
    IBackend backend, RunJournal journal, string runId, string procedureKey, int version,
    Func<StopCause?> stopCause, Action<int> onStep) : IRunLog
{
    private RunRecord _record = new() { RunId = runId, ProcedureKey = procedureKey, Version = version, StartedAt = journal.Now };

    public bool ValuesEdited { get; set; }

    public async Task StartedAsync(CancellationToken stop)
    {
        Save(_record with { StartedAt = journal.Now, ValuesEdited = ValuesEdited });
        await backend.UpdateRunAsync(runId, new RunUpdate(StatusName.Running, null, ValuesEdited), stop);
        onStep(1);
    }

    public Task CommittingAsync(int step, CancellationToken stop)
    {
        Save(_record with { Committed = true });
        return Task.CompletedTask;
    }

    public Task StepDoneAsync(int step)
    {
        Save(_record with { StepsDone = [.. _record.StepsDone, journal.Now] });
        onStep(step + 1);
        return Task.CompletedTask;
    }

    public async Task FinishedAsync(RunResult result)
    {
        var cause = result.Status is RunStatus.StoppedByUser or RunStatus.ResultUnknown ? stopCause() : null;
        Save(_record with
        {
            Status = StatusName.Of(result.Status), StoppedStep = result.StoppedStep, Reason = cause?.ToString() ?? result.Reason,
            Reads = result.Reads, FinishedAt = journal.Now, ValuesEdited = ValuesEdited,
        });
        // 중지한 뒤에도 결과는 알려야 하므로 중지 신호를 넘기지 않는다.
        await backend.UpdateRunAsync(runId, new RunUpdate(_record.Status!, _record.StoppedStep, ValuesEdited), CancellationToken.None);
        Save(_record with { Reported = true });
    }

    private void Save(RunRecord record)
    {
        journal.Save(record);
        _record = record;
    }
}
