using System.Diagnostics;
using IdtDesktop.Core;

namespace IdtDesktop.Measure;

/// <summary>실제 조작을 그대로 전달하면서 무엇을 언제 시작했는지 기록한다.</summary>
internal sealed class RecordingDriver(IUiDriver inner) : IUiDriver
{
    private readonly List<(UiAction Action, long StartedAt)> _actions = [];

    /// <summary>조작이 시작될 때 몇 번째인지 알려 준다. 중지 시험에 쓴다.</summary>
    public Action<int>? OnAction { get; set; }

    public IReadOnlyList<UiAction> Actions { get { lock (_actions) return [.. _actions.Select(a => a.Action)]; } }

    public int StartedAfter(long timestamp) { lock (_actions) return _actions.Count(a => a.StartedAt > timestamp); }

    public IReadOnlyList<UiWindow> FindWindows(string processName) => inner.FindWindows(processName);

    public IReadOnlyList<IUiElement> Find(UiWindow window, TargetSpec target) =>
        [.. inner.Find(window, target).Select(e => new Element(this, e, target.AutomationId))];

    private void Record(string? id, string? value)
    {
        int count;
        lock (_actions)
        {
            _actions.Add((new UiAction(id, value), Stopwatch.GetTimestamp()));
            count = _actions.Count;
        }
        OnAction?.Invoke(count);
    }

    private sealed class Element(RecordingDriver owner, IUiElement inner, string? id) : IUiElement
    {
        public string Name => inner.Name;
        public bool IsEnabled => inner.IsEnabled;
        public string ReadText() => inner.ReadText();
        public void SetText(string value) { owner.Record(id, value); inner.SetText(value); }
        public void SelectItem(string item) { owner.Record(id, item); inner.SelectItem(item); }
        public void Invoke() { owner.Record(id, null); inner.Invoke(); }
    }
}
