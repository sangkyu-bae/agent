using System.IO;
using IdtDesktop.Core;

namespace IdtDesktop.App;

/// <summary>실행 1회의 로컬 기록. 화면에서 읽은 값이 들어가므로 암호화해 저장한다.</summary>
public sealed record RunRecord
{
    public required string RunId { get; init; }
    public required string ProcedureKey { get; init; }
    public required int Version { get; init; }
    public required DateTimeOffset StartedAt { get; init; }

    /// <summary>끝난 단계와 시각.</summary>
    public IReadOnlyList<DateTimeOffset> StepsDone { get; init; } = [];

    /// <summary>되돌리기 어려운 버튼을 누르기 직전까지 갔는가.</summary>
    public bool Committed { get; init; }

    /// <summary>최종 상태. 실행 중이거나 비정상 종료되면 null.</summary>
    public string? Status { get; init; }
    public int? StoppedStep { get; init; }
    public string Reason { get; init; } = "";
    public bool ValuesEdited { get; init; }
    public IReadOnlyList<FieldValue> Reads { get; init; } = [];
    public DateTimeOffset? FinishedAt { get; init; }
    public bool Reported { get; init; }
}

// Design Ref: windows-desktop-agent §2.2 8번, §3.4, FR-19
public sealed class RunJournal(string folder, Func<DateTimeOffset>? now = null)
{
    public static readonly TimeSpan KeepFor = TimeSpan.FromDays(30);

    private readonly Func<DateTimeOffset> _now = now ?? (() => DateTimeOffset.UtcNow);

    public DateTimeOffset Now => _now();

    public void Save(RunRecord record) => ProtectedFile.Write(PathOf(record.RunId), record);

    public IReadOnlyList<RunRecord> Load() =>
        Directory.Exists(folder)
            ? [.. Directory.GetFiles(folder, "*.run").Select(ProtectedFile.Read<RunRecord>).OfType<RunRecord>().OrderBy(r => r.StartedAt)]
            : [];

    /// <summary>앱을 시작할 때 부른다. 끝나지 않은 기록은 앱이 실행 중에 종료된 것이다.</summary>
    // Plan SC: SC-2 — 버튼을 눌렀을 수 있으면 실패로 적지 않는다.
    public void CloseInterrupted()
    {
        foreach (var r in Load().Where(r => r.Status is null))
            Save(r with
            {
                Status = StatusName.Of(r.Committed ? RunStatus.ResultUnknown : RunStatus.Failed),
                StoppedStep = r.StepsDone.Count + 1,
                Reason = "app_terminated",
            });
    }

    public void DeleteExpired()
    {
        foreach (var r in Load().Where(r => r.StartedAt < Now - KeepFor)) File.Delete(PathOf(r.RunId));
    }

    /// <summary>서버에 알리지 못한 결과를 다시 보낸다. 실패하면 다음 기회에 다시 시도한다.</summary>
    public async Task ResendAsync(IBackend backend, CancellationToken stop)
    {
        foreach (var r in Load().Where(r => r is { Status: not null, Reported: false }))
        {
            try
            {
                await backend.UpdateRunAsync(r.RunId, new RunUpdate(r.Status!, r.StoppedStep, r.ValuesEdited), stop);
            }
            catch (BackendException e) when (e.Status is 404 or 409 or 422)
            {
                // 다시 보내도 결과가 같다. 로컬 기록에만 남긴다.
            }
            catch (BackendException)
            {
                continue;
            }
            Save(r with { Reported = true });
        }
    }

    // 실행 ID 는 서버가 정한 값이므로 다른 폴더를 가리키지 못하게 한다.
    private string PathOf(string runId)
    {
        if (runId.Length is 0 or > 64 || !runId.All(c => char.IsAsciiLetterOrDigit(c) || c == '-')) throw new ArgumentException("run_id");
        return Path.Combine(folder, runId + ".run");
    }
}
