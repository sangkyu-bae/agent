using System.Diagnostics;
using System.Runtime.InteropServices;
using IdtDesktop.Core;

namespace IdtDesktop.Uia;

/// <summary>보이는 최상위 창과 그 프로그램의 실행 파일 경로를 읽는다.</summary>
internal static class NativeWindows
{
    private const uint QueryLimitedInformation = 0x1000;
    private const uint NullMessage = 0x0000;
    private const uint ClickMessage = 0x00F5;
    private const uint GetTextMessage = 0x000D;
    private const uint AbortIfHung = 0x0002;
    private const uint ReplyTimeoutMs = 2000;

    public static IReadOnlyList<UiWindow> OfProcess(string processName)
    {
        var ids = new HashSet<int>();
        foreach (var p in Process.GetProcessesByName(processName))
            using (p) ids.Add(p.Id);

        var windows = new List<UiWindow>();
        if (ids.Count == 0) return windows;
        EnumWindows((handle, _) =>
        {
            GetWindowThreadProcessId(handle, out var pid);
            if (ids.Contains((int)pid) && IsWindowVisible(handle))
                windows.Add(new UiWindow(handle, (int)pid, processName, PathOf(pid), TitleOf(handle)));
            return true;
        }, 0);
        return windows;
    }

    public static bool IsEnabled(nint window) => IsWindowEnabled(window);

    /// <summary>다른 프로그램의 컨트롤 글자. 상대가 응답하지 않으면 예외를 낸다.</summary>
    public static string TextOf(nint control)
    {
        var buffer = new char[4096];
        if (SendMessageTimeout(control, GetTextMessage, buffer.Length, buffer, AbortIfHung, ReplyTimeoutMs, out var length) == 0)
            throw new TimeoutException("컨트롤 글자를 읽지 못함");
        return new string(buffer, 0, (int)length);
    }

    /// <summary>클릭 메시지를 게시한다. 응답하지 않는 프로그램에는 나중에 실행될 수 있는 클릭을 남기지 않는다.</summary>
    public static void Click(nint button)
    {
        if (SendMessageTimeout(button, NullMessage, 0, null, AbortIfHung, ReplyTimeoutMs, out _) == 0)
            throw new TimeoutException("프로그램이 응답하지 않음");
        if (!PostMessage(button, ClickMessage, 0, 0)) throw new InvalidOperationException("클릭을 보내지 못함");
    }

    private static string TitleOf(nint handle)
    {
        var buffer = new char[512];
        return new string(buffer, 0, GetWindowText(handle, buffer, buffer.Length));
    }

    private static string? PathOf(uint pid)
    {
        var process = OpenProcess(QueryLimitedInformation, false, pid);
        if (process == 0) return null;
        try
        {
            var buffer = new char[1024];
            var length = (uint)buffer.Length;
            return QueryFullProcessImageName(process, 0, buffer, ref length) ? new string(buffer, 0, (int)length) : null;
        }
        finally
        {
            CloseHandle(process);
        }
    }

    private delegate bool EnumProc(nint handle, nint state);

    [DllImport("user32.dll")] private static extern bool EnumWindows(EnumProc callback, nint state);
    [DllImport("user32.dll")] private static extern bool IsWindowVisible(nint handle);
    [DllImport("user32.dll")] private static extern bool PostMessage(nint handle, uint message, nint w, nint l);
    [DllImport("user32.dll")] private static extern bool IsWindowEnabled(nint handle);
    [DllImport("user32.dll")] private static extern uint GetWindowThreadProcessId(nint handle, out uint processId);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] private static extern int GetWindowText(nint handle, [Out] char[] text, int max);
    [DllImport("kernel32.dll")] private static extern nint OpenProcess(uint access, bool inherit, uint processId);
    [DllImport("kernel32.dll")] private static extern bool CloseHandle(nint handle);

    [DllImport("kernel32.dll", CharSet = CharSet.Unicode)]
    private static extern bool QueryFullProcessImageName(nint process, uint flags, [Out] char[] path, ref uint length);

    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    private static extern nint SendMessageTimeout(
        nint handle, uint message, nint size, [Out] char[]? text, uint flags, uint timeoutMs, out nint result);
}
