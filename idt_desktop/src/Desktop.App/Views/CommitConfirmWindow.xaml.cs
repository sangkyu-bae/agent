using System.Windows;
using IdtDesktop.Core;

namespace IdtDesktop.App.Views;

/// <summary>확인 2. 되돌리기 어려운 버튼을 누르기 직전에 화면에서 다시 읽은 값을 보여 준다.</summary>
public partial class CommitConfirmWindow : Window
{
    public bool Approved { get; private set; }

    public CommitConfirmWindow(CommitPrompt prompt)
    {
        InitializeComponent();
        ButtonLine.Text = prompt.ButtonName.Length > 0 ? $"'{prompt.ButtonName}' 버튼을 누릅니다" : "이름을 읽을 수 없는 버튼을 누릅니다";
        Fields.ItemsSource = prompt.Fields;
        Loaded += (_, _) => { Activate(); CancelButton.Focus(); };
    }

    private void OnProceed(object sender, RoutedEventArgs e)
    {
        Approved = true;
        Close();
    }

    private void OnCancel(object sender, RoutedEventArgs e) => Close();
}
