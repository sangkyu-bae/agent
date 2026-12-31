using System.Text.RegularExpressions;

namespace IdtDesktop.Core;

/// <summary>`{이름}` 을 값으로 바꾼다. 한 번만 바꾸므로 값에 들어 있는 `{…}` 는 글자 그대로 남는다.</summary>
internal static partial class Template
{
    [GeneratedRegex(@"\{([^{}]*)\}")]
    private static partial Regex Placeholder();

    public static IEnumerable<string> Names(string text) =>
        Placeholder().Matches(text).Select(m => m.Groups[1].Value);

    public static bool HasStrayBrace(string text) => Placeholder().Replace(text, "").AsSpan().ContainsAny('{', '}');

    public static string Fill(string text, IReadOnlyDictionary<string, string?> values) =>
        Placeholder().Replace(text, m => values[m.Groups[1].Value] ?? "");
}
