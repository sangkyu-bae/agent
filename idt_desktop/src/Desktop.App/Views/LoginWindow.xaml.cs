using System.Windows;

namespace IdtDesktop.App.Views;

public partial class LoginWindow : Window
{
    private readonly BackendClient _backend;

    public LoginWindow(BackendClient backend, string message = "")
    {
        InitializeComponent();
        _backend = backend;
        Message.Text = message;
        Loaded += (_, _) => Email.Focus();
    }

    private async void OnLogin(object sender, RoutedEventArgs e)
    {
        LoginButton.IsEnabled = false;
        Message.Text = "";
        try
        {
            await _backend.LoginAsync(Email.Text.Trim(), Password.Password, CancellationToken.None);
            DialogResult = true;
        }
        catch (Exception error)
        {
            Message.Text = error is BackendException { Status: 401 or 422 }
                ? "이메일이나 비밀번호가 맞지 않거나, 아직 승인되지 않은 계정입니다."
                : Texts.Error(error);
        }
        finally
        {
            Password.Clear();
            LoginButton.IsEnabled = true;
        }
    }
}
