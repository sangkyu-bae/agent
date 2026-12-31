using System.Windows.Forms;

namespace PracticeApp;

internal static class Program
{
    [STAThread]
    private static void Main(string[] args)
    {
        ApplicationConfiguration.Initialize();
        Application.Run(new CustomerForm(PracticeOptions.Parse(args)));
    }
}
