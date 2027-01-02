using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Interop;
using System.Windows.Threading;
using IdtDesktop.App.Views;
using IdtDesktop.Core;
using Xunit;

namespace IdtDesktop.App.Tests;

// Design Ref: windows-desktop-agent §5.4, §8.3 12
[Collection("Wpf")]
public class WindowTests
{
    private static readonly ParamSpec No = new() { Name = "no", Label = "고객번호", Type = ParamType.String, Pattern = "C[0-9]{4}", Required = true };
    private static readonly ParamSpec Kind = new() { Name = "kind", Label = "분류", Type = ParamType.Enum, Options = ["민원", "문의"], Required = true };

    private static StartConfirmWindow Start(string? no = "C1023", string? kind = "민원", string? problem = null) => new(
        new StartPrompt("고객 조회", "PracticeApp", [No, Kind], new Dictionary<string, string?> { ["no"] = no, ["kind"] = kind }, "원래 요청"),
        problem is null ? new Dictionary<string, string>() : new Dictionary<string, string> { ["no"] = problem });

    /// <summary>화면 밖에 창을 띄우고 시험 코드를 실행한 뒤 닫는다.</summary>
    internal static void OnScreen(Func<Window> create, Action<Window> check)
    {
        Exception? error = null;
        var thread = new Thread(() =>
        {
            try
            {
                var w = create();
                w.WindowStartupLocation = WindowStartupLocation.Manual;
                (w.Left, w.Top, w.ShowInTaskbar, w.ShowActivated) = (-5000, -5000, false, false);
                w.Show();
                w.Dispatcher.Invoke(() => { }, DispatcherPriority.ApplicationIdle);
                try { check(w); }
                finally { w.Close(); }
            }
            catch (Exception e) { error = e; }
            finally { Dispatcher.CurrentDispatcher.InvokeShutdown(); }
        });
        thread.SetApartmentState(ApartmentState.STA);
        thread.Start();
        Assert.True(thread.Join(TimeSpan.FromSeconds(30)));
        if (error is not null) throw new Xunit.Sdk.XunitException(error.ToString());
    }

    private static T Named<T>(Window w, string name) where T : class => Assert.IsAssignableFrom<T>(w.FindName(name));

    private static IEnumerable<T> All<T>(DependencyObject root) where T : DependencyObject
    {
        for (var i = 0; i < System.Windows.Media.VisualTreeHelper.GetChildrenCount(root); i++)
        {
            var child = System.Windows.Media.VisualTreeHelper.GetChild(root, i);
            if (child is T t) yield return t;
            foreach (var x in All<T>(child)) yield return x;
        }
    }

    private static string TextOf(Window w) => string.Join("\n", All<TextBlock>(w).Select(t => t.Text).Concat(All<TextBox>(w).Select(t => t.Text)));

    private static void Enter(Window w) => InputManager.Current.ProcessInput(
        new KeyEventArgs(Keyboard.PrimaryDevice, PresentationSource.FromVisual(w)!, 0, Key.Enter) { RoutedEvent = Keyboard.KeyDownEvent });

    [Fact]
    public void Enter_cancels_the_start_window_even_from_an_input()
    {
        OnScreen(() => Start(), w =>
        {
            var closed = false;
            w.Closed += (_, _) => closed = true;
            var box = All<TextBox>(w).First(t => !t.IsReadOnly);
            Keyboard.Focus(box);
            Enter(w);
            Assert.True(closed);
            Assert.Null(((StartConfirmWindow)w).Confirmed);
        });
    }

    [Fact]
    public void Enter_cancels_the_commit_window()
    {
        OnScreen(() => new CommitConfirmWindow(new CommitPrompt("저장(S)", [new FieldValue("새 연락처", "010-1234-5678")])), w =>
        {
            var text = TextOf(w);
            Assert.Contains("저장(S)", text);
            Assert.Contains("010-1234-5678", text);
            var closed = false;
            w.Closed += (_, _) => closed = true;
            Enter(w);
            Assert.True(closed);
            Assert.False(((CommitConfirmWindow)w).Approved);
        });
    }

    [Fact]
    public void Start_window_shows_what_will_run_and_returns_the_values()
    {
        OnScreen(() => Start(), w =>
        {
            foreach (var part in new[] { "고객 조회", "PracticeApp", "원래 요청", "고객번호", "분류", "C1023" }) Assert.Contains(part, TextOf(w));
            var run = Named<Button>(w, "RunButton");
            Assert.True(run.IsEnabled);
            run.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
            Assert.Equal(new Dictionary<string, string?> { ["no"] = "C1023", ["kind"] = "민원" }, ((StartConfirmWindow)w).Confirmed);
        });
    }

    [Fact]
    public void Run_is_disabled_until_every_value_is_valid()
    {
        OnScreen(() => Start(no: null, kind: null, problem: "not_in_request"), w =>
        {
            var run = Named<Button>(w, "RunButton");
            Assert.False(run.IsEnabled);
            Assert.Contains("요청문에서 확인되지 않은 값", TextOf(w));
            var box = All<TextBox>(w).First(t => !t.IsReadOnly);
            box.Text = "1023";
            Assert.False(run.IsEnabled);
            box.Text = " C1023 ";
            Assert.False(run.IsEnabled);
            All<ComboBox>(w).Single().SelectedItem = "문의";
            Assert.True(run.IsEnabled);
            run.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
            Assert.Equal("C1023", ((StartConfirmWindow)w).Confirmed!["no"]);
        });
    }

    private static readonly ParamSpec Memo = new() { Name = "memo", Label = "메모", Type = ParamType.String, Pattern = "[0-9]+", Required = false };

    private static StartConfirmWindow StartWithRejectedMemo() => new(
        new StartPrompt("고객 조회", "PracticeApp", [Memo], new Dictionary<string, string?> { ["memo"] = null }, "원래 요청"),
        new Dictionary<string, string> { ["memo"] = "invalid_format" });

    [Fact]
    public void Rejected_optional_value_blocks_the_run_until_corrected()
    {
        OnScreen(StartWithRejectedMemo, w =>
        {
            var run = Named<Button>(w, "RunButton");
            Assert.False(run.IsEnabled);
            Assert.Contains("형식이 맞지 않습니다", TextOf(w));
            All<TextBox>(w).First(t => !t.IsReadOnly).Text = "12";
            Assert.True(run.IsEnabled);
            Assert.DoesNotContain("형식이 맞지 않습니다", TextOf(w));
        });
    }

    [Fact]
    public void Rejected_optional_value_can_be_left_empty_on_purpose()
    {
        OnScreen(StartWithRejectedMemo, w =>
        {
            var run = Named<Button>(w, "RunButton");
            var leave = Assert.Single(All<CheckBox>(w));
            leave.IsChecked = true;
            Assert.True(run.IsEnabled);
            leave.IsChecked = false;
            Assert.False(run.IsEnabled);
            leave.IsChecked = true;
            run.RaiseEvent(new RoutedEventArgs(Button.ClickEvent));
            Assert.Null(((StartConfirmWindow)w).Confirmed!["memo"]);
        });
    }

    [Fact]
    public void Leaving_empty_is_offered_only_for_rejected_optional_values() =>
        OnScreen(() => Start(no: null, problem: "not_in_request"), w => Assert.Empty(All<CheckBox>(w)));

    [Fact]
    public void Stop_signal_from_another_thread_closes_the_window()
    {
        var closedByStop = false;
        OnScreen(() => new Window(), owner =>
        {
            using var stop = new CancellationTokenSource();
            var dialogs = new DialogConfirmation(null, owner.Dispatcher, new Dictionary<string, string>());
            var answer = Task.Run(() => dialogs.CommitAsync(new CommitPrompt("저장", []), stop.Token));
            _ = Task.Run(async () => { await Task.Delay(500); stop.Cancel(); });
            var frame = new DispatcherFrame();
            answer.ContinueWith(_ => frame.Continue = false);
            Dispatcher.PushFrame(frame);
            closedByStop = answer.IsCanceled || !answer.Result;
        });
        Assert.True(closedByStop);
    }

    [Theory]
    [InlineData(RunStatus.Done, null, true, "완료")]
    [InlineData(RunStatus.ResultUnknown, null, true, "저장되었는지 대상 프로그램에서 직접 확인하세요")]
    [InlineData(RunStatus.StoppedByUser, StopCause.SessionLocked, true, "화면이 잠겨")]
    [InlineData(RunStatus.ResultUnknown, StopCause.SessionLocked, true, "저장되었는지 대상 프로그램에서 직접 확인하세요")]
    [InlineData(RunStatus.Failed, null, false, "서버에 보고하지 못했습니다")]
    public void Result_texts(RunStatus status, StopCause? cause, bool logged, string part) =>
        Assert.Contains(part, Texts.Result(new RunOutcome(new RunResult(status, 2, "x", []) { FinishLogged = logged }, cause)));

    [Fact]
    public void Every_status_except_done_avoids_the_word_done()
    {
        foreach (var s in Enum.GetValues<RunStatus>().Where(s => s != RunStatus.Done))
            Assert.DoesNotContain("완료", Texts.Result(new RunOutcome(new RunResult(s, null, "", []), null)));
    }

    [Fact]
    public void Steps_are_described_with_labels()
    {
        var p = ProcedureJson.Parse(Contract.Read("procedures/customer_phone_update.json"));
        Assert.Equal("고객번호 입력", Texts.Step(p, 1));
        Assert.Equal("고객번호 확인", Texts.Step(p, 3));
        Assert.Equal("버튼 누르기", Texts.Step(p, 6));   // btnSave 같은 내부 이름은 보여 주지 않는다
        Assert.Equal("화면 확인", Texts.Step(p, 7));
    }
}
