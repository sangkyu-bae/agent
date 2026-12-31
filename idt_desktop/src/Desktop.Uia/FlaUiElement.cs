using FlaUI.Core.AutomationElements;
using FlaUI.Core.Definitions;
using IdtDesktop.Core;

namespace IdtDesktop.Uia;

internal sealed class FlaUiElement(AutomationElement element, nint window) : IUiElement
{
    public string Name => element.Properties.Name.ValueOrDefault ?? "";

    // 모달 창 뒤의 창은 그 안의 요소가 활성이어도 직원이 쓸 수 없다.
    public bool IsEnabled => NativeWindows.IsEnabled(window) && element.Properties.IsEnabled.ValueOrDefault;

    public string ReadText()
    {
        if (element.Patterns.Value.PatternOrDefault is { } value) return value.Value.Value ?? "";
        // 빈 Win32·WinForms 레이블의 Name 은 앞 레이블의 글자로 채워진다. 창 핸들이 있으면 실제 글자를 읽는다.
        var handle = element.Properties.NativeWindowHandle.ValueOrDefault;
        return handle != 0 && element.Properties.ControlType.ValueOrDefault == ControlType.Text
            ? NativeWindows.TextOf(handle)
            : Name;
    }

    public void SetText(string value)
    {
        var pattern = element.Patterns.Value.PatternOrDefault;
        if (pattern is null || pattern.IsReadOnly.Value) throw new InvalidOperationException("입력할 수 없는 요소");
        pattern.SetValue(value);
    }

    public void SelectItem(string item)
    {
        var expand = element.Patterns.ExpandCollapse.PatternOrDefault;
        expand?.Expand();
        try
        {
            var found = element.FindAllDescendants(f => f.ByControlType(ControlType.ListItem).And(f.ByName(item)));
            if (found.Length != 1) throw new InvalidOperationException("목록에서 항목을 하나로 정할 수 없음");
            found[0].Patterns.SelectionItem.Pattern.Select();
        }
        finally
        {
            expand?.Collapse();
        }
    }

    // Design Ref: windows-desktop-agent §11.4-1. WinForms 버튼이 모달 창을 열면 UIA Invoke 는 그 창이 닫힐 때까지
    // 반환되지 않고, 그동안 대상 프로그램은 다른 UIA 요청에도 응답하지 않는다. 창 핸들이 있는 버튼은 클릭 메시지를 게시한다.
    public void Invoke()
    {
        if (!NativeWindows.IsEnabled(window)) throw new InvalidOperationException("다른 창에 막혀 누를 수 없음");
        var handle = element.Properties.NativeWindowHandle.ValueOrDefault;
        if (handle != 0 && element.Properties.ClassName.ValueOrDefault?.Contains("button", StringComparison.OrdinalIgnoreCase) == true)
            NativeWindows.Click(handle);
        else
            element.Patterns.Invoke.Pattern.Invoke();
    }
}
