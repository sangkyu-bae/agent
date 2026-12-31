using System.Reflection;
using Xunit;

namespace IdtDesktop.App.Tests;

public class DependencyTests
{
    // Design Ref: §9.2, §7.4 — 앱과 그 하위 어셈블리는 LLM SDK 를 참조하지 않는다.
    [Fact]
    public void App_and_its_libraries_reference_only_known_assemblies()
    {
        string[] known = ["System", "Microsoft.Win32.", "Presentation", "WindowsBase", "FlaUI.", "Interop.UIAutomationClient", "Desktop.Core", "Desktop.Uia", "netstandard", "mscorlib"];
        foreach (var name in new[] { "Desktop.App", "Desktop.Uia", "Desktop.Core" })
            Assert.All(Assembly.Load(name).GetReferencedAssemblies(), r => Assert.Contains(known, k => r.Name!.StartsWith(k)));
    }

    // 계획서 §4.1 — 확인창을 대신 승인하는 코드는 측정 도구에만 둔다.
    [Fact]
    public void App_confirms_only_through_its_windows()
    {
        var types = typeof(BackendClient).Assembly.GetTypes().Where(t => t is { IsInterface: false } && t.IsAssignableTo(typeof(IdtDesktop.Core.IUserConfirmation)));
        Assert.Equal(["DialogConfirmation", "EditWatcher"], types.Select(t => t.Name).Order());
    }
}
