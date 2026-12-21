using System.Text.Json;
using TekstilCAD.FileFormats;

namespace TekstilCAD.Tests;

public sealed class RegisteredPhotoRequestTests
{
    private const string Suit = "fc6104ebd27192993804a580e9b1fd1fb5b988bcbfa49d00fb169d4eb381880a";
    private const string Dress = "08b9af54d835f332fbafd1232eb1edb8d2f5259bb901b67b1519f3869ba6b1a5";
    private const string Blouse = "c630c1f0ab699eea714ba52fd9f61be4b22865e6f3c4800a960d63042e45877a";

    // Wire format from the phone. No production serializer or Windows paths in this fixture.
    private const string Jacket = """
        {"schema":1,"kind":"registered_photo_request","sizes":[36],"lengthMm":620,"widthMm":1500,"sets":1,"sourceSha256":"fc6104ebd27192993804a580e9b1fd1fb5b988bcbfa49d00fb169d4eb381880a","component":"ceket"}
        """;

    private static RegisteredPhotoRequest Read(string json)
    {
        using var file = JsonDocument.Parse(json);
        return RegisteredPhotoRequest.Parse(file.RootElement);
    }

    [Theory]
    [InlineData(Suit, "ceket", 620)]
    [InlineData(Suit, "pantolon", 1120)]
    [InlineData(Dress, null, 1100)]
    [InlineData(Blouse, null, 700)]
    public void OneRegisteredDesignAndOneSizeSurviveTheWireFormat(string hash, string? component, int mm)
    {
        var data = Jacket.Replace(Suit, hash).Replace(":620,", $":{mm},");
        data = component == null ? data.Replace(",\"component\":\"ceket\"", "") : data.Replace("ceket", component);
        var request = Read(data);
        Assert.Equal(hash, request.SourceSha256);
        Assert.Equal(component, request.Component);
        Assert.Equal(36, request.Size);
        Assert.Equal(mm, request.LengthMm);
        Assert.Equal(1500, request.WidthMm);
        Assert.Equal(1, request.Sets);
    }

    [Fact]
    public void IndependentWidthAndSetCountAreNotReplacedWithDefaults()
    {
        var request = Read(Jacket.Replace("1500", "1460").Replace("\"sets\":1", "\"sets\":2"));
        Assert.Equal(1460, request.WidthMm);
        Assert.Equal(2, request.Sets);
    }

    [Theory]
    [InlineData("registered_photo_request", "photo_request")]
    [InlineData("registered_photo_request", "paper_review")]
    [InlineData("\"schema\":1", "\"schema\":2")]
    [InlineData("\"schema\":1", "\"schema\":true")]
    [InlineData("[36]", "[36,38]")]
    [InlineData("[36]", "[36,36]")]
    [InlineData("[36]", "[38]")]
    [InlineData("[36]", "[]")]
    [InlineData("[36]", "[\"36\"]")]
    [InlineData("[36]", "36")]
    [InlineData(":620,", ":1120,")]
    [InlineData(":620,", ":\"620\",")]
    [InlineData(":620,", ":620.9,")]
    [InlineData(":1500,", ":299,")]
    [InlineData(":1500,", ":3201,")]
    [InlineData("\"sets\":1", "\"sets\":0")]
    [InlineData("\"sets\":1", "\"sets\":11")]
    [InlineData("\"sets\":1", "\"sets\":\"1\"")]
    [InlineData(",\"component\":\"ceket\"", "")]
    [InlineData("\"ceket\"", "null")]
    [InlineData("\"ceket\"", "\"pantolon\"")]
    [InlineData("\"ceket\"", "\"bluz\"")]
    [InlineData("sourceSha256", "SourceSha256")]
    [InlineData(Suit, "deadbeef")]
    [InlineData(Suit, "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa")]
    [InlineData("}", ",\"path\":\"private.png\"}")]
    [InlineData("}", ",\"command\":\"export\"}")]
    [InlineData("}", ",\"photo\":{\"base64\":\"AAAA\"}}")]
    [InlineData("}", ",\"base64\":\"AAAA\"}")]
    [InlineData("}", ",\"productionApproved\":true}")]
    [InlineData("}", ",\"component\":\"ceket\"}")]
    [InlineData("}", ",\"sizes\":[36]}")]
    public void InvalidOrAmbiguousRequestsFailClosed(string from, string to)
    {
        string altered = Jacket.Replace(from, to);
        Assert.NotEqual(Jacket, altered);
        Assert.Throws<InvalidDataException>(() => Read(altered));
    }

    [Fact]
    public void SourceIdentityMustBeCanonicalAndCannotRetargetStandaloneModels()
    {
        Assert.Throws<InvalidDataException>(() => Read(Jacket.Replace(Suit, Suit.ToUpperInvariant())));
        string dress = Jacket.Replace(Suit, Dress).Replace(":620,", ":1100,");
        Assert.Throws<InvalidDataException>(() => Read(dress));
        Assert.Throws<InvalidDataException>(() => Read(dress.Replace("ceket", "elbise")));
        Assert.Throws<InvalidDataException>(() => Read(dress.Replace(",\"component\":\"ceket\"", "").Replace(Dress, Blouse)));
    }

    [Fact]
    public void EvenAPlausibleReplacementCatalogueCannotRedirectThePhoto()
    {
        var workspace = Directory.CreateDirectory(Path.Combine(AppContext.BaseDirectory, "catalog-" + Guid.NewGuid().ToString("N")));
        try
        {
            var dir = Directory.CreateDirectory(Path.Combine(workspace.FullName, "work", "kalip-ustalik", "foto-kaynak"));
            var source = Path.Combine(dir.FullName, "other.png");
            File.WriteAllText(source, "different bytes");
            var catalog = Path.Combine(dir.FullName, "baglar.json");
            var item = new { sha256 = Suit, kinds = new[] { "ceket", "pantolon" }, path = source };
            File.WriteAllText(catalog, JsonSerializer.Serialize(new { version = 1, items = new[] { item } }));
            var before = File.ReadAllBytes(catalog);
            Assert.Throws<InvalidDataException>(() => Read(Jacket).ResolvePhoto(workspace.FullName));
            Assert.Equal(before, File.ReadAllBytes(catalog));
            Assert.Equal("different bytes", File.ReadAllText(source));
        }
        finally
        {
            workspace.Delete(recursive: true);
        }
    }
}
