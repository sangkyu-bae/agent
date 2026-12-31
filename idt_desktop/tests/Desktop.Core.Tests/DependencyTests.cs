using IdtDesktop.Core;
using Xunit;

namespace IdtDesktop.Core.Tests;

public class DependencyTests
{
    // Design Ref: §9.2 — Core 는 .NET 기본 라이브러리만 참조한다 (LLM SDK, FlaUI, WPF, HTTP 금지).
    [Fact]
    public void Core_references_only_the_base_library()
    {
        var refs = typeof(ProcedureRunner).Assembly.GetReferencedAssemblies().Select(a => a.Name!).ToList();
        Assert.All(refs, r => Assert.StartsWith("System.", r));
        Assert.DoesNotContain("System.Net.Http", refs);
    }
}
