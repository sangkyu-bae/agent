using System.Text.Json;

namespace IdtDesktop.Core;

public enum DataBoundary { Internal, ExternalTest }

public sealed record AllowedProcess
{
    public required string Name { get; init; }
    public required string Path { get; init; }
}

// Design Ref: windows-desktop-agent §7.3 — PC 가 스스로 지키는 정책. 백엔드가 바꿀 수 없다.
public sealed class PcPolicy
{
    // 정책 파일은 단어를 더할 수만 있고 이 목록을 줄일 수 없다.
    private static readonly string[] RiskyWords =
    [
        "저장", "등록", "삭제", "제거", "전송", "발송", "승인", "결재", "확정", "이체", "송금", "해지",
        "save", "submit", "delete", "send", "approve",
    ];

    private readonly IReadOnlyList<AllowedProcess> _processes;
    private readonly IReadOnlyList<string> _riskyWords;

    private PcPolicy(Uri backend, DataBoundary boundary, IReadOnlyList<AllowedProcess> processes, IEnumerable<string> extraWords)
    {
        Backend = backend;
        DataBoundary = boundary;
        _processes = processes;
        _riskyWords = [.. RiskyWords, .. extraWords.Select(Compact).Where(w => w.Length > 0)];
    }

    public Uri Backend { get; }
    public DataBoundary DataBoundary { get; }

    public static PcPolicy Parse(string json)
    {
        PolicyFile file;
        try
        {
            file = JsonSerializer.Deserialize<PolicyFile>(json, ProcedureJson.Options) ?? throw new JsonException("null");
        }
        catch (JsonException e)
        {
            throw new InvalidDataException($"정책 파일을 해석할 수 없다: {e.Path}", e);
        }
        return new PcPolicy(ReadBackend(file.Backend), ReadBoundary(file.DataBoundary), file.AllowedProcesses, file.ExtraRiskyWords);
    }

    public bool IsListed(string processName) => _processes.Any(p => Same(p.Name, processName));

    public bool IsAllowed(string processName, string? path) =>
        path is not null && _processes.Any(p => Same(p.Name, processName) && Same(p.Path, path));

    /// <summary>이름을 읽을 수 없는 버튼도 위험한 것으로 본다.</summary>
    public bool IsRisky(string buttonName)
    {
        var name = Compact(buttonName);
        return name.Length == 0 || _riskyWords.Any(w => name.Contains(w, StringComparison.OrdinalIgnoreCase));
    }

    private static Uri ReadBackend(string value)
    {
        if (Uri.TryCreate(value, UriKind.Absolute, out var uri)
            && (uri.Scheme == Uri.UriSchemeHttps || (uri.Scheme == Uri.UriSchemeHttp && uri.IsLoopback)))
            return uri;
        throw new InvalidDataException("backend 는 HTTPS 주소여야 한다 (localhost 만 HTTP 허용)");
    }

    private static DataBoundary ReadBoundary(string value) => value switch
    {
        "internal" => DataBoundary.Internal,
#if EXTERNAL_LLM_TEST
        "external-test" => DataBoundary.ExternalTest,
#endif
        _ => throw new InvalidDataException($"허용하지 않는 data_boundary: {value}"),
    };

    private static bool Same(string a, string b) => string.Equals(a, b, StringComparison.OrdinalIgnoreCase);

    // "저 장", "등록(&S)" 처럼 공백과 단축키 표시가 섞인 이름을 같게 본다.
    private static string Compact(string s) => string.Concat(s.Where(c => !char.IsWhiteSpace(c) && c != '&'));

    private sealed record PolicyFile
    {
        public required string Backend { get; init; }
        public required string DataBoundary { get; init; }
        public required IReadOnlyList<AllowedProcess> AllowedProcesses { get; init; }
        public IReadOnlyList<string> ExtraRiskyWords { get; init; } = [];
    }
}
