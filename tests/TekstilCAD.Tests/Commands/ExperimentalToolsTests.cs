using System.Reflection;
using TekstilCAD.Core.Commands;

namespace TekstilCAD.Tests;

// Plan item 3.8 (docs/BITIRME_PLANI.md, Aşama 3 madde 8): "Doğrulanmamış araçlara 'Deneysel' etiketi; makine simülatörü ve kalıp
// isteği basit görünümden gizlenir." Acceptance tests written BEFORE the code, by a different session than the one that implements
// it. The window half (the label on the "Tüm araçlar" page, hiding in the simple view, the typed answer, the detailed view) is
// src/TekstilCAD.Desktop/SimpleViewVerification.Experimental.cs. Never weaken a test to make it pass.
//
// Assumed API (read through reflection so this file compiles before the code exists; every test fails until it does):
//   CommandCatalogueEntry.Experimental        bool, get-only. True: the tool's real-world output is not verified; the page shows a
//                                              "Deneysel" label on it. Default false (new optional constructor argument).
//   CommandCatalogueEntry.HiddenInSimpleView  bool, get-only. True: the simple view does not offer the tool (not on the "Tüm araçlar"
//                                              page, typed command answered with a refusal); the detailed view keeps its classic
//                                              button. Default false. Hidden implies Experimental.
//
// Contract: exactly these entries are Experimental, each for a written reason (nothing else, so the label keeps its meaning):
//   start.design-request          plan 3.8 names it ("kalıp isteği"); it writes a request and makes no pattern (its own description).
//   size.machine                  plan 3.8 names it; KNOWN_ISSUES: "Simülatör fiziksel donanıma bağlanmaz".
//   size.seam                     its own preview already says "Dikiş payı deneyseldir"; BITIRME §5: curved real pieces unverified.
//   size.dart                     BITIRME "İlk sürümden sonraya": "Pens, çentik ve eğrisel dikiş payı".
//   size.grade                    KNOWN_ISSUES: serileme "fabrikada doğrulanmadı; oluşturulan beden üretim öncesi incelenmelidir";
//                                 BITIRME after-release row "36–44 serile".
//   size.nest                     KNOWN_ISSUES: "Pastal raf yöntemidir … optimizasyon değildir", "Gerçek kullanıcı ve üretim kabul
//                                 testi yapılmadı"; BITIRME after-release row "Kısıtlı poligon pastal".
//   exchange.export-all           writes HPGL/plotter files: KNOWN_ISSUES "Fiziksel bağlantı ve yön kalibrasyonu henüz doğrulanmadı";
//                                 BITIRME after-release "kesici/plotter çıktısı"; BITIRME §5: whole-project A4 scale still open.
//   piece.grainline               KNOWN_ISSUES: "Deneysel iplik yönü …".
//   exchange.grain-review         same grainline markers ("Deneysel iplik yönü"); its description warns they may be read as cuts.
//   exchange.notch-review         KNOWN_ISSUES: "Deneysel köşe işaretleri …".
//   exchange.selected-notch-review  same corner markers ("Deneysel köşe işaretleri").
// Exactly start.design-request and size.machine are HiddenInSimpleView (the plan's wording).
// The verified journey commands (draw, resize, move, rotate, mirror, rename, undo, save, open, selected-piece A4/DXF) are never
// Experimental. Titles, descriptions, kinds, examples and the 81 entries stay as they are: the label is a flag, not a renamed title.
public sealed class ExperimentalToolsTests
{
    private static readonly string[] ExpectedExperimental =
    [
        "start.design-request", "size.machine",
        "size.seam", "size.dart", "size.grade", "size.nest",
        "exchange.export-all",
        "piece.grainline", "exchange.grain-review", "exchange.notch-review", "exchange.selected-notch-review",
    ];

    private static readonly string[] ExpectedHiddenInSimpleView = ["start.design-request", "size.machine"];

    private static bool Flag(CommandCatalogueEntry entry, string name)
    {
        var property = typeof(CommandCatalogueEntry).GetProperty(name, BindingFlags.Public | BindingFlags.Instance);
        Assert.True(property is not null && property.PropertyType == typeof(bool) && property.CanRead,
            $"CommandCatalogueEntry.{name} (public bool) does not exist yet (plan item 3.8).");
        return (bool)property!.GetValue(entry)!;
    }

    private static string Diff(IEnumerable<string> expected, IEnumerable<string> actual)
    {
        var e = expected.ToHashSet(StringComparer.Ordinal); var a = actual.ToHashSet(StringComparer.Ordinal);
        return $"missing: [{string.Join(", ", e.Except(a).Order(StringComparer.Ordinal))}]; extra: [{string.Join(", ", a.Except(e).Order(StringComparer.Ordinal))}]";
    }

    [Fact]
    public void Experimental_IsExactlyTheJustifiedSet()
    {
        var actual = CommandCatalogue.Entries.Where(e => Flag(e, "Experimental")).Select(e => e.Id).ToList();
        Assert.True(actual.ToHashSet(StringComparer.Ordinal).SetEquals(ExpectedExperimental), Diff(ExpectedExperimental, actual));
    }

    [Fact]
    public void HiddenInSimpleView_IsExactlyTheMachineSimulatorAndTheDesignRequest()
    {
        var actual = CommandCatalogue.Entries.Where(e => Flag(e, "HiddenInSimpleView")).Select(e => e.Id).ToList();
        Assert.True(actual.ToHashSet(StringComparer.Ordinal).SetEquals(ExpectedHiddenInSimpleView), Diff(ExpectedHiddenInSimpleView, actual));
    }

    [Fact]
    public void HiddenEntries_AreExperimental_AndStillOpenTheirDetailedViewButton()
    {
        // Hidden in the simple view, still reachable in the detailed view through the same classic button as today.
        var machine = CommandCatalogue.Find("size.machine")!;
        var request = CommandCatalogue.Find("start.design-request")!;
        foreach (var (entry, label) in new[] { (machine, "Makine simülatörü…"), (request, "Kalıp isteği hazırla…") })
        {
            Assert.True(Flag(entry, "HiddenInSimpleView"), entry.Id + " must be hidden in the simple view");
            Assert.True(Flag(entry, "Experimental"), entry.Id + " is hidden, so it must also be Experimental");
            Assert.Equal(CommandCatalogueKind.Open, entry.Kind);
            Assert.Equal(label, entry.ClassicButtonLabel);
        }
        Assert.All(CommandCatalogue.Entries.Where(e => Flag(e, "HiddenInSimpleView")), e => Assert.True(Flag(e, "Experimental"), e.Id));
    }

    [Theory]
    [InlineData("draw.rectangle")]
    [InlineData("draw.line")]
    [InlineData("draw.trapezoid")]
    [InlineData("draw.tool-select")]
    [InlineData("draw.tool-line")]
    [InlineData("draw.tool-polyline")]
    [InlineData("draw.tool-rect")]
    [InlineData("piece.resize")]
    [InlineData("piece.move")]
    [InlineData("piece.rotate")]
    [InlineData("piece.mirror")]
    [InlineData("piece.rename")]
    [InlineData("piece.select")]
    [InlineData("piece.delete")]
    [InlineData("view.undo")]
    [InlineData("view.redo")]
    [InlineData("start.new")]
    [InlineData("start.open")]
    [InlineData("start.save")]
    [InlineData("start.rename")]
    [InlineData("exchange.a4")]
    [InlineData("exchange.selected-dxf")]
    [InlineData("view.detailed")]
    [InlineData("help.examples")]
    public void VerifiedJourneyCommands_AreNeitherExperimentalNorHidden(string id)
    {
        var entry = CommandCatalogue.Find(id);
        Assert.NotNull(entry);
        Assert.False(Flag(entry!, "Experimental"), id + " is a verified journey command and must not carry the Deneysel label");
        Assert.False(Flag(entry!, "HiddenInSimpleView"), id + " must stay in the simple view");
    }

    // The label is a flag; the visible title, kind and examples stay exactly as they were (the page and the box rely on them).
    [Theory]
    [InlineData("start.design-request", "Elbise isteği yaz…", CommandCatalogueKind.Open, "elbise isteği yaz")]
    [InlineData("size.machine", "Makine dosyası hazırla (deneme)…", CommandCatalogueKind.Open, "makine dosyası hazırla")]
    [InlineData("size.seam", "Dikiş payı ver…", CommandCatalogueKind.Fill, "1 cm dikiş payı")]
    [InlineData("size.dart", "İç pens ekle", CommandCatalogueKind.Fill, "1 kenara 40 mm ağızlı 20 mm derinlikte pens ekle")]
    [InlineData("size.grade", "Beden oluştur…", CommandCatalogueKind.Fill, "bir beden büyüt")]
    [InlineData("size.nest", "Pastal yerleştir…", CommandCatalogueKind.Fill, "pastal yap")]
    [InlineData("exchange.export-all", "Hepsini dışa aktar…", CommandCatalogueKind.Open, "dışa aktar")]
    [InlineData("piece.grainline", "İplik yönünü ayarla…", CommandCatalogueKind.Open, "iplik yönü")]
    [InlineData("exchange.grain-review", "İplik işaretli inceleme DXF…", CommandCatalogueKind.Open, null)]
    [InlineData("exchange.notch-review", "Köşe işaretli inceleme DXF…", CommandCatalogueKind.Open, null)]
    [InlineData("exchange.selected-notch-review", "Seçilenler için işaretli inceleme DXF…", CommandCatalogueKind.Open, null)]
    public void ExperimentalEntries_KeepTheirTitleKindAndFirstExample(string id, string title, CommandCatalogueKind kind, string? firstExample)
    {
        var entry = CommandCatalogue.Find(id);
        Assert.NotNull(entry);
        Assert.Equal(title, entry!.Title);
        Assert.Equal(kind, entry.Kind);
        if (firstExample is null) Assert.Empty(entry.Examples); else Assert.Equal(firstExample, entry.Examples[0]);
        Assert.True(Flag(entry, "Experimental"), id + " must be Experimental");
    }

    [Fact]
    public void NoTitleOrDescription_SpellsTheLabel_AndTheCatalogueKeepsItsEntries()
    {
        // The page draws the label from the flag; writing it into the text would double it and change search and lookups.
        Assert.All(CommandCatalogue.Entries, e =>
        {
            Assert.DoesNotContain("deneysel", e.Title, StringComparison.OrdinalIgnoreCase);
            Assert.DoesNotContain("deneysel", e.Description, StringComparison.OrdinalIgnoreCase);
        });
        Assert.Equal(81, CommandCatalogue.Entries.Length);
        Assert.Equal(CommandCatalogue.Entries.Length, CommandCatalogue.Entries.Select(e => e.Id).Distinct(StringComparer.Ordinal).Count());
    }

    [Fact]
    public void NewEntry_DefaultsToNotExperimentalAndShown()
    {
        // The existing constructor call shape keeps working and means "verified, shown everywhere".
        var group = CommandCatalogue.Groups[0];
        var entry = new CommandCatalogueEntry("test.plain", group, "Deneme girdisi", "Bir şey yapar.", CommandCatalogueKind.Fill, ["kare 100"]);
        Assert.False(Flag(entry, "Experimental"));
        Assert.False(Flag(entry, "HiddenInSimpleView"));
    }
}
