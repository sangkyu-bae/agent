using System.IO;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using System.Text.RegularExpressions;

namespace IdtDesktop.App;

/// <summary>현재 Windows 사용자만 풀 수 있게 암호화한 파일.</summary>
// Design Ref: windows-desktop-agent §7.4
internal static class ProtectedFile
{
    public static void Write<T>(string path, T value)
    {
        Directory.CreateDirectory(Path.GetDirectoryName(path)!);
        var bytes = ProtectedData.Protect(JsonSerializer.SerializeToUtf8Bytes(value), null, DataProtectionScope.CurrentUser);
        var temporary = path + ".tmp";
        using (var file = new FileStream(temporary, FileMode.Create, FileAccess.Write))
        {
            file.Write(bytes);
            file.Flush(flushToDisk: true);
        }
        File.Move(temporary, path, overwrite: true);
    }

    /// <returns>없거나 읽을 수 없으면 null.</returns>
    public static T? Read<T>(string path) where T : class
    {
        try
        {
            return JsonSerializer.Deserialize<T>(ProtectedData.Unprotect(File.ReadAllBytes(path), null, DataProtectionScope.CurrentUser));
        }
        catch (Exception e) when (e is IOException or UnauthorizedAccessException or CryptographicException or JsonException)
        {
            return null;
        }
    }
}

/// <summary>갱신 토큰만 저장한다. 액세스 토큰은 메모리에만 둔다. 발급한 서버가 아닌 곳에는 보내지 않는다.</summary>
public sealed class TokenStore(string path, Uri backend)
{
    private sealed record Saved(string Backend, string Token);

    public void Save(string token) => ProtectedFile.Write(path, new Saved(backend.AbsoluteUri, token));

    public string? Load() => ProtectedFile.Read<Saved>(path) is { } s && s.Backend == backend.AbsoluteUri ? s.Token : null;

    public void Delete() => File.Delete(path);
}

public static partial class DeviceId
{
    [GeneratedRegex(@"^[A-Za-z0-9-]{1,36}\z")]
    private static partial Regex Format();

    public static string LoadOrCreate(string path)
    {
        if (File.Exists(path) && File.ReadAllText(path).Trim() is var saved && Format().IsMatch(saved)) return saved;
        var id = Guid.NewGuid().ToString();
        Directory.CreateDirectory(Path.GetDirectoryName(path)!);
        File.WriteAllText(path, id, Encoding.ASCII);
        return id;
    }
}
