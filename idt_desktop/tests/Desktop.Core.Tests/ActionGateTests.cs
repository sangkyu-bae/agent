using IdtDesktop.Core;
using Xunit;

namespace IdtDesktop.Core.Tests;

// Plan SC: SC-4. 중지 신호와 동시에 다른 스레드에서 대기하던 동작이 뒤늦게 시작되는 경우를 막는다.
public class ActionGateTests
{
    [Fact]
    public void No_action_starts_after_close()
    {
        var gate = new ActionGate();
        gate.Enter(commit: false);
        gate.Close();
        Assert.Throws<OperationCanceledException>(() => gate.Enter(commit: true));
        Assert.False(gate.CloseAndReadCommitted());
    }

    [Fact]
    public void Commit_is_remembered()
    {
        var gate = new ActionGate();
        gate.Enter(commit: true);
        gate.Enter(commit: false);
        Assert.True(gate.CloseAndReadCommitted());
        Assert.Throws<OperationCanceledException>(() => gate.Enter(commit: false));
    }
}
