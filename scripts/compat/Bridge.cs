// Stand-ins for Unity types used by the upstream parser only. No game databases.
namespace CustomAlbums.Data;
using System.Globalization;

public record RawNote(float Time, string Value, string Tone);
public record TimeSigEntry(int Measure, float Percent);
public record BpmEntry(float Tick, float Freq) : IComparable<BpmEntry>
{
    public int CompareTo(BpmEntry other) => Tick.CompareTo(other.Tick);
}
public record ProcessedNote(int Id, decimal Time, string Code, decimal Hold, int Lane, bool Blood);
public enum SceneEggs { None }
public enum NoteType { Tap, Press, Mul }
public record NoteConfigData(string uid)
{
    public NoteType GetNoteType() => uid switch {
        "0F" => NoteType.Press, "0G" => NoteType.Mul, _ => NoteType.Tap
    };
}
public static class Mathf
{
    public static int FloorToInt(float f) => (int)MathF.Floor(f);
    public static int CeilToInt(float f) => (int)MathF.Ceiling(f);
    public static int RoundToInt(float f) => (int)MathF.Round(f);
}
public static class Logger
{
    public static void Msg(string _) {}
    public static void Error(string message) => throw new InvalidDataException(message);
    public static void Warning(string message) => throw new InvalidDataException(message);
}
public static class Conversions
{
    public static string GetHash(this Stream _) => "";
    public static bool TryParseAsInt(this string s, out int n) =>
        int.TryParse(s, NumberStyles.Integer, CultureInfo.InvariantCulture, out n);
    public static bool TryParseAsFloat(this string s, out float n) =>
        float.TryParse(s, NumberStyles.Float, CultureInfo.InvariantCulture, out n);
}
