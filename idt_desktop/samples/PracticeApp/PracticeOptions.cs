namespace PracticeApp;

// Design Ref: windows-desktop-agent §8.4 — 오류 상황 4종
internal enum Fault { None, SlowWindow, ErrorPopup, DuplicateButton, SaveFails }

/// <summary>
/// --data 폴더      저장 파일을 둘 폴더
/// --fault 이름     SlowWindow | ErrorPopup | DuplicateButton | SaveFails
/// --delay 밀리초   SlowWindow 일 때 접수 화면이 뜨기까지의 시간
/// --offscreen      화면 밖에 띄우고 포커스를 가져가지 않는다 (자동 시험용)
/// </summary>
internal sealed record PracticeOptions(string DataFolder, Fault Fault, int DelayMs, bool Offscreen)
{
    public static PracticeOptions Parse(string[] args)
    {
        string? After(string key) => Array.IndexOf(args, key) is >= 0 and var i && i + 1 < args.Length ? args[i + 1] : null;
        return new PracticeOptions(
            After("--data") ?? Path.Combine(AppContext.BaseDirectory, "practice-data"),
            Enum.Parse<Fault>(After("--fault") ?? nameof(Fault.None), ignoreCase: true),
            int.Parse(After("--delay") ?? "15000"),
            args.Contains("--offscreen"));
    }
}
