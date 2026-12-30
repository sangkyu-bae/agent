using System.Runtime.InteropServices;
using System.Windows.Interop;
using System.Windows.Threading;

namespace IdtDesktop.App;

public enum StopCause { Hotkey, Button, SessionLocked }

public sealed class StopUnavailableException(string reason) : Exception(reason)
{
    public const string Hotkey = "stop_hotkey_unavailable";
    public const string Locked = "session_locked";
}

/// <summary>
/// 실행하는 동안 중지 단축키(Ctrl+Shift+F12)와 화면 잠금을 감시한다.
/// 앱 화면이 멈춰 있어도 신호를 받도록 전용 스레드에서 처리한다.
/// </summary>
// Design Ref: windows-desktop-agent §5.1, §8.3 10. Plan SC: SC-4
public sealed class StopSignals : IDisposable
{
    private const int HotkeyId = 1;
    private const uint ControlShiftNoRepeat = 0x0002 | 0x0004 | 0x4000;
    private const uint F12 = 0x7B;
    private const uint HotkeyMessage = 0x0312, SessionChangeMessage = 0x02B1;

    private readonly Action<StopCause> _onStop;
    private readonly TaskCompletionSource<HwndSource> _ready = new(TaskCreationOptions.RunContinuationsAsynchronously);
    private readonly Thread _thread;
    private readonly HwndSource _window;

    private StopSignals(Action<StopCause> onStop)
    {
        _onStop = onStop;
        _thread = new Thread(Listen) { IsBackground = true, Name = "stop-signals" };
        _thread.SetApartmentState(ApartmentState.STA);
        _thread.Start();
        _window = _ready.Task.GetAwaiter().GetResult();
    }

    /// <exception cref="StopUnavailableException">단축키를 쓸 수 없거나 화면이 이미 잠겨 있다.</exception>
    public static StopSignals Open(Action<StopCause> onStop) => Open(onStop, ReadLocked);

    internal static StopSignals Open(Action<StopCause> onStop, Func<bool?> readLocked)
    {
        var signals = new StopSignals(onStop);
        // 알림을 먼저 등록하고 지금 상태를 읽어야 그 사이의 잠금을 놓치지 않는다.
        if (readLocked() == false) return signals;
        signals.Dispose();
        throw new StopUnavailableException(StopUnavailableException.Locked);
    }

    private void Listen()
    {
        HwndSource? window = null;
        try
        {
            window = new HwndSource(new HwndSourceParameters("idt-stop-signals") { WindowStyle = 0, Width = 0, Height = 0 });
            window.AddHook(OnMessage);
            if (!RegisterHotKey(window.Handle, HotkeyId, ControlShiftNoRepeat, F12)
                || !WTSRegisterSessionNotification(window.Handle, 0))
                throw new StopUnavailableException(StopUnavailableException.Hotkey);
            _ready.SetResult(window);
        }
        catch (Exception e)
        {
            Release(window);
            _ready.SetException(e as StopUnavailableException ?? new StopUnavailableException(StopUnavailableException.Hotkey));
            return;
        }
        Dispatcher.Run();   // 끝나면 WPF 가 창을 없앤다
    }

    private static void Release(HwndSource? window)
    {
        if (window is null) return;
        Unregister(window);
        window.Dispose();
    }

    private static void Unregister(HwndSource window)
    {
        WTSUnRegisterSessionNotification(window.Handle);
        UnregisterHotKey(window.Handle, HotkeyId);
    }

    private nint OnMessage(nint handle, int message, nint w, nint l, ref bool handled)
    {
        if (CauseOf((uint)message, (int)w) is { } cause) _onStop(cause);
        return 0;
    }

    // 사용자가 화면을 볼 수 없게 되는 변화: 콘솔 전환(2), 원격 연결 끊김(4), 로그오프(6), 잠금(7)
    private static StopCause? CauseOf(uint message, int code) => (message, code) switch
    {
        (HotkeyMessage, HotkeyId) => StopCause.Hotkey,
        (SessionChangeMessage, 2 or 4 or 6 or 7) => StopCause.SessionLocked,
        _ => null,
    };

    /// <returns>읽지 못하면 null.</returns>
    internal static bool? ReadLocked()
    {
        const int sessionInfoEx = 25, flagsOffset = 16;
        if (!WTSQuerySessionInformation(0, -1, sessionInfoEx, out var buffer, out var size)) return null;
        try
        {
            if (size < flagsOffset + sizeof(int)) return null;
            return Marshal.ReadInt32(buffer, flagsOffset) switch { 0 => true, 1 => false, _ => null };
        }
        finally
        {
            WTSFreeMemory(buffer);
        }
    }

    internal HwndSource WindowForTest => _window;

    internal void SendForTest(uint message, int code) => SendMessage(_window.Handle, message, code, 0);

    public void Dispose()
    {
        var dispatcher = _window.Dispatcher;
        if (dispatcher.HasShutdownStarted) return;
        // 창이 없어지기까지 몇 초가 걸릴 수 있어 단축키를 먼저 푼다. 늦으면 다음 실행을 시작할 수 없다.
        dispatcher.Invoke(() => Unregister(_window), DispatcherPriority.Send);
        dispatcher.InvokeShutdown();
    }

    [DllImport("user32.dll")] private static extern bool RegisterHotKey(nint window, int id, uint modifiers, uint key);
    [DllImport("user32.dll")] private static extern bool UnregisterHotKey(nint window, int id);
    [DllImport("user32.dll")] private static extern nint SendMessage(nint window, uint message, nint w, nint l);
    [DllImport("wtsapi32.dll")] private static extern bool WTSRegisterSessionNotification(nint window, uint flags);
    [DllImport("wtsapi32.dll")] private static extern bool WTSUnRegisterSessionNotification(nint window);
    [DllImport("wtsapi32.dll")] private static extern void WTSFreeMemory(nint memory);

    [DllImport("wtsapi32.dll", EntryPoint = "WTSQuerySessionInformationW")]
    private static extern bool WTSQuerySessionInformation(nint server, int session, int infoClass, out nint buffer, out int size);
}
