using System.Net;
using System.Net.Http;
using IdtDesktop.Core;
using Xunit;

namespace IdtDesktop.App.Tests;

// Design Ref: windows-desktop-agent §4, §6.1
public sealed class BackendClientTests : IDisposable
{
    private readonly TempFolder _folder = new();
    private readonly StubHttp _http = new();
    private readonly TokenStore _tokens;
    private readonly BackendClient _client;
    private static readonly Uri Backend = new("http://localhost:8000");

    public BackendClientTests()
    {
        _tokens = new TokenStore(System.IO.Path.Combine(_folder.Path, "token"), Backend);
        _client = new BackendClient(Backend, _tokens, _http);
    }

    public void Dispose() { _client.Dispose(); _folder.Dispose(); }

    private void Api(Func<string, string?, (HttpStatusCode, string)> api) => _http.Reply = (line, token) => line switch
    {
        "POST /api/v1/auth/login" => (HttpStatusCode.OK, """{"access_token":"a1","refresh_token":"r1","token_type":"bearer"}"""),
        "POST /api/v1/auth/refresh" => (HttpStatusCode.OK, """{"access_token":"a2","token_type":"bearer"}"""),
        _ => api(line, token),
    };

    [Fact]
    public async Task Reads_the_shared_response_examples()
    {
        Api((line, _) => (HttpStatusCode.OK, Contract.Read(line.Contains("interpret") ? "api/interpret_matched.json" : "api/status_external.json")));
        await _client.LoginAsync("e", "p", default);
        Assert.Equal(new LlmStatus("external", "Fake 1", true), await _client.GetStatusAsync("dev", default));

        var r = await _client.InterpretAsync(new InterpretRequest("문장", "dev", true), default);
        Assert.Equal(("matched", "ID", "customer-phone-update"), (r.Outcome, r.RunId, r.Procedure!.ProcedureKey));
        Assert.Equal([new InterpretedValue("customer_no", "C1023", null), new InterpretedValue("phone", "010-1234-5678", null)], r.Values);
        Assert.Equal(7, ProcedureJson.Parse(r.Procedure.Definition.GetRawText()).Steps.Count);

        Assert.Equal("GET /api/v1/desktop/status?device_id=dev", _http.Requests[1].Line);
        Assert.Equal("a1", _http.Requests[1].Token);
        using var sent = System.Text.Json.JsonDocument.Parse(_http.Requests[2].Body);
        Assert.Equal(["text", "device_id", "allow_external"], sent.RootElement.EnumerateObject().Select(p => p.Name));
    }

    [Fact]
    public async Task Expired_token_is_refreshed_and_the_request_sent_once_more()
    {
        Api((_, token) => token == "a2" ? (HttpStatusCode.OK, """{"run_id":"R"}""") : (HttpStatusCode.Unauthorized, "{}"));
        await _client.LoginAsync("e", "p", default);
        Assert.Equal("R", await _client.CreateRunAsync("P", "dev", default));
        Assert.Equal(["a1", null, "a2"], _http.Requests.Skip(1).Select(r => r.Token));
    }

    [Fact]
    public async Task Still_unauthorized_after_refresh_ends_the_session()
    {
        Api((_, _) => (HttpStatusCode.Unauthorized, "{}"));
        await _client.LoginAsync("e", "p", default);
        await Assert.ThrowsAsync<SessionExpiredException>(() => _client.GetProceduresAsync(default));
        Assert.Equal(4, _http.Requests.Count);
        Assert.Null(_tokens.Load());
    }

    [Fact]
    public async Task Stored_token_resumes_the_session_without_login()
    {
        _tokens.Save("r0");
        Api((_, _) => (HttpStatusCode.OK, """{"procedures":[]}"""));
        Assert.True(await _client.ResumeAsync(default));
        Assert.Contains("r0", _http.Requests[0].Body);
        Assert.Empty(await _client.GetProceduresAsync(default));
    }

    [Fact]
    public async Task Rejected_stored_token_asks_for_login()
    {
        _tokens.Save("r0");
        _http.Reply = (_, _) => (HttpStatusCode.Unauthorized, """{"detail":"Invalid"}""");
        Assert.False(await _client.ResumeAsync(default));
        Assert.Null(_tokens.Load());
    }

    [Fact]
    public async Task Unreachable_backend_does_not_discard_the_stored_token()
    {
        _tokens.Save("r0");
        _http.Reply = (_, _) => throw new HttpRequestException("down");
        var e = await Assert.ThrowsAsync<BackendException>(() => _client.ResumeAsync(default));
        Assert.Equal((null, BackendException.Unreachable), (e.Status, e.Code));
        Assert.Equal("r0", _tokens.Load());
    }

    [Theory]
    [InlineData(403, """{"detail":{"code":"EXTERNAL_LLM_BLOCKED","message":"m"}}""", "EXTERNAL_LLM_BLOCKED")]
    [InlineData(409, """{"detail":"plain"}""", "HTTP_409")]
    [InlineData(500, "<html>", "HTTP_500")]
    [InlineData(302, "", "HTTP_302")]
    public async Task Error_responses_become_codes(int status, string body, string code)
    {
        Api((_, _) => ((HttpStatusCode)status, body));
        await _client.LoginAsync("e", "p", default);
        var e = await Assert.ThrowsAsync<BackendException>(() => _client.CreateRunAsync("P", "dev", default));
        Assert.Equal((status, code), (e.Status, e.Code));
    }

    [Fact]
    public async Task Malformed_success_is_an_error()
    {
        Api((_, _) => (HttpStatusCode.OK, "not json"));
        await _client.LoginAsync("e", "p", default);
        Assert.Equal("INVALID_RESPONSE", (await Assert.ThrowsAsync<BackendException>(() => _client.GetStatusAsync("d", default))).Code);
    }

    [Fact]
    public async Task Wrong_password_is_reported_and_nothing_is_stored()
    {
        _http.Reply = (_, _) => (HttpStatusCode.Unauthorized, """{"detail":"Invalid credentials"}""");
        Assert.Equal(401, (await Assert.ThrowsAsync<BackendException>(() => _client.LoginAsync("e", "p", default))).Status);
        Assert.Null(_tokens.Load());
        Assert.Single(_http.Requests);
    }

    [Fact]
    public async Task Run_update_uses_contract_names()
    {
        Api((_, _) => (HttpStatusCode.OK, "{}"));
        await _client.LoginAsync("e", "p", default);
        await _client.UpdateRunAsync("R", new RunUpdate("verify_failed", 3, true), default);
        Assert.Equal("PUT /api/v1/desktop/runs/R", _http.Requests[1].Line);
        Assert.Equal("""{"status":"verify_failed","stopped_step":3,"values_edited":true}""", _http.Requests[1].Body);
    }

    // 다른 주소로 넘어가면 토큰과 요청문이 정책에 없는 서버로 갈 수 있다.
    [Fact]
    public void Redirects_are_not_followed()
    {
        using var handler = BackendClient.CreateHandler();
        Assert.False(handler.AllowAutoRedirect);
    }
}
