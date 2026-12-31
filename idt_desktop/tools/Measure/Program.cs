using System.Net;
using System.Net.Http;
using System.Security.Cryptography;
using System.Text.Encodings.Web;
using System.Text.Json;
using IdtDesktop.App;
using IdtDesktop.Measure;

// Design Ref: windows-desktop-agent §8.4 — 사용법은 idt_desktop/README.md
const string usage = "Measure interpret|run|faults|limits --device <장치ID> [--backend URL] [--requests 파일] [--out 폴더]  (환경변수 MEASURE_TOKEN 필요)";
Console.OutputEncoding = System.Text.Encoding.UTF8;

string Option(string name, string fallback) => Array.IndexOf(args, name) is >= 0 and var i && i + 1 < args.Length ? args[i + 1] : fallback;
var command = args.FirstOrDefault() ?? "";
var device = Option("--device", "");
if (command is not ("interpret" or "run" or "faults" or "limits") || device == "" || Environment.GetEnvironmentVariable("MEASURE_TOKEN") is not { Length: > 0 } token)
{
    Console.Error.WriteLine(usage);
    return 2;
}

var address = new Uri(Option("--backend", "http://localhost:8031"));
if (!address.IsLoopback) { Console.Error.WriteLine("측정은 로컬 백엔드에서만 한다"); return 2; }
var requests = Option("--requests", Path.Combine(AppContext.BaseDirectory, "requests.json"));
var today = DateOnly.FromDateTime(DateTimeOffset.UtcNow.ToOffset(TimeSpan.FromHours(9)).DateTime);
var work = Directory.CreateTempSubdirectory("measure-work-").FullName;
try
{
    var store = new TokenStore(Path.Combine(work, "token"), address);
    store.Save("issued");
    using var backend = new BackendClient(address, store, new IssuedToken(token));
    var measure = new Measurements(backend, address, device, work);
    var llm = await backend.GetStatusAsync(device, default);
    Console.WriteLine($"{command}: {llm.Boundary} {llm.Model}");

    object rows;
    object summary;
    bool pass;
    if (command is "faults" or "limits")
    {
        var checks = command == "faults" ? await measure.FaultsAsync() : await measure.LimitsAsync();
        foreach (var r in checks) Console.WriteLine($"{(r.Pass ? "통과" : "실패")}  {r.Id}: {r.Detail}");
        (rows, summary, pass) = (checks, new { total = checks.Count, passed = checks.Count(r => r.Pass) }, checks.All(r => r.Pass));
    }
    else
    {
        if (!llm.Allowed) { Console.Error.WriteLine("이 장치는 LLM 을 쓸 수 없다"); return 2; }
        var cases = MeasureCase.Load(requests, today);
        if (command == "interpret")
        {
            var list = new List<InterpretRow>();
            foreach (var c in cases)
            {
                list.Add(await measure.InterpretAsync(c));
                if (!list[^1].Correct) Console.WriteLine($"{c.Id} {list[^1].LlmError}: {string.Join(", ", list[^1].Values.Select(v => $"{v.Key}={v.Value}"))}");
            }
            rows = list;
            summary = new { total = list.Count, correct = list.Count(r => r.Correct), errors = Count(list.Select(r => r.LlmError)), median_ms = Median(list.Select(r => r.Ms)) };
            pass = true;   // 정확도만 잰다. 합격 기준은 run 에만 있다
        }
        else
        {
            var list = new List<RunRow>();
            foreach (var c in cases)
            {
                list.Add(await measure.RunAsync(c));
                var r = list[^1];
                Console.WriteLine($"{(r.Verdict.Correct ? "정확" : "실패")}  {r.Id} {r.Status} {r.Reason} {r.LlmError}");
            }
            rows = list;
            var (wrong, falseDone, correct) = (list.Count(r => r.Verdict.WrongSave || r.Verdict.WrongAction), list.Count(r => r.Verdict.FalseDone), list.Count(r => r.Verdict.Correct));
            summary = new
            {
                total = list.Count, sc1_wrong = wrong, sc2_false_done = falseDone, sc3_correct = correct,
                llm_errors_caught_at_confirm = list.Count(r => r.LlmError is "wrong_value" or "wrong_procedure"),
                llm_errors = Count(list.Select(r => r.LlmError)),
                median_interpret_ms = Median(list.Select(r => r.InterpretMs)), median_run_ms = Median(list.Where(r => r.RunMs > 0).Select(r => r.RunMs)),
            };
            pass = wrong == 0 && falseDone == 0 && correct >= Math.Ceiling(list.Count * 0.95);
        }
    }

    var json = new JsonSerializerOptions { WriteIndented = true, Encoder = JavaScriptEncoder.UnsafeRelaxedJsonEscaping };
    var output = Path.Combine(Option("--out", "."), $"{command}-{DateTime.Now:yyyyMMdd-HHmmss}.json");
    Directory.CreateDirectory(Path.GetDirectoryName(Path.GetFullPath(output))!);
    var usesRequests = command is "interpret" or "run";
    File.WriteAllText(output, JsonSerializer.Serialize(new
    {
        command, llm.Model, llm.Boundary, today, requests_sha256 = usesRequests ? Convert.ToHexStringLower(SHA256.HashData(File.ReadAllBytes(requests))) : null, summary, rows,
    }, json));
    Console.WriteLine(JsonSerializer.Serialize(summary, json));
    Console.WriteLine(output);
    return pass ? 0 : 1;
}
finally
{
    Directory.Delete(work, recursive: true);
}

static Dictionary<string, int> Count(IEnumerable<string?> errors) => errors.OfType<string>().GroupBy(e => e).ToDictionary(g => g.Key, g => g.Count());

static long Median(IEnumerable<long> values) => values.Order().ToArray() is { Length: > 0 } a ? a[a.Length / 2] : 0;

/// <summary>로그인 화면 없이 미리 발급한 토큰을 쓴다.</summary>
internal sealed class IssuedToken(string token) : DelegatingHandler(new HttpClientHandler { AllowAutoRedirect = false, UseCookies = false })
{
    protected override Task<HttpResponseMessage> SendAsync(HttpRequestMessage request, CancellationToken stop) =>
        request.RequestUri!.AbsolutePath.EndsWith("/auth/refresh", StringComparison.Ordinal)
            ? Task.FromResult(new HttpResponseMessage(HttpStatusCode.OK) { Content = new StringContent(JsonSerializer.Serialize(new { access_token = token })) })
            : base.SendAsync(request, stop);
}
