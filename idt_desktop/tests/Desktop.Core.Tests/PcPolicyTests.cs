using IdtDesktop.Core;
using Xunit;

namespace IdtDesktop.Core.Tests;

public class PcPolicyTests
{
    private static string Json(string boundary = "internal", string backend = "https://agent.example.test") =>
        $$"""
        { "backend": "{{backend}}", "data_boundary": "{{boundary}}",
          "allowed_processes": [ { "name": "PracticeApp", "path": "C:\\Apps\\PracticeApp.exe" } ],
          "extra_risky_words": [ "마감" ] }
        """;

    [Theory]
    [InlineData("PracticeApp", @"C:\Apps\PracticeApp.exe", true)]
    [InlineData("practiceapp", @"c:\apps\practiceapp.EXE", true)]
    [InlineData("PracticeApp", @"C:\Temp\PracticeApp.exe", false)]
    [InlineData("Other", @"C:\Apps\PracticeApp.exe", false)]
    [InlineData("PracticeApp", null, false)]
    public void Process_needs_both_name_and_path(string name, string? path, bool allowed) =>
        Assert.Equal(allowed, PcPolicy.Parse(Json()).IsAllowed(name, path));

    [Theory]
    [InlineData("저장", true)]
    [InlineData("저 장(&S)", true)]
    [InlineData("신규 등록하기", true)]
    [InlineData("SAVE", true)]
    [InlineData("월 마감", true)]
    [InlineData("", true)]      // 이름을 알 수 없으면 확인을 받는다
    [InlineData("조회", false)]
    [InlineData("닫기", false)]
    public void Risky_buttons_are_found_by_name(string name, bool risky) =>
        Assert.Equal(risky, PcPolicy.Parse(Json()).IsRisky(name));

    [Theory]
    [InlineData("http://agent.example.test", false)]
    [InlineData("http://localhost.example.test", false)]
    [InlineData("http://localhost:8000", true)]
    [InlineData("http://127.0.0.1:8000", true)]
    [InlineData("https://agent.example.test", true)]
    [InlineData("not a url", false)]
    public void Backend_must_be_https_except_loopback(string backend, bool ok)
    {
        var e = Record.Exception(() => PcPolicy.Parse(Json(backend: backend)));
        Assert.Equal(ok, e is null);
    }

    [Theory]
    [InlineData("{")]
    [InlineData("{}")]
    [InlineData("""{ "backend": "https://a.test", "data_boundary": "internal", "allowed_processes": null }""")]
    public void Unreadable_policy_is_rejected(string json) =>
        Assert.Throws<InvalidDataException>(() => PcPolicy.Parse(json));

    [Fact]
    public void Unknown_boundary_is_rejected() =>
        Assert.Throws<InvalidDataException>(() => PcPolicy.Parse(Json("external")));

    // Plan SC: SC-6. 기본(배포용) 빌드는 정책 파일을 고쳐도 외부 LLM 을 열 수 없다.
    [Fact]
    public void External_test_boundary_depends_on_the_build()
    {
#if EXTERNAL_LLM_TEST
        Assert.Equal(DataBoundary.ExternalTest, PcPolicy.Parse(Json("external-test")).DataBoundary);
#else
        Assert.Throws<InvalidDataException>(() => PcPolicy.Parse(Json("external-test")));
#endif
    }
}
