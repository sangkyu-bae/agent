using IdtDesktop.Core;

namespace IdtDesktop.Core.Tests;

internal sealed class FakeElement(string id, string name = "", string text = "") : IUiElement
{
    public string Id { get; } = id;
    public string Name { get; set; } = name;
    public string Text { get; set; } = text;
    public bool IsEnabled { get; set; } = true;
    public List<string> Actions { get; set; } = [];
    public Action? OnInvoke { get; set; }
    public Action<string>? OnSet { get; set; }

    public string ReadText() => Text;
    public void SetText(string value) { Actions.Add($"set {Id}"); Text = value; OnSet?.Invoke(value); }
    public void SelectItem(string item) { Actions.Add($"select {Id}"); Text = item; }
    public void Invoke() { Actions.Add($"invoke {Id}"); OnInvoke?.Invoke(); }
}

internal sealed class FakeUi : IUiDriver
{
    public List<(UiWindow Window, List<FakeElement> Elements)> Windows { get; } = [];
    public List<string> Actions { get; } = [];
    public Action? OnFind { get; set; }

    public List<FakeElement> AddWindow(string title, int pid = 1, string path = @"C:\Apps\PracticeApp.exe")
    {
        var elements = new List<FakeElement>();
        Windows.Add((new UiWindow(Windows.Count + 1, pid, "PracticeApp", path, title), elements));
        return elements;
    }

    public IReadOnlyList<UiWindow> FindWindows(string processName) =>
        [.. Windows.Select(w => w.Window).Where(w => w.ProcessName == processName)];

    public IReadOnlyList<IUiElement> Find(UiWindow window, TargetSpec target)
    {
        OnFind?.Invoke();
        var found = Windows.Single(w => w.Window == window).Elements
            .Where(e => target.AutomationId is null || e.Id == target.AutomationId)
            .Where(e => target.Name is null || e.Name == target.Name).ToList();
        found.ForEach(e => e.Actions = Actions);
        return found;
    }
}

internal sealed class FakeConfirm : IUserConfirmation
{
    public Func<StartPrompt, IReadOnlyDictionary<string, string?>?> OnStart { get; set; } = p => p.Values;
    public Func<CommitPrompt, bool> OnCommit { get; set; } = _ => true;
    public List<CommitPrompt> Commits { get; } = [];

    public Task<IReadOnlyDictionary<string, string?>?> StartAsync(StartPrompt prompt, CancellationToken stop) =>
        Task.FromResult(OnStart(prompt));

    public Task<bool> CommitAsync(CommitPrompt prompt, CancellationToken stop)
    {
        Commits.Add(prompt);
        return Task.FromResult(OnCommit(prompt));
    }
}

internal sealed class FakeLog : IRunLog
{
    public bool FailStart { get; set; }
    public bool FailCommitting { get; set; }
    public bool FailFinish { get; set; }
    public List<string> Entries { get; } = [];

    public Task StartedAsync(CancellationToken stop) => Add("started", FailStart);
    public Task CommittingAsync(int step, CancellationToken stop) => Add($"committing {step}", FailCommitting);
    public Task StepDoneAsync(int step) => Add($"step {step}", false);
    public Task FinishedAsync(RunResult result) => Add($"finished {result.Status}", FailFinish);

    private Task Add(string entry, bool fail)
    {
        if (fail) return Task.FromException(new IOException("log"));
        Entries.Add(entry);
        return Task.CompletedTask;
    }
}

/// <summary>기다리는 대신 시각만 앞으로 옮긴다.</summary>
internal sealed class FakeClock : IClock
{
    public DateTimeOffset Now { get; private set; } = DateTimeOffset.UnixEpoch;
    public Action? OnDelay { get; set; }

    public Task Delay(TimeSpan time, CancellationToken stop)
    {
        stop.ThrowIfCancellationRequested();
        Now += time;
        OnDelay?.Invoke();
        return Task.CompletedTask;
    }
}
