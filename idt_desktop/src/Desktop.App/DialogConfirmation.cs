using System.Windows;
using System.Windows.Threading;
using IdtDesktop.App.Views;
using IdtDesktop.Core;

namespace IdtDesktop.App;

/// <summary>확인창 2개를 띄우고 직원의 답을 기다린다. 중지 신호가 오면 창을 닫는다.</summary>
// Design Ref: windows-desktop-agent §5.1, D4
internal sealed class DialogConfirmation(Window? owner, Dispatcher dispatcher, IReadOnlyDictionary<string, string> problems) : IUserConfirmation
{
    public Task<IReadOnlyDictionary<string, string?>?> StartAsync(StartPrompt prompt, CancellationToken stop) =>
        ShowAsync(() => new StartConfirmWindow(prompt, problems), w => w.Confirmed, stop);

    public Task<bool> CommitAsync(CommitPrompt prompt, CancellationToken stop) =>
        ShowAsync(() => new CommitConfirmWindow(prompt), w => w.Approved, stop);

    private Task<TAnswer> ShowAsync<TWindow, TAnswer>(Func<TWindow> create, Func<TWindow, TAnswer> read, CancellationToken stop) where TWindow : Window =>
        dispatcher.InvokeAsync(() =>
        {
            stop.ThrowIfCancellationRequested();
            var window = create();
            window.Owner = owner;
            // 신호를 보낸 스레드가 화면을 기다리지 않도록 닫기를 예약만 한다.
            using var closing = stop.Register(() => dispatcher.BeginInvoke(window.Close));
            window.ShowDialog();
            stop.ThrowIfCancellationRequested();
            return read(window);
        }, DispatcherPriority.Normal, stop).Task;
}
