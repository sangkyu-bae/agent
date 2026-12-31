namespace IdtDesktop.Core;

// Design Ref: windows-desktop-agent §3.4
public enum RunStatus
{
    Done, StoppedByUser, DeniedByUser, BlockedByPolicy, TargetNotFound, VerifyFailed, ResultUnknown, Failed,
}

public sealed record RunRequest(
    string ProcedureName, Procedure Procedure, IReadOnlyDictionary<string, string?> Values, string? RequestText);

/// <param name="Reason">원인 코드. 화면 값이나 입력값을 넣지 않는다.</param>
public sealed record RunResult(RunStatus Status, int? StoppedStep, string Reason, IReadOnlyList<FieldValue> Reads)
{
    public bool FinishLogged { get; init; } = true;
}

internal sealed class RunStoppedException(RunStatus status, string reason) : Exception(reason)
{
    public RunStatus Status { get; } = status;
}
