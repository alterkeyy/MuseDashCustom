using System.IO.Compression;
using System.Text.Json;
using CustomAlbums.Data;

using var archive = ZipFile.OpenRead(args.Single());
using var meta = archive.GetEntry("info.json").Open();
var options = new JsonSerializerOptions { PropertyNameCaseInsensitive = true };
var album = JsonSerializer.Deserialize<AlbumInfo>(meta, options);
var charts = new Dictionary<int,object>();
foreach (var (level, rating) in album.Difficulties)
{
    var name = $"map{level}.bms";
    using var stream = archive.GetEntry(name).Open();
    var chart = BmsLoader.Load(stream, name);
    if (chart.Info.Genre != album.Scene || chart.Info.PlayLevel != rating ||
        chart.Info.Title != album.Name || chart.Info.Artist != album.Author ||
        chart.Info.LevelDesign != album.LevelDesigner)
        throw new InvalidDataException($"Header mismatch in {name}");
    // Only keys declared by upstream can resolve. This does not prove that the
    // actual scene has a corresponding enemy or that it can be hit.
    chart.NoteData = new();
    foreach (var key in Bms.BmsIds.Keys)
        foreach (int lane in new[] { 0, 1 })
            chart.NoteData[Bms.GetNoteDataKey(key, lane, 1, album.Scene)] = new NoteConfigData(key);
    var data = chart.GetNoteData();
    charts[level] = new { raw = chart.Notes, notes = data };
}
Console.WriteLine(JsonSerializer.Serialize(charts));
