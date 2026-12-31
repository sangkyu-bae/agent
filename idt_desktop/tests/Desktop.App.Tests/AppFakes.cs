using System.IO;
using System.Net;
using System.Net.Http;
using IdtDesktop.Core;

namespace IdtDesktop.App.Tests;

internal sealed class TempFolder : IDisposable
{
    public string Path { get; } = Directory.CreateTempSubdirectory("idt-app-").FullName;
    public void Dispose() => Directory.Delete(Path, recursive: true);
}

internal static class Contract
{
    public static string Read(string name) =>
        File.ReadAllText(System.IO.Path.Combine(AppContext.BaseDirectory, "contract", name));
}

/// <summary>요청을 기록하고 정해 둔 응답을 돌려준다.</summary>
internal sealed class StubHttp : HttpMessageHandler
{
    public List<(string Line, string? Token, string Body)> Requests { get; } = [];
    public Func<string, string?, (HttpStatusCode, string)> Reply { get; set; } = (_, _) => (HttpStatusCode.OK, "{}");

    protected override async Task<HttpResponseMessage> SendAsync(HttpRequestMessage request, CancellationToken stop)
    {
        var line = $"{request.Method} {request.RequestUri!.PathAndQuery}";
        var token = request.Headers.Authorization?.Parameter;
        var body = request.Content is null ? "" : await request.Content.ReadAsStringAsync(stop);
        lock (Requests) Requests.Add((line, token, body));
        var (status, json) = Reply(line, token);
        return new HttpResponseMessage(status) { Content = new StringContent(json) };
    }
}

internal sealed class FakeBackend : IBackend
{
    public LlmStatus Llm { get; set; } = new("external", "M", true);
    public List<string> Calls { get; } = [];
    public List<InterpretRequest> Interprets { get; } = [];
    public Func<RunUpdate, Exception?> OnUpdate { get; set; } = _ => null;

    public Task<LlmStatus> GetStatusAsync(string deviceId, CancellationToken stop) => Task.FromResult(Llm);
    public Task<IReadOnlyList<ProcedureInfo>> GetProceduresAsync(CancellationToken stop) => Task.FromResult<IReadOnlyList<ProcedureInfo>>([]);

    public Task<InterpretResponse> InterpretAsync(InterpretRequest request, CancellationToken stop)
    {
        Interprets.Add(request);
        return Task.FromResult(new InterpretResponse("no_procedure", null, null, []));
    }

    public Task<string> CreateRunAsync(string procedureId, string deviceId, CancellationToken stop)
    {
        Calls.Add($"create {procedureId}");
        return Task.FromResult("run-m");
    }

    public Task UpdateRunAsync(string runId, RunUpdate update, CancellationToken stop)
    {
        Calls.Add($"{runId} {update.Status} {update.StoppedStep} {update.ValuesEdited}");
        return OnUpdate(update) is { } e ? Task.FromException(e) : Task.CompletedTask;
    }
}
