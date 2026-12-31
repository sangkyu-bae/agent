namespace IdtDesktop.Core;

/// <param name="ExecutablePath">읽을 수 없으면 null. 허용되지 않은 것으로 본다.</param>
public sealed record UiWindow(nint Handle, int ProcessId, string ProcessName, string? ExecutablePath, string Title);

/// <summary>화면 조작 수단. 호출은 화면이 응답할 때까지 멈출 수 있으므로 실행기가 제한 시간을 둔다.</summary>
public interface IUiDriver
{
    /// <summary>이름이 같은 프로그램의 보이는 창만 돌려준다.</summary>
    IReadOnlyList<UiWindow> FindWindows(string processName);

    IReadOnlyList<IUiElement> Find(UiWindow window, TargetSpec target);
}

public interface IUiElement
{
    string Name { get; }
    bool IsEnabled { get; }
    string ReadText();
    void SetText(string value);
    void SelectItem(string item);
    void Invoke();
}

public sealed record FieldValue(string Label, string Value);

public sealed record StartPrompt(
    string ProcedureName, string ProcessName, IReadOnlyList<ParamSpec> Params,
    IReadOnlyDictionary<string, string?> Values, string? RequestText);

public sealed record CommitPrompt(string ButtonName, IReadOnlyList<FieldValue> Fields);

public interface IUserConfirmation
{
    /// <returns>직원이 확인한 값. 취소하면 null.</returns>
    Task<IReadOnlyDictionary<string, string?>?> StartAsync(StartPrompt prompt, CancellationToken stop);

    Task<bool> CommitAsync(CommitPrompt prompt, CancellationToken stop);
}

/// <summary>실행 기록. Started 와 Committing 이 실패하면 실행기는 진행하지 않는다.</summary>
public interface IRunLog
{
    Task StartedAsync(CancellationToken stop);

    /// <summary>되돌리기 어려운 버튼을 누르기 직전. 앱이 비정상 종료돼도 눌렀을 가능성을 알 수 있게 한다.</summary>
    Task CommittingAsync(int step, CancellationToken stop);

    Task StepDoneAsync(int step);
    Task FinishedAsync(RunResult result);
}

public interface IClock
{
    DateTimeOffset Now { get; }
    Task Delay(TimeSpan time, CancellationToken stop);
}

public sealed class SystemClock : IClock
{
    public DateTimeOffset Now => DateTimeOffset.UtcNow;
    public Task Delay(TimeSpan time, CancellationToken stop) => Task.Delay(time, stop);
}
