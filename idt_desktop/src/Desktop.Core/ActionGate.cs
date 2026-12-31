namespace IdtDesktop.Core;

/// <summary>
/// 화면을 바꾸는 동작의 유일한 출입구. 중지 신호가 문을 닫으면 그 뒤에는 어떤 스레드도 동작을 시작하지 못하고,
/// 되돌리기 어려운 버튼을 눌렀는지도 같은 잠금 안에서 기록한다.
/// </summary>
// Plan SC: SC-4(중지 후 추가 동작 0건), SC-2(누른 뒤의 실패는 result_unknown)
internal sealed class ActionGate
{
    private readonly Lock _lock = new();
    private bool _closed;
    private bool _committed;

    public void Enter(bool commit)
    {
        lock (_lock)
        {
            if (_closed) throw new OperationCanceledException();
            _committed |= commit;
        }
    }

    public void Close() { lock (_lock) _closed = true; }

    public bool CloseAndReadCommitted()
    {
        lock (_lock)
        {
            _closed = true;
            return _committed;
        }
    }
}
