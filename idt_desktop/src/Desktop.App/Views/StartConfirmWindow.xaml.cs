using System.Windows;
using System.Windows.Automation;
using System.Windows.Controls;
using IdtDesktop.Core;

namespace IdtDesktop.App.Views;

/// <summary>확인 1. 실행할 절차와 값을 보여 주고, 비었거나 틀린 값은 직원이 입력한다.</summary>
// Design Ref: windows-desktop-agent §5.4
public partial class StartConfirmWindow : Window
{
    private sealed record Field(ParamSpec Spec, Func<string?> Read, TextBlock Problem, CheckBox? LeaveEmpty);

    private readonly List<Field> _fields = [];
    private readonly Dictionary<string, string> _serverProblems;

    /// <summary>실행을 누르지 않았으면 null.</summary>
    public IReadOnlyDictionary<string, string?>? Confirmed { get; private set; }

    public StartConfirmWindow(StartPrompt prompt, IReadOnlyDictionary<string, string> problems)
    {
        InitializeComponent();
        _serverProblems = new Dictionary<string, string>(problems);
        ProcedureName.Text = prompt.ProcedureName;
        ProcessName.Text = $"대상 프로그램: {prompt.ProcessName}";
        RequestText.Text = prompt.RequestText ?? "";
        RequestPanel.Visibility = prompt.RequestText is null ? Visibility.Collapsed : Visibility.Visible;
        foreach (var spec in prompt.Params) AddField(spec, prompt.Values.GetValueOrDefault(spec.Name));
        Validate();
        Loaded += (_, _) => { Activate(); CancelButton.Focus(); };
    }

    private void AddField(ParamSpec spec, string? value)
    {
        var problem = new TextBlock { Style = (Style)FindResource("Problem") };
        Control input;
        Func<string?> read;
        if (spec.Type == ParamType.Enum)
        {
            var box = new ComboBox { ItemsSource = spec.Options, SelectedItem = value };
            box.SelectionChanged += (_, _) => OnEdited(spec);
            (input, read) = (box, () => box.SelectedItem as string);
        }
        else
        {
            var box = new TextBox { Text = value ?? "", MaxLength = ValueValidator.MaxLength };
            box.TextChanged += (_, _) => OnEdited(spec);
            (input, read) = (box, () => string.IsNullOrWhiteSpace(box.Text) ? null : box.Text.Trim());
        }
        AutomationProperties.SetName(input, spec.Label);
        var hint = spec.Type == ParamType.Date ? " (YYYY-MM-DD)" : "";
        Fields.Children.Add(new TextBlock { Text = spec.Label + hint + (spec.Required ? "" : " (선택)") });
        Fields.Children.Add(input);
        Fields.Children.Add(problem);
        problem.Margin = new Thickness(0, 0, 0, 8);
        _fields.Add(new Field(spec, read, problem, spec.Required || !_serverProblems.ContainsKey(spec.Name) ? null : AddLeaveEmpty(spec)));
    }

    /// <summary>서버가 비운 선택 입력값은 직원이 비워 두겠다고 표시해야 실행할 수 있다.</summary>
    private CheckBox AddLeaveEmpty(ParamSpec spec)
    {
        var box = new CheckBox { Content = "비워 두고 실행", Margin = new Thickness(0, 0, 0, 8) };
        AutomationProperties.SetName(box, $"{spec.Label} 비워 두고 실행");
        box.Checked += (_, _) => Validate();
        box.Unchecked += (_, _) => Validate();
        Fields.Children.Add(box);
        return box;
    }

    private void OnEdited(ParamSpec spec)
    {
        _serverProblems.Remove(spec.Name);
        Validate();
    }

    private void Validate()
    {
        var valid = true;
        foreach (var f in _fields)
        {
            var value = f.Read();
            var problem = ValueValidator.Check(f.Spec, value);
            if (value is null && f.LeaveEmpty is { IsChecked: not true }) problem ??= ValueValidator.Missing;
            valid &= problem is null;
            f.Problem.Text = problem is null ? "" : Texts.Problem(_serverProblems.GetValueOrDefault(f.Spec.Name, problem));
        }
        RunButton.IsEnabled = valid;
    }

    private void OnRun(object sender, RoutedEventArgs e)
    {
        Confirmed = _fields.ToDictionary(f => f.Spec.Name, f => f.Read());
        Close();
    }

    private void OnCancel(object sender, RoutedEventArgs e) => Close();
}
