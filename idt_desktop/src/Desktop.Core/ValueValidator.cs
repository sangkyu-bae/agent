using System.Globalization;
using System.Text.RegularExpressions;

namespace IdtDesktop.Core;

// Design Ref: windows-desktop-agent §3.1, §3.2 — 백엔드 value_policy 와 같은 결과를 내야 한다(values.json).
public static class ValueValidator
{
    public const string Missing = "missing";
    public const string InvalidFormat = "invalid_format";
    public const int MaxLength = 500;

    /// <returns>문제가 없으면 null.</returns>
    public static string? Check(ParamSpec spec, string? value)
    {
        if (string.IsNullOrWhiteSpace(value)) return spec.Required ? Missing : null;
        if (value.Length > MaxLength || value.Any(char.IsControl)) return InvalidFormat;
        if (!MatchesType(spec, value) || !MatchesPattern(spec.Pattern, value)) return InvalidFormat;
        return null;
    }

    private static bool MatchesType(ParamSpec spec, string value) => spec.Type switch
    {
        ParamType.Date => DateOnly.TryParseExact(value, "yyyy-MM-dd", CultureInfo.InvariantCulture, DateTimeStyles.None, out _),
        ParamType.Enum => spec.Options?.Contains(value) == true,
        _ => true,
    };

    private static bool MatchesPattern(string? pattern, string value)
    {
        if (pattern is null) return true;
        try
        {
            return Regex.IsMatch(value, $@"^(?:{pattern})\z", RegexOptions.CultureInvariant, TimeSpan.FromMilliseconds(100));
        }
        catch (RegexMatchTimeoutException)
        {
            return false;
        }
    }
}
