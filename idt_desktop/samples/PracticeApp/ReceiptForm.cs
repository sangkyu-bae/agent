using System.Windows.Forms;

namespace PracticeApp;

/// <summary>접수 등록.</summary>
internal sealed class ReceiptForm : PracticeForm
{
    public ReceiptForm(PracticeOptions options, PracticeStore store) : base(options, "접수 입력")
    {
        var no = AddRow("고객번호", new TextBox { Name = "txtReceiptCustomerNo" });
        var category = AddRow("종류", new ComboBox { Name = "cboCategory", DropDownStyle = ComboBoxStyle.DropDownList });
        category.Items.AddRange(["문의", "민원", "서류"]);
        var date = AddRow("접수일", new TextBox { Name = "txtReceiptDate" });
        var register = AddRow("", new Button { Name = "btnRegister", Text = "등록" });
        var status = AddRow("상태", new Label { Name = "lblReceiptStatus" });
        register.Click += (_, _) =>
        {
            if (store.Find(no.Text) is null || category.Text.Length == 0 || date.Text.Length == 0)
            {
                status.Text = "입력값을 확인하세요";
                return;
            }
            store.Add(new Receipt(no.Text, category.Text, date.Text));
            status.Text = "등록되었습니다";
        };
    }
}
