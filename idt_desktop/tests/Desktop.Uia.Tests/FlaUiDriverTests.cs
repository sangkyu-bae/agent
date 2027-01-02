using System.Diagnostics;
using IdtDesktop.Core;
using Xunit;

namespace IdtDesktop.Uia.Tests;

// Design Ref: windows-desktop-agent §8.3-11, §11.4. 로그인한 화면이 필요하다.
[Collection("Ui"), Trait("Category", "Ui")]
public class FlaUiDriverTests
{
    [Fact]
    public void Finds_every_field_and_button_once()
    {
        using var app = new PracticeAppProcess();
        foreach (var id in new[] { "txtCustomerNo", "btnSearch", "lblCustomerNo", "lblName", "txtPhone", "btnSave", "lblStatus", "btnOpenReceipt" })
            Assert.Single(app.Driver.Find(app.Main, new TargetSpec { AutomationId = id }));

        app.Element(app.Main, "btnOpenReceipt").Invoke();
        var receipt = app.WaitWindow("접수 입력");
        foreach (var id in new[] { "txtReceiptCustomerNo", "cboCategory", "txtReceiptDate", "btnRegister", "lblReceiptStatus" })
        {
            Assert.Single(app.Driver.Find(receipt, new TargetSpec { AutomationId = id }));
            // 소유된 창은 UIA 트리에서 주 창의 자식으로 나온다. 다른 창의 요소를 섞으면 안 된다.
            Assert.Empty(app.Driver.Find(app.Main, new TargetSpec { AutomationId = id }));
        }
    }

    [Fact]
    public void Window_reports_the_executable_path()
    {
        using var app = new PracticeAppProcess();
        Assert.Equal(PracticeAppProcess.ExePath, app.Main.ExecutablePath, ignoreCase: true);
        Assert.Empty(app.Driver.FindWindows("NoSuchProgram"));
    }

    [Fact]
    public void Finds_by_name_and_type()
    {
        using var app = new PracticeAppProcess();
        var target = new TargetSpec { Name = "조회", ControlType = TargetControlType.Button };
        Assert.Equal("조회", app.Driver.Find(app.Main, target).Single().Name);
        Assert.Empty(app.Driver.Find(app.Main, target with { ControlType = TargetControlType.Edit }));
    }

    [Fact]
    public void Reads_labels_and_text_boxes()
    {
        using var app = new PracticeAppProcess();
        app.Element(app.Main, "txtCustomerNo").SetText("C1007");
        Assert.Equal("", app.Element(app.Main, "lblName").ReadText());
        app.Element(app.Main, "btnSearch").Invoke();
        Assert.Equal("C1007", app.Element(app.Main, "txtCustomerNo").ReadText());
        Assert.Equal("가상고객07", app.Element(app.Main, "lblName").ReadText());
        Assert.Equal("010-0000-0007", app.Element(app.Main, "txtPhone").ReadText());
    }

    [Fact]
    public void Button_that_opens_a_modal_window_returns()
    {
        using var app = new PracticeAppProcess();
        var watch = Stopwatch.StartNew();
        app.Element(app.Main, "btnOpenReceipt").Invoke();
        Assert.InRange(watch.ElapsedMilliseconds, 0, 3000);
        app.WaitWindow("접수 입력");
    }

    // 직원이 누를 수 없는 버튼은 프로그램도 누르지 않는다.
    [Fact]
    public void Window_behind_a_modal_window_cannot_be_used()
    {
        using var app = new PracticeAppProcess("--fault", "ErrorPopup");
        var save = app.Element(app.Main, "btnSave");
        Assert.True(save.IsEnabled);
        save.Invoke();
        app.WaitWindow("오류");
        Assert.False(save.IsEnabled);
        Assert.Throws<InvalidOperationException>(save.Invoke);
    }

    [Fact]
    public void Selects_only_an_existing_item()
    {
        using var app = new PracticeAppProcess();
        app.Element(app.Main, "btnOpenReceipt").Invoke();
        var combo = app.Element(app.WaitWindow("접수 입력"), "cboCategory");
        combo.SelectItem("민원");
        Assert.Equal("민원", combo.ReadText());
        Assert.Throws<InvalidOperationException>(() => combo.SelectItem("상담"));
        Assert.Equal("민원", combo.ReadText());
    }
}
