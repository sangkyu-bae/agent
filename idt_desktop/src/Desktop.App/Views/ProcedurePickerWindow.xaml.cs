using System.Windows;
using System.Windows.Controls;

namespace IdtDesktop.App.Views;

/// <summary>LLM 없이 절차를 고른다(FR-06).</summary>
public partial class ProcedurePickerWindow : Window
{
    public ProcedureInfo? Selected => Procedures.SelectedItem as ProcedureInfo;

    public ProcedurePickerWindow(IReadOnlyList<ProcedureInfo> procedures)
    {
        InitializeComponent();
        Procedures.ItemsSource = procedures;
    }

    private void OnSelectionChanged(object sender, SelectionChangedEventArgs e) => SelectButton.IsEnabled = Selected is not null;

    private void OnSelect(object sender, RoutedEventArgs e) => DialogResult = true;
}
