using Xunit;

namespace IdtDesktop.App.Tests;

// Design Ref: windows-desktop-agent §8.3 10. Plan SC: SC-4
[Collection("Hotkey")]
public class StopSignalsTests
{
    private const uint Hotkey = 0x0312, SessionChange = 0x02B1;
    private readonly List<StopCause> _causes = [];

    // 시험을 돌리는 동안 PC 가 잠겨 있어도 되도록 잠금 상태만 바꿔 넣는다.
    private StopSignals Open(bool? locked = false) => StopSignals.Open(c => { lock (_causes) _causes.Add(c); }, () => locked);

    [Fact]
    public void Hotkey_in_use_prevents_the_start()
    {
        using (Open()) Assert.Equal(StopUnavailableException.Hotkey, Assert.Throws<StopUnavailableException>(() => Open()).Message);
        using (Open()) { }   // 닫으면 다시 등록할 수 있다
    }

    [Theory]
    [InlineData(true)]
    [InlineData(null)]   // 상태를 모르면 시작하지 않는다
    public void Locked_or_unknown_screen_prevents_the_start(bool? locked)
    {
        Assert.Equal(StopUnavailableException.Locked, Assert.Throws<StopUnavailableException>(() => Open(locked)).Message);
        using (Open()) { }   // 실패해도 단축키를 놓아준다
    }

    [Theory]
    [InlineData(Hotkey, 1, StopCause.Hotkey)]
    [InlineData(SessionChange, 7, StopCause.SessionLocked)]   // 잠금
    [InlineData(SessionChange, 2, StopCause.SessionLocked)]   // 사용자 전환
    [InlineData(SessionChange, 4, StopCause.SessionLocked)]   // 원격 연결 끊김
    [InlineData(SessionChange, 6, StopCause.SessionLocked)]   // 로그오프
    public void Window_messages_become_stop_signals(uint message, int code, StopCause cause)
    {
        using var s = Open();
        s.SendForTest(message, code);
        Assert.Equal([cause], _causes);
    }

    [Fact]
    public void Hotkey_is_free_as_soon_as_it_is_closed_even_on_a_busy_pc()
    {
        var first = Open();
        first.WindowForTest.Disposed += (_, _) => Thread.Sleep(7000);   // PC 가 바빠 창이 늦게 없어지는 상황
        first.Dispose();
        using (Open()) { }
    }

    [Fact]
    public void Unlock_is_not_a_signal()
    {
        using var s = Open();
        s.SendForTest(SessionChange, 8);
        Assert.Empty(_causes);
    }

    [Fact]
    public void Lock_state_of_this_session_can_be_read() => Assert.NotNull(StopSignals.ReadLocked());
}
