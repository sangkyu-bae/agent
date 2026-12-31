using System.IO;
using System.Text;
using IdtDesktop.Core;
using Xunit;

namespace IdtDesktop.App.Tests;

// Design Ref: windows-desktop-agent §7.4, §3.4, FR-19
public sealed class StorageTests : IDisposable
{
    private static readonly Uri Backend = new("https://a.test");
    private readonly TempFolder _folder = new();
    private DateTimeOffset _now = new(2026, 12, 30, 0, 0, 0, TimeSpan.Zero);
    private readonly RunJournal _journal;
    private readonly FakeBackend _backend = new();

    public StorageTests() => _journal = new RunJournal(Path.Combine(_folder.Path, "runs"), () => _now);

    public void Dispose() => _folder.Dispose();

    private string TokenFile => Path.Combine(_folder.Path, "token");

    private void AssertNotInFiles(string secret)
    {
        var files = Directory.GetFiles(_folder.Path, "*", SearchOption.AllDirectories);
        Assert.NotEmpty(files);
        foreach (var file in files)
        {
            var bytes = File.ReadAllBytes(file);
            Assert.True(bytes.AsSpan().IndexOf(Encoding.UTF8.GetBytes(secret)) < 0, file);
            Assert.True(bytes.AsSpan().IndexOf(Encoding.Unicode.GetBytes(secret)) < 0, file);
        }
    }

    [Fact]
    public void Refresh_token_is_encrypted_on_disk()
    {
        new TokenStore(TokenFile, Backend).Save("secret-token");
        AssertNotInFiles("secret-token");
        Assert.Equal("secret-token", new TokenStore(TokenFile, Backend).Load());
    }

    [Fact]
    public void Token_is_not_used_for_another_backend()
    {
        new TokenStore(TokenFile, Backend).Save("t");
        Assert.Null(new TokenStore(TokenFile, new Uri("https://b.test")).Load());
    }

    [Fact]
    public void Damaged_token_file_is_treated_as_missing()
    {
        File.WriteAllText(TokenFile, "garbage");
        Assert.Null(new TokenStore(TokenFile, Backend).Load());
    }

    [Fact]
    public void Device_id_is_created_once_and_accepted_by_the_backend_rule()
    {
        var file = Path.Combine(_folder.Path, "device");
        var id = DeviceId.LoadOrCreate(file);
        Assert.Matches("^[A-Za-z0-9-]{1,36}$", id);
        Assert.Equal(id, DeviceId.LoadOrCreate(file));
        File.WriteAllText(file, "bad id!");
        Assert.Matches("^[A-Za-z0-9-]{1,36}$", DeviceId.LoadOrCreate(file));
    }

    private RunLog Log(StopCause? cause = null) => new(_backend, _journal, "R", "key", 1, () => cause, _ => { });

    [Fact]
    public async Task Start_is_saved_locally_before_the_server_is_told()
    {
        var existed = false;
        _backend.OnUpdate = _ => { existed = _journal.Load().Count == 1; return null; };
        await Log().StartedAsync(default);
        Assert.True(existed);
        Assert.Equal(["R running  False"], _backend.Calls);
    }

    [Fact]
    public async Task Start_fails_when_the_server_does_not_accept_it()
    {
        _backend.OnUpdate = _ => new BackendException(null, BackendException.Unreachable);
        await Assert.ThrowsAsync<BackendException>(() => Log().StartedAsync(default));
    }

    [Fact]
    public async Task Unreported_result_is_kept_and_sent_again()
    {
        var log = Log();
        await log.StartedAsync(default);
        _backend.OnUpdate = _ => new BackendException(500, "HTTP_500");
        var result = new RunResult(RunStatus.VerifyFailed, 3, "unexpected_value", [new FieldValue("이름", "가상고객07")]);
        await Assert.ThrowsAsync<BackendException>(() => log.FinishedAsync(result));
        AssertNotInFiles("가상고객07");
        await _journal.ResendAsync(_backend, default);
        Assert.False(_journal.Load().Single().Reported);

        _backend.OnUpdate = _ => null;
        await _journal.ResendAsync(_backend, default);
        Assert.True(_journal.Load().Single().Reported);
        Assert.Equal("R verify_failed 3 False", _backend.Calls[^1]);
        var count = _backend.Calls.Count;
        await _journal.ResendAsync(_backend, default);
        Assert.Equal(count, _backend.Calls.Count);
    }

    [Theory]
    [InlineData(409, true)]
    [InlineData(404, true)]
    [InlineData(403, false)]   // 다른 사용자로 로그인한 경우. 원래 사용자가 로그인하면 보낸다
    [InlineData(503, false)]
    public async Task Only_a_final_refusal_stops_resending(int status, bool settled)
    {
        _journal.Save(new RunRecord { RunId = "R", ProcedureKey = "k", Version = 1, StartedAt = _now, Status = "done" });
        _backend.OnUpdate = _ => new BackendException(status, "X");
        await _journal.ResendAsync(_backend, default);
        Assert.Equal(settled, _journal.Load().Single().Reported);
    }

    // Plan SC: SC-2 — 앱이 실행 중에 꺼졌다
    [Theory]
    [InlineData(false, "failed")]
    [InlineData(true, "result_unknown")]
    public async Task Interrupted_run_is_closed_on_next_start(bool committed, string status)
    {
        var log = Log();
        await log.StartedAsync(default);
        await log.StepDoneAsync(1);
        if (committed) await log.CommittingAsync(2, default);

        _journal.CloseInterrupted();
        await _journal.ResendAsync(_backend, default);
        Assert.Equal($"R {status} 2 False", _backend.Calls[^1]);
    }

    [Fact]
    public async Task Stop_cause_is_recorded()
    {
        var log = Log(StopCause.SessionLocked);
        await log.StartedAsync(default);
        await log.FinishedAsync(new RunResult(RunStatus.StoppedByUser, 2, "stopped", []));
        Assert.Equal("SessionLocked", _journal.Load().Single().Reason);
    }

    [Fact]
    public void Records_older_than_30_days_are_deleted()
    {
        _journal.Save(new RunRecord { RunId = "old", ProcedureKey = "k", Version = 1, StartedAt = _now.AddDays(-31) });
        _journal.Save(new RunRecord { RunId = "new", ProcedureKey = "k", Version = 1, StartedAt = _now.AddDays(-29) });
        _journal.DeleteExpired();
        Assert.Equal(["new"], _journal.Load().Select(r => r.RunId));
    }

    [Fact]
    public void Damaged_record_does_not_hide_the_others()
    {
        _journal.Save(new RunRecord { RunId = "a", ProcedureKey = "k", Version = 1, StartedAt = _now });
        File.WriteAllText(Path.Combine(_folder.Path, "runs", "b.run"), "garbage");
        Assert.Single(_journal.Load());
    }

    [Theory]
    [InlineData("../x")]
    [InlineData("a\\b")]
    [InlineData("")]
    public void Run_id_cannot_choose_a_path(string id) =>
        Assert.Throws<ArgumentException>(() => _journal.Save(new RunRecord { RunId = id, ProcedureKey = "k", Version = 1, StartedAt = _now }));
}
