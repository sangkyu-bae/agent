using System.Text.RegularExpressions;
using IdtDesktop.Core;

namespace IdtDesktop.App;

/// <summary>화면에 보이는 문구.</summary>
internal static partial class Texts
{
    [GeneratedRegex(@"\{([^{}]*)\}")]
    private static partial Regex Placeholder();

    public static string Result(RunOutcome outcome)
    {
        var (r, cause) = (outcome.Result, outcome.Cause);
        var text = r.Status switch
        {
            RunStatus.Done => "완료",
            RunStatus.ResultUnknown => "결과 확인 필요: 저장되었는지 대상 프로그램에서 직접 확인하세요",
            RunStatus.StoppedByUser => "중지했습니다",
            RunStatus.DeniedByUser => "취소했습니다",
            RunStatus.BlockedByPolicy => "실행하지 않았습니다: " + Reason(r.Reason),
            RunStatus.TargetNotFound => "대상 화면을 찾지 못해 멈췄습니다: " + Reason(r.Reason),
            RunStatus.VerifyFailed => "화면의 값이 예상과 달라 멈췄습니다: " + Reason(r.Reason),
            _ => "오류로 멈췄습니다: " + Reason(r.Reason),
        };
        if (cause == StopCause.SessionLocked) text += "\n화면이 잠겨 조작을 멈췄습니다. 이어서 실행하지 않습니다.";
        if (r.StoppedStep is { } step) text += $"\n멈춘 단계: {step}";
        if (!r.FinishLogged) text += "\n결과를 서버에 보고하지 못했습니다. 연결되면 다시 보냅니다.";
        return text;
    }

    private static string Reason(string code) => code switch
    {
        StopUnavailableException.Hotkey => "중지 단축키(Ctrl+Shift+F12)를 다른 프로그램이 사용하고 있습니다",
        StopUnavailableException.Locked => "화면이 잠겨 있습니다",
        "process_not_allowed" or "path_not_allowed" => "허용 목록에 없는 프로그램입니다",
        "invalid_value" => "입력값이 형식에 맞지 않습니다",
        "window_not_found" => "창이 없습니다",
        "window_ambiguous" => "같은 창이 2개 이상입니다",
        "element_not_found" => "입력칸이나 버튼이 없습니다",
        "element_ambiguous" => "같은 입력칸이나 버튼이 2개 이상입니다",
        "element_disabled" => "입력칸이나 버튼을 사용할 수 없는 상태입니다",
        "entered_value_changed" => "입력하거나 확인한 값이 바뀌었습니다",
        "button_changed" => "버튼이 바뀌었습니다",
        "completion_already_shown" => "이전 작업의 결과 문구가 남아 있습니다",
        "no_check_before_risky_button" or "no_check_after_risky_button" => "저장 앞뒤에 화면을 확인하는 단계가 없습니다",
        "ui_not_responding" => "대상 프로그램이 응답하지 않습니다",
        nameof(BackendException) => "서버에 실행 시작을 기록하지 못했습니다",
        _ when code.StartsWith("invalid_procedure") => "절차가 규칙에 맞지 않습니다",
        _ => code,
    };

    public static string Step(Procedure procedure, int number)
    {
        if (number < 1 || number > procedure.Steps.Count) return "";
        var s = procedure.Steps[number - 1];
        var target = Label(procedure, s.Value ?? s.Item ?? s.ExpectedText) ?? s.Target?.Name;
        return s.Op switch
        {
            StepOp.Window => $"'{s.Window}' 창 찾기",
            StepOp.SetValue => $"{target ?? "값"} 입력",
            StepOp.Select => $"{target ?? "항목"} 선택",
            StepOp.Invoke => $"{target ?? "버튼"} 누르기",
            StepOp.Read => $"{s.Label} 읽기",
            _ => $"{target ?? "화면"} 확인",
        };
    }

    private static string? Label(Procedure procedure, string? template)
    {
        var names = Placeholder().Matches(template ?? "").Select(m => m.Groups[1].Value).ToHashSet();
        var labels = procedure.Params.Where(p => names.Contains(p.Name)).Select(p => p.Label).ToList();
        return labels.Count > 0 ? string.Join(", ", labels) : null;
    }

    public static string Llm(LlmAvailability llm) => llm switch
    {
        { Boundary: "external", CanSend: true } => $"외부 LLM 테스트 중 · {llm.Model}",
        { Boundary: "internal", CanSend: true } => $"내부 LLM · {llm.Model}",
        { Boundary: "none" } => "LLM 없음 · 직접 선택만 가능",
        { Boundary: "unknown" } => "LLM 상태를 확인하지 못함 · 직접 선택만 가능",
        _ => "이 PC에서는 외부 LLM을 사용할 수 없음 · 직접 선택만 가능",
    };

    public static string Error(Exception e) => e switch
    {
        SessionExpiredException => "로그인이 만료되었습니다. 다시 로그인하세요.",
        BackendException { Code: BackendException.Unreachable } => "백엔드에 연결하지 못했습니다.",
        BackendException { Code: "EXTERNAL_LLM_BLOCKED" } => "이 PC에서는 외부 LLM을 사용할 수 없습니다. 직접 선택을 이용하세요.",
        BackendException { Code: "LLM_FAILED" } => "요청을 해석하지 못했습니다. 다시 보내거나 직접 선택을 이용하세요.",
        BackendException { Code: "LLM_NOT_CONFIGURED" } => "LLM이 설정되지 않았습니다. 직접 선택을 이용하세요.",
        BackendException { Code: "PROCEDURE_NOT_FOUND" } => "절차가 없거나 사용 중지되었습니다. 목록을 다시 여세요.",
        BackendException { Status: 404 } => "백엔드에서 PC 작업 기능이 꺼져 있습니다.",
        BackendException b => $"백엔드 오류: {b.Code}",
        _ => $"오류: {e.GetType().Name}",
    };

    public static string Problem(string code) => code switch
    {
        ValueValidator.Missing => "값을 입력하세요",
        ValueValidator.InvalidFormat => "형식이 맞지 않습니다",
        "not_in_request" => "요청문에서 확인되지 않은 값이라 비웠습니다. 직접 입력하세요",
        _ => code,
    };
}
