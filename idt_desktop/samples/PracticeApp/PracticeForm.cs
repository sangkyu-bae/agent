using System.Drawing;
using System.Windows.Forms;

namespace PracticeApp;

/// <summary>두 화면이 함께 쓰는 배치 코드.</summary>
internal abstract class PracticeForm : Form
{
    private readonly bool _offscreen;
    private int _top = 20;

    protected PracticeForm(PracticeOptions options, string title)
    {
        _offscreen = options.Offscreen;
        Text = title;
        ClientSize = new Size(420, 360);
        StartPosition = _offscreen ? FormStartPosition.Manual : FormStartPosition.CenterScreen;
        if (_offscreen) Location = new Point(-5000, -5000);
    }

    protected override bool ShowWithoutActivation => _offscreen;

    protected T AddRow<T>(string caption, T control) where T : Control
    {
        if (caption.Length > 0)
            Controls.Add(new Label { Text = caption, Location = new Point(20, _top + 4), Width = 90 });
        control.Location = new Point(120, _top);
        control.Width = 200;
        Controls.Add(control);
        _top += 40;
        return control;
    }
}
