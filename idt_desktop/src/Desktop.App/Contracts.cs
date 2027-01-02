using System.Text.Json;

namespace IdtDesktop.App;

// Design Ref: windows-desktop-agent §4.2 — 백엔드와 같은 JSON (idt/tests/fixtures/desktop_contract/api).
public sealed record LlmStatus(string Boundary, string? Model, bool Allowed);

public sealed record ProcedureInfo(string Id, string ProcedureKey, int Version, string Name, string Description, JsonElement Definition);

public sealed record InterpretRequest(string Text, string DeviceId, bool AllowExternal);

public sealed record InterpretedValue(string Name, string? Value, string? Problem);

public sealed record InterpretResponse(string Outcome, string? RunId, ProcedureInfo? Procedure, IReadOnlyList<InterpretedValue> Values);

public sealed record RunUpdate(string Status, int? StoppedStep, bool ValuesEdited);

public interface IBackend
{
    Task<LlmStatus> GetStatusAsync(string deviceId, CancellationToken stop);
    Task<IReadOnlyList<ProcedureInfo>> GetProceduresAsync(CancellationToken stop);
    Task<InterpretResponse> InterpretAsync(InterpretRequest request, CancellationToken stop);
    Task<string> CreateRunAsync(string procedureId, string deviceId, CancellationToken stop);
    Task UpdateRunAsync(string runId, RunUpdate update, CancellationToken stop);
}

/// <param name="status">응답을 받지 못했으면 null.</param>
public sealed class BackendException(int? status, string code) : Exception(code)
{
    public const string Unreachable = "UNREACHABLE";

    public int? Status { get; } = status;
    public string Code { get; } = code;
}

public sealed class SessionExpiredException() : Exception("SESSION_EXPIRED");
