using System.Net;
using System.Net.Http;
using System.Net.Http.Headers;
using System.Net.Http.Json;
using System.Text.Json;

namespace IdtDesktop.App;

// Design Ref: windows-desktop-agent §6.1 — 401 이면 토큰을 갱신하고 한 번만 다시 보낸다.
public sealed class BackendClient : IBackend, IDisposable
{
    // 서버가 LLM 을 최대 30초 기다리므로 그보다 길게 둔다.
    private static readonly TimeSpan Timeout = TimeSpan.FromSeconds(40);

    private static readonly JsonSerializerOptions Json = new()
    {
        PropertyNamingPolicy = JsonNamingPolicy.SnakeCaseLower,
        RespectNullableAnnotations = true,
        RespectRequiredConstructorParameters = true,
    };

    private readonly HttpClient _http;
    private readonly TokenStore _tokens;
    private readonly SemaphoreSlim _refreshing = new(1, 1);
    private string? _accessToken;

    public BackendClient(Uri backend, TokenStore tokens, HttpMessageHandler? handler = null)
    {
        _tokens = tokens;
        _http = new HttpClient(handler ?? CreateHandler()) { BaseAddress = backend, Timeout = Timeout };
    }

    /// <summary>다른 주소로 넘기는 응답을 따라가지 않는다. 토큰과 요청문은 정책에 적힌 서버로만 보낸다.</summary>
    internal static HttpClientHandler CreateHandler() => new() { AllowAutoRedirect = false, UseCookies = false };

    public async Task LoginAsync(string email, string password, CancellationToken stop)
    {
        var tokens = await SendAsync<LoginResponse>(HttpMethod.Post, "/api/v1/auth/login", new { email, password }, null, stop);
        _accessToken = tokens.AccessToken;
        _tokens.Save(tokens.RefreshToken);
    }

    /// <returns>저장된 토큰으로 이어서 쓸 수 있으면 true, 로그인이 필요하면 false.</returns>
    public async Task<bool> ResumeAsync(CancellationToken stop)
    {
        try
        {
            await RefreshAsync(null, stop);
            return true;
        }
        catch (SessionExpiredException)
        {
            return false;
        }
    }

    public async Task<int> GetUserIdAsync(CancellationToken stop) =>
        (await CallAsync<MeResponse>(HttpMethod.Get, "/api/v1/auth/me", null, stop)).Id;

    public async Task<LlmStatus> GetStatusAsync(string deviceId, CancellationToken stop) =>
        (await CallAsync<StatusResponse>(HttpMethod.Get, $"/api/v1/desktop/status?device_id={Uri.EscapeDataString(deviceId)}", null, stop)).Llm;

    public async Task<IReadOnlyList<ProcedureInfo>> GetProceduresAsync(CancellationToken stop) =>
        (await CallAsync<ProceduresResponse>(HttpMethod.Get, "/api/v1/desktop/procedures", null, stop)).Procedures;

    public Task<InterpretResponse> InterpretAsync(InterpretRequest request, CancellationToken stop) =>
        CallAsync<InterpretResponse>(HttpMethod.Post, "/api/v1/desktop/interpret", request, stop);

    public async Task<string> CreateRunAsync(string procedureId, string deviceId, CancellationToken stop) =>
        (await CallAsync<CreatedRun>(HttpMethod.Post, "/api/v1/desktop/runs", new { ProcedureId = procedureId, DeviceId = deviceId }, stop)).RunId;

    public Task UpdateRunAsync(string runId, RunUpdate update, CancellationToken stop) =>
        CallAsync<JsonElement>(HttpMethod.Put, $"/api/v1/desktop/runs/{Uri.EscapeDataString(runId)}", update, stop);

    private async Task<T> CallAsync<T>(HttpMethod method, string path, object? body, CancellationToken stop)
    {
        var used = _accessToken;
        if (used is not null)
        {
            try { return await SendAsync<T>(method, path, body, used, stop); }
            catch (BackendException e) when (e.Status == 401) { }
        }
        var renewed = await RefreshAsync(used, stop);
        try
        {
            return await SendAsync<T>(method, path, body, renewed, stop);
        }
        catch (BackendException e) when (e.Status == 401)
        {
            throw EndSession();
        }
    }

    /// <param name="used">거부당한 토큰. 그사이 다른 요청이 이미 갱신했으면 새 토큰을 그대로 쓴다.</param>
    private async Task<string> RefreshAsync(string? used, CancellationToken stop)
    {
        await _refreshing.WaitAsync(stop);
        try
        {
            if (_accessToken is { } current && current != used) return current;
            if (_tokens.Load() is not { } refreshToken) throw EndSession();
            var renewed = await SendAsync<RefreshResponse>(HttpMethod.Post, "/api/v1/auth/refresh", new { RefreshToken = refreshToken }, null, stop);
            return _accessToken = renewed.AccessToken;
        }
        catch (BackendException e) when (e.Status == 401)
        {
            throw EndSession();
        }
        finally
        {
            _refreshing.Release();
        }
    }

    private SessionExpiredException EndSession()
    {
        _accessToken = null;
        _tokens.Delete();
        return new SessionExpiredException();
    }

    // 예외에는 코드만 담는다. 응답 본문이나 요청 내용을 넣지 않는다.
    private async Task<T> SendAsync<T>(HttpMethod method, string path, object? body, string? token, CancellationToken stop)
    {
        using var request = new HttpRequestMessage(method, path);
        if (body is not null) request.Content = JsonContent.Create(body, body.GetType(), options: Json);
        if (token is not null) request.Headers.Authorization = new AuthenticationHeaderValue("Bearer", token);
        try
        {
            using var response = await _http.SendAsync(request, stop);
            var text = await response.Content.ReadAsStringAsync(stop);
            if (!response.IsSuccessStatusCode) throw new BackendException((int)response.StatusCode, CodeOf(response.StatusCode, text));
            return JsonSerializer.Deserialize<T>(text, Json) ?? throw new JsonException();
        }
        catch (JsonException)
        {
            throw new BackendException(200, "INVALID_RESPONSE");
        }
        catch (Exception e) when (e is HttpRequestException || (e is OperationCanceledException && !stop.IsCancellationRequested))
        {
            throw new BackendException(null, BackendException.Unreachable);
        }
    }

    private static string CodeOf(HttpStatusCode status, string body)
    {
        try
        {
            using var json = JsonDocument.Parse(body);
            if (json.RootElement is { ValueKind: JsonValueKind.Object } root
                && root.TryGetProperty("detail", out var detail) && detail.ValueKind == JsonValueKind.Object
                && detail.TryGetProperty("code", out var code) && code.GetString() is { } known)
                return known;
        }
        catch (Exception e) when (e is JsonException or InvalidOperationException) { }
        return $"HTTP_{(int)status}";
    }

    public void Dispose() => _http.Dispose();

    private sealed record LoginResponse(string AccessToken, string RefreshToken);
    private sealed record RefreshResponse(string AccessToken);
    private sealed record MeResponse(int Id);
    private sealed record StatusResponse(LlmStatus Llm);
    private sealed record ProceduresResponse(IReadOnlyList<ProcedureInfo> Procedures);
    private sealed record CreatedRun(string RunId);
}
