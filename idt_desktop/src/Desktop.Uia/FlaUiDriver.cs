using FlaUI.Core.AutomationElements;
using FlaUI.Core.Conditions;
using FlaUI.Core.Definitions;
using FlaUI.UIA3;
using IdtDesktop.Core;

namespace IdtDesktop.Uia;

// Design Ref: windows-desktop-agent §9.2 — 화면 읽기와 조작은 이 클래스로만 한다.
public sealed class FlaUiDriver : IUiDriver, IDisposable
{
    private readonly UIA3Automation _automation = new();

    public FlaUiDriver()
    {
        // 기본값이면 조작할 때마다 대상 창으로 포커스를 옮겨 직원의 입력을 끊고, 옮기지 못하면 2초씩 기다린다.
        _automation.NativeAutomation2.AutoSetFocus = 0;
    }

    public IReadOnlyList<UiWindow> FindWindows(string processName) => NativeWindows.OfProcess(processName);

    public IReadOnlyList<IUiElement> Find(UiWindow window, TargetSpec target)
    {
        var condition = ConditionOf(target);
        // 소유된 창(모달 등)은 주 창의 자식으로 나오고, 제목 표시줄에는 모든 창에 같은 버튼이 있어 제외한다.
        return [.. _automation.FromHandle(window.Handle).FindAllChildren()
            .Where(c => c.Properties.ControlType.ValueOrDefault is not (ControlType.Window or ControlType.TitleBar))
            .SelectMany(c => c.FindAll(TreeScope.Subtree, condition))
            .Select(e => new FlaUiElement(e, window.Handle))];
    }

    private AndCondition ConditionOf(TargetSpec target)
    {
        var f = _automation.ConditionFactory;
        var conditions = new List<ConditionBase>();
        if (target.AutomationId is { } id) conditions.Add(f.ByAutomationId(id));
        if (target.Name is { } name) conditions.Add(f.ByName(name));
        if (target.ControlType is { } type) conditions.Add(f.ByControlType(Enum.Parse<ControlType>(type.ToString())));
        return new AndCondition(conditions);
    }

    public void Dispose() => _automation.Dispose();
}
