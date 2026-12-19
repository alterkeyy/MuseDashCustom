// Scene-independent stand-ins used only by the optional MDP compatibility probe.
using System.IO.Compression;
using System.Text.Json;
namespace CustomAlbums.Data;

internal static class Json
{
    public static T Deserialize<T>(Stream stream)
        => JsonSerializer.Deserialize<T>(stream, new JsonSerializerOptions
            { PropertyNameCaseInsensitive = true });
    public static MemoryStream ToMemoryStream(this Stream input)
    {
        using (input)
        {
            var result = new MemoryStream();
            input.CopyTo(result);
            result.Position = 0;
            return result;
        }
    }
}

public abstract class Album
{
    public string Path { get; set; }
    public bool HasPng { get; set; }
    public int Index { get; set; }
    public AlbumInfo Info { get; set; }
    public abstract string AlbumName { get; }
    public abstract bool HasFile(string name);
    public abstract Stream OpenFileStreamIfPossible(string name);
    public abstract Stream OpenNullableStream(string name);
    public abstract MemoryStream OpenMemoryStream(string name);
    protected void GetSheets()
    {
        foreach (var level in Info.Difficulties.Keys)
            if (!HasFile($"map{level}.bms")) throw new InvalidDataException("Missing map");
    }
}

public static partial class AlbumManager
{
    private static int MaxCount { get; set; }
    private static string CurrentPack { get; set; }
    private static HashSet<string> names = new();
    public static string GetCustomAlbumsTitle() => "Default";
    private static Album RegisterAlbum(Album item)
    {
        if (!names.Add(item.AlbumName)) throw new InvalidDataException("Duplicate album key");
        item.Index = MaxCount++;
        return item;
    }
}
