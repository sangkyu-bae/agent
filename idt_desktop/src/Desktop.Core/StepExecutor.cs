namespace IdtDesktop.Core;

/// <summary>실행 1회의 단계 처리. 단계마다 창과 요소를 다시 찾는다.</summary>
internal sealed class StepExecutor(
    IUiDriver ui, IUserConfirmation confirm, IRunLog log, PcPolicy policy, IClock clock, ActionGate gate,
    Procedure procedure, IReadOnlyDictionary<string, string?> values, List<FieldValue> reads)
{
    private static readonly TimeSpan PollInterval = TimeSpan.FromMilliseconds(100);

    /// <summary>입력값을 써넣었거나 입력값과 같은지 확인한 칸.</summary>
    private sealed record Checked(string Window, TargetSpec Target, string Label, string Value);

    private readonly List<Checked> _checked = [];
    private string _windowTitle = procedure.Target.Window;
    private int? _processId;

    public Task ExecuteAsync(int number, CancellationToken stop)
    {
        var step = procedure.Steps[number - 1];
        if (IsSkipped(step)) return Task.CompletedTask;
        var limit = new Limit(clock, TimeSpan.FromSeconds(step.TimeoutSeconds));
        return step.Op switch
        {
            StepOp.Window => MoveToWindowAsync(step.Window!, limit, stop),
            StepOp.SetValue => EnterAsync(step, step.Value!, (e, v) => e.SetText(v), limit, stop),
            StepOp.Select => EnterAsync(step, step.Item!, (e, v) => e.SelectItem(v), limit, stop),
            StepOp.Invoke => InvokeAsync(number, step, limit, stop),
            StepOp.Read => ReadAsync(step, limit, stop),
            StepOp.Expect => CheckAsync(step, limit, stop),
            _ => throw new RunStoppedException(RunStatus.BlockedByPolicy, "unknown_op"),
        };
    }

    private string Fill(string text) => Template.Fill(text, values);

    /// <summary>직원이 비워 둔 선택 입력값만 쓰는 단계는 화면을 그대로 둔다.</summary>
    private bool IsSkipped(Step step)
    {
        var names = Template.Names(step.Value ?? step.Item ?? step.ExpectedText ?? "").ToList();
        return names.Count > 0 && names.All(n => string.IsNullOrWhiteSpace(values[n]));
    }

    private bool HasCheck(IEnumerable<Step> steps) => steps.Any(s => s.Op == StepOp.Expect && !IsSkipped(s));

    private async Task MoveToWindowAsync(string title, Limit limit, CancellationToken stop)
    {
        _windowTitle = title;
        await FindWindowAsync(limit, stop);
    }

    private async Task EnterAsync(Step step, string template, Action<IUiElement, string> write, Limit limit, CancellationToken stop)
    {
        var value = Fill(template);
        var element = await FindSingleAsync(step.Target!, limit, stop);
        await ActAsync(() => write(element, value), commit: false, limit, stop);
        await ExpectAsync(step.Target!, value, limit, stop);
        Remember(step.Target!, LabelOf(template, element), value);
    }

    private async Task CheckAsync(Step step, Limit limit, CancellationToken stop)
    {
        var expected = Fill(step.ExpectedText!);
        var element = await ExpectAsync(step.Target!, expected, limit, stop);
        // 고정 문구는 작업 중에 바뀔 수 있다. 어느 대상인지 알려 주는 것은 입력값과 비교한 칸이다.
        if (Template.Names(step.ExpectedText!).Any()) Remember(step.Target!, LabelOf(step.ExpectedText!, element), expected);
    }

    private void Remember(TargetSpec target, string label, string value)
    {
        var item = new Checked(_windowTitle, target, label, value);
        var known = _checked.FindIndex(c => c.Window == _windowTitle && c.Target == target);
        if (known < 0) _checked.Add(item);
        else _checked[known] = item;
    }

    private string LabelOf(string template, IUiElement element)
    {
        var labels = procedure.Params.Where(p => Template.Names(template).Contains(p.Name)).Select(p => p.Label);
        var label = string.Join(", ", labels);
        return label.Length > 0 ? label : element.Name;
    }

    private async Task ReadAsync(Step step, Limit limit, CancellationToken stop)
    {
        var element = await FindSingleAsync(step.Target!, limit, stop, needEnabled: false);
        reads.Add(new FieldValue(step.Label!, await CallAsync(element.ReadText, limit, stop)));
    }

    private async Task InvokeAsync(int number, Step step, Limit limit, CancellationToken stop)
    {
        var button = await FindSingleAsync(step.Target!, limit, stop);
        var name = await CallAsync(() => button.Name, limit, stop);
        var risky = step.Confirm == true || policy.IsRisky(name);
        if (risky)
        {
            await ApproveAsync(number, name, limit, stop);
            // 확인창이 떠 있는 동안 화면이 바뀔 수 있으므로 버튼과 값을 처음부터 다시 확인한다.
            limit = new Limit(clock, TimeSpan.FromSeconds(step.TimeoutSeconds));
            button = await FindSingleAsync(step.Target!, limit, stop);
            if (await CallAsync(() => button.Name, limit, stop) != name)
                throw new RunStoppedException(RunStatus.VerifyFailed, "button_changed");
            await ReadCheckedAsync(limit, stop);
            await EnsureCompletionNotShownAsync(number, limit, stop);
            await log.CommittingAsync(number, stop);
        }
        await ActAsync(button.Invoke, risky, limit, stop);
    }

    private async Task ApproveAsync(int number, string buttonName, Limit limit, CancellationToken stop)
    {
        // 절차에 표시가 빠진 위험 버튼이라도, 누른 뒤 결과를 확인할 단계가 없으면 누르지 않는다.
        if (!HasCheck(procedure.Steps.Skip(number)))
            throw new RunStoppedException(RunStatus.BlockedByPolicy, "no_check_after_risky_button");
        if (procedure.Steps[number - 1].Confirm == true && !HasCheck(procedure.Steps.Take(number - 1)))
            throw new RunStoppedException(RunStatus.BlockedByPolicy, "no_check_before_risky_button");
        var fields = await ReadCheckedAsync(limit, stop);
        if (!await confirm.CommitAsync(new CommitPrompt(buttonName, fields), stop))
            throw new RunStoppedException(RunStatus.DeniedByUser, "denied_at_commit");
        stop.ThrowIfCancellationRequested();
    }

    /// <summary>
    /// 지금 창에서 입력하거나 확인한 값을 다시 읽는다. 달라졌으면 중단한다.
    /// 앞 창은 닫혔을 수 있어 다시 읽지 않고, 그때의 값을 그렇게 표시한다.
    /// </summary>
    // Plan SC: SC-1
    private async Task<IReadOnlyList<FieldValue>> ReadCheckedAsync(Limit limit, CancellationToken stop)
    {
        var fields = new List<FieldValue>();
        foreach (var c in _checked)
        {
            if (c.Window != _windowTitle)
            {
                fields.Add(new FieldValue($"{c.Label} (앞 창에서 입력)", c.Value));
                continue;
            }
            var element = await FindSingleAsync(c.Target, limit, stop, needEnabled: false);
            var shown = await CallAsync(element.ReadText, limit, stop);
            if (shown != c.Value) throw new RunStoppedException(RunStatus.VerifyFailed, "entered_value_changed");
            fields.Add(new FieldValue(c.Label, shown));
        }
        return [.. fields.Distinct()];   // 같은 값을 입력칸과 표시란에서 모두 확인한 경우
    }

    // Plan SC: SC-2. 완료 문구가 누르기 전부터 보이면 누른 뒤의 완료를 구분할 수 없다.
    private async Task EnsureCompletionNotShownAsync(int number, Limit limit, CancellationToken stop)
    {
        // 확인할 창이 아직 없으면 완료 문구도 없다. 이미 떠 있는 창이면 문구가 있는지 본다.
        var title = _windowTitle;
        var next = procedure.Steps.Skip(number).First(s =>
        {
            if (s.Op == StepOp.Window) title = s.Window!;
            return s.Op == StepOp.Expect && !IsSkipped(s);
        });
        var expected = Fill(next.ExpectedText!);
        var shown = await CallAsync(() => ui.FindWindows(procedure.Target.Process)
            .Where(w => w.Title == title && w.ProcessId == _processId)
            .Any(w => ui.Find(w, next.Target!).Any(e => e.ReadText() == expected)), limit, stop);
        if (shown) throw new RunStoppedException(RunStatus.VerifyFailed, "completion_already_shown");
    }

    private async Task<IUiElement> ExpectAsync(TargetSpec target, string expected, Limit limit, CancellationToken stop)
    {
        while (true)
        {
            var element = await FindSingleAsync(target, limit, stop, needEnabled: false);
            if (await CallAsync(element.ReadText, limit, stop) == expected) return element;
            await WaitAsync(limit, RunStatus.VerifyFailed, "unexpected_value", stop);
        }
    }

    private async Task<IUiElement> FindSingleAsync(TargetSpec target, Limit limit, CancellationToken stop, bool needEnabled = true)
    {
        while (true)
        {
            var window = await FindWindowAsync(limit, stop);
            var found = await CallAsync(() => ui.Find(window, target), limit, stop);
            if (found.Count == 1 && (!needEnabled || await CallAsync(() => found[0].IsEnabled, limit, stop))) return found[0];
            var reason = found.Count switch { 0 => "element_not_found", 1 => "element_disabled", _ => "element_ambiguous" };
            await WaitAsync(limit, RunStatus.TargetNotFound, reason, stop);
        }
    }

    private async Task<UiWindow> FindWindowAsync(Limit limit, CancellationToken stop)
    {
        while (true)
        {
            var all = await CallAsync(() => ui.FindWindows(procedure.Target.Process), limit, stop);
            var found = all.Where(w => w.Title == _windowTitle && (_processId is null || w.ProcessId == _processId)).ToList();
            // Plan SC: SC-5
            if (found.Any(w => !policy.IsAllowed(w.ProcessName, w.ExecutablePath)))
                throw new RunStoppedException(RunStatus.BlockedByPolicy, "path_not_allowed");
            if (found.Count == 1)
            {
                _processId = found[0].ProcessId;
                return found[0];
            }
            await WaitAsync(limit, RunStatus.TargetNotFound, found.Count == 0 ? "window_not_found" : "window_ambiguous", stop);
        }
    }

    private async Task WaitAsync(Limit limit, RunStatus status, string reason, CancellationToken stop)
    {
        if (limit.Passed) throw new RunStoppedException(status, reason);
        await clock.Delay(PollInterval, stop);
    }

    private Task ActAsync(Action action, bool commit, Limit limit, CancellationToken stop) =>
        CallAsync(() =>
        {
            gate.Enter(commit);
            action();
            return true;
        }, limit, stop);

    /// <summary>대상 프로그램이 응답하지 않아도 실행기가 멈추지 않도록 다른 스레드에서 부른다.</summary>
    private static async Task<T> CallAsync<T>(Func<T> call, Limit limit, CancellationToken stop)
    {
        try
        {
            return await Task.Run(call, stop).WaitAsync(limit.Total, stop);
        }
        catch (TimeoutException)
        {
            throw new RunStoppedException(RunStatus.Failed, "ui_not_responding");
        }
    }

    private sealed class Limit(IClock clock, TimeSpan total)
    {
        private readonly DateTimeOffset _until = clock.Now + total;
        public TimeSpan Total { get; } = total;
        public bool Passed => clock.Now >= _until;
    }
}
