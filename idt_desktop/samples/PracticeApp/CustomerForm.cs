using System.Windows.Forms;

namespace PracticeApp;

/// <summary>고객 조회와 연락처 수정.</summary>
internal sealed class CustomerForm : PracticeForm
{
    private readonly PracticeOptions _options;
    private readonly PracticeStore _store;
    private readonly TextBox _customerNo;
    private readonly Label _foundNo, _name, _status;
    private readonly TextBox _phone;

    public CustomerForm(PracticeOptions options) : base(options, "고객 관리")
    {
        _options = options;
        _store = new PracticeStore(options.DataFolder);
        _customerNo = AddRow("고객번호", new TextBox { Name = "txtCustomerNo" });
        AddRow("", new Button { Name = "btnSearch", Text = "조회" }).Click += (_, _) => Search();
        _foundNo = AddRow("조회된 번호", new Label { Name = "lblCustomerNo" });
        _name = AddRow("이름", new Label { Name = "lblName" });
        _phone = AddRow("연락처", new TextBox { Name = "txtPhone" });
        AddRow("", new Button { Name = "btnSave", Text = "저장" }).Click += (_, _) => Save();
        if (options.Fault == Fault.DuplicateButton) AddRow("", new Button { Name = "btnSave", Text = "저장" });
        _status = AddRow("상태", new Label { Name = "lblStatus" });
        AddRow("", new Button { Name = "btnOpenReceipt", Text = "접수 입력" }).Click += async (_, _) => await OpenReceiptAsync();
        _phone.TextChanged += (_, _) => _status.Text = "";
    }

    private void Search()
    {
        var found = _store.Find(_customerNo.Text);
        (_foundNo.Text, _name.Text, _phone.Text) = (found?.No ?? "", found?.Name ?? "", found?.Phone ?? "");
        _status.Text = found is null ? "고객이 없습니다" : "";
    }

    private void Save()
    {
        if (_options.Fault == Fault.ErrorPopup)
        {
            MessageBox.Show(this, "저장 중 오류가 발생했습니다", "오류");
            return;
        }
        if (_options.Fault == Fault.SaveFails || _foundNo.Text.Length == 0)
        {
            _status.Text = "저장하지 못했습니다";
            return;
        }
        _store.UpdatePhone(_foundNo.Text, _phone.Text);
        _status.Text = "저장되었습니다";
    }

    private async Task OpenReceiptAsync()
    {
        if (_options.Fault == Fault.SlowWindow) await Task.Delay(_options.DelayMs);
        // 업무 프로그램에서 흔한 모달 창으로 연다. 누른 쪽의 UIA 호출이 반환되는지도 함께 시험한다.
        using var form = new ReceiptForm(_options, _store);
        form.ShowDialog(this);
    }
}
