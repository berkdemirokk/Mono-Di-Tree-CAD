using System.Text.Json;
using TekstilCAD.FileFormats;

namespace TekstilCAD.Tests;

// Independent numeric fixtures from FreeSewing Albert 4.10.2 (Wouter Van Wageningen).
// Synthetic measurements in mm. Unfolded front, pocket and strap seam outlines,
// no cutting allowance. Cubic segments sampled in 64 steps, rounded to 0.001 mm.
// This checks file interoperability, not the fit or accuracy of a garment.
public sealed class ApronFileRoundtripTests
{
    [Theory]
    [InlineData("A", 648, 900, 210, 60, 750.012)]
    [InlineData("B", 729, 987, 230.625, 64.5, 813.423)]
    [InlineData("C", 873, 1092, 255, 72, 914.213)]
    public void SaveAsRetainsApronContours(string sample, double width, double height,
        double pocket, double strapWidth, double strapHeight)
    {
        var source = Path.Combine(AppContext.BaseDirectory, "Fixtures", $"apron-{sample}.tcad");
        var bytes = File.ReadAllBytes(source);
        using var raw = JsonDocument.Parse(bytes);
        var pieces = raw.RootElement.GetProperty("Pieces");
        var folder = Directory.CreateTempSubdirectory("apron-roundtrip-");
        try
        {
            var copy = Path.Combine(folder.FullName, "copy.tcad");
            ProjectStorage.Save(ProjectStorage.Load(source), copy);
            var reopened = ProjectStorage.Load(copy);
            Assert.Equal(bytes, File.ReadAllBytes(source));
            Assert.Equal(3, reopened.Pieces.Count);
            var sizes = new[] { (width, height), (pocket, pocket), (strapWidth, strapHeight) };
            for (int i = 0; i < sizes.Length; i++)
            {
                var item = reopened.Pieces[i];
                Assert.Equal(pieces[i].GetProperty("Id").GetGuid(), item.Id);
                Assert.Equal(pieces[i].GetProperty("Name").GetString(), item.Name);
                Assert.True(item.Closed);
                var points = pieces[i].GetProperty("Points");
                Assert.Equal(points.GetArrayLength(), item.Points.Count);
                for (int k = 0; k < item.Points.Count; k++)
                {
                    Assert.Equal(points[k].GetProperty("X").GetDouble(), item.Points[k].X);
                    Assert.Equal(points[k].GetProperty("Y").GetDouble(), item.Points[k].Y);
                }
                Assert.Equal(sizes[i].Item1, item.Points.Max(p => p.X) - item.Points.Min(p => p.X), 3);
                Assert.Equal(sizes[i].Item2, item.Points.Max(p => p.Y) - item.Points.Min(p => p.Y), 3);
            }
        }
        finally { folder.Delete(recursive: true); }
    }
}
