using System.Collections;
using System.Reflection;
using TekstilCAD.Core;
using TekstilCAD.Core.Commands;
using TekstilCAD.Core.Guide;
using TekstilCAD.FileFormats;
using TekstilCAD.Patterns;

namespace TekstilCAD.Tests.Guide;

// Plan item 3.9 of docs/BITIRME_PLANI.md ("Açılıp denenebilecek 2–3 örnek kalıp"), written test-first by a different session than
// the one that implements it. Never weaken an assertion to make it pass; the desktop half is SimpleViewVerification.Samples.cs.
//
// ASSUMED API (does not exist yet; the implementer matches it):
//
//     namespace TekstilCAD.Core.Guide;
//     public sealed record SamplePattern(string Id, string Title, string Label, string Description)
//     {
//         public ProjectDocument Build();          // a NEW document on every call: Name = Title, the sample's pieces
//     }
//     public static class SamplePatterns
//     {
//         public const string AutomationPrefix = "Hazır örnek: ";   // the window names each choice AutomationPrefix + Label
//         public static IReadOnlyList<SamplePattern> All { get; }   // in the order the start card offers them
//     }
//
// Id is a stable identifier ([a-z0-9-]), Title the project name shown after opening, Label the short text of the choice button,
// Description its second line / help text. The window's built-in Sample() (MainWindow.cs) is replaced by All[0].Build().
// The API is reached through reflection (Api below) only so that this test project keeps compiling before it exists: until then
// these tests fail at run time with "TekstilCAD.Core.Guide.SamplePatterns is missing". Once it exists the reflection may be
// replaced with direct calls; the assertions must not be weakened.
//
// Chosen samples (millimetres, y grows downwards like the canvas):
// 1. "İlk kalıp çalışması" — the existing body sample, byte for byte the same points and names as MainWindow.Sample() today.
// 2. "Düz etek" — straight skirt, front and back panels side by side (70 mm apart), each 25 cm wide at the hip line 20 cm below
//    the waist and 58 cm long: front waist 19 cm (centre front 1 cm lower than the side), back waist 18 cm (centre back 1.5 cm
//    lower), straight hip-to-hem side seam, the hip curve approximated by one extra point. Both convex.
// 3. "Kol" — one straight-edge sleeve: bicep 34 cm, cap height 14 cm (cap approximated by 5 points), length 60 cm, wrist 24 cm,
//    symmetric. Convex.
public sealed class SamplePatternTests
{
    private const string Prefix = "Hazır örnek: ";

    private sealed record Sample(string Id, string Title, string Label, string Description, Func<ProjectDocument> Build);

    private static class Api
    {
        private static Type ApiType()
        {
            var type = typeof(StartTasks).Assembly.GetType("TekstilCAD.Core.Guide.SamplePatterns");
            Assert.True(type is not null, "TekstilCAD.Core.Guide.SamplePatterns is missing (assumed API of plan item 3.9, see the top of this file).");
            return type!;
        }

        public static string AutomationPrefix()
        {
            var field = ApiType().GetField("AutomationPrefix", BindingFlags.Public | BindingFlags.Static);
            Assert.True(field is not null && field.FieldType == typeof(string), "SamplePatterns.AutomationPrefix (public const string) is missing.");
            return (string)field!.GetValue(null)!;
        }

        public static List<Sample> All()
        {
            var property = ApiType().GetProperty("All", BindingFlags.Public | BindingFlags.Static);
            Assert.True(property is not null, "SamplePatterns.All (public static IReadOnlyList<SamplePattern>) is missing.");
            var list = property!.GetValue(null) as IEnumerable;
            Assert.True(list is not null, "SamplePatterns.All returned null or not a list.");
            var result = new List<Sample>();
            foreach (var item in list!)
            {
                Assert.NotNull(item);
                var type = item.GetType();
                string Text(string name)
                {
                    var p = type.GetProperty(name, BindingFlags.Public | BindingFlags.Instance);
                    Assert.True(p is not null && p.PropertyType == typeof(string), $"SamplePattern.{name} (string) is missing.");
                    return (string)p!.GetValue(item)!;
                }
                var build = type.GetMethod("Build", BindingFlags.Public | BindingFlags.Instance, System.Type.EmptyTypes);
                Assert.True(build is not null && build.ReturnType == typeof(ProjectDocument), "SamplePattern.Build() returning ProjectDocument is missing.");
                result.Add(new Sample(Text("Id"), Text("Title"), Text("Label"), Text("Description"), () => (ProjectDocument)build!.Invoke(item, null)!));
            }
            return result;
        }
    }

    private static readonly Point2[] BodyFront = [new(0, 0), new(65, 18), new(105, 0), new(180, 35), new(210, 140), new(190, 200), new(205, 470), new(0, 470)];
    private static readonly Point2[] BodyBack = [new(270, 10), new(350, 20), new(395, 10), new(455, 45), new(485, 145), new(460, 205), new(475, 470), new(270, 470)];
    private static readonly Point2[] SkirtFront = [new(0, 10), new(190, 0), new(232, 90), new(250, 200), new(250, 580), new(0, 580)];
    private static readonly Point2[] SkirtBack = [new(390, 0), new(570, 15), new(570, 580), new(320, 580), new(320, 200), new(338, 90)];
    private static readonly Point2[] Sleeve = [new(170, 0), new(240, 20), new(300, 70), new(340, 140), new(290, 600), new(50, 600), new(0, 140), new(40, 70), new(100, 20)];

    /// <summary>Per sample: project title, choice label, then (piece name, what a person types to select it, exact points).</summary>
    private static readonly (string Title, string Label, (string Name, string Select, Point2[] Points)[] Pieces)[] Expected =
    [
        ("İlk kalıp çalışması", "Ön ve arka beden", [("Ön beden · örnek", "ön bedeni seç", BodyFront), ("Arka beden · örnek", "arka bedeni seç", BodyBack)]),
        ("Düz etek", "Düz etek", [("Ön etek · örnek", "ön eteği seç", SkirtFront), ("Arka etek · örnek", "arka eteği seç", SkirtBack)]),
        ("Kol", "Kol", [("Kol · örnek", "kolu seç", Sleeve)]),
    ];

    private static readonly string[] Banned =
    [
        "kontur", "nokta", "izgara", "snap", "katman", "offset", "poliline", "serileme", "vertex", "bezier", "parametrik", "model", "dxf",
    ];

    private static IEnumerable<(Sample Sample, ProjectDocument Document, PatternPiece Piece, string Select)> EveryPiece()
    {
        var all = Api.All();
        for (var s = 0; s < all.Count && s < Expected.Length; s++)
        {
            var document = all[s].Build();
            foreach (var piece in document.Pieces)
                yield return (all[s], document, piece, Expected[s].Pieces.FirstOrDefault(p => p.Name == piece.Name).Select ?? "");
        }
    }

    [Fact]
    public void Three_samples_are_offered_in_order_with_short_turkish_labels()
    {
        var all = Api.All();
        Assert.Equal(Prefix, Api.AutomationPrefix());
        Assert.Equal(Expected.Select(e => e.Title).ToArray(), all.Select(s => s.Title).ToArray());
        Assert.Equal(Expected.Select(e => e.Label).ToArray(), all.Select(s => s.Label).ToArray());
        // The window's automation names, which SimpleViewVerification.Samples.cs looks for.
        Assert.Equal(["Hazır örnek: Ön ve arka beden", "Hazır örnek: Düz etek", "Hazır örnek: Kol"], all.Select(s => Prefix + s.Label).ToArray());
        Assert.Equal(all.Count, all.Select(s => s.Id).Distinct(StringComparer.Ordinal).Count());
        foreach (var sample in all)
        {
            Assert.Matches("^[a-z0-9]+(-[a-z0-9]+)*$", sample.Id);
            // Short enough for one line of a side card button at 1024 x 640; no terminal punctuation (StartTask rules).
            Assert.True((Prefix + sample.Label).Length <= 32, $"'{Prefix + sample.Label}' is too long for the start card.");
            foreach (var text in new[] { sample.Label, sample.Description, sample.Title })
            {
                Assert.False(string.IsNullOrWhiteSpace(text));
                Assert.Equal(text.Trim(), text);
                Assert.True(char.IsUpper(text[0]) || char.IsDigit(text[0]), $"'{text}' must start with a capital letter or a digit.");
                Assert.False(text.EndsWith('.') || text.EndsWith('!'), $"'{text}' must not end with punctuation.");
                Assert.DoesNotContain("  ", text);
                foreach (var word in Banned)
                    Assert.False(TurkishText.Fold(text).Contains(TurkishText.Fold(word), StringComparison.Ordinal), $"'{text}' contains banned word '{word}'.");
            }
            Assert.True(sample.Description.Length <= 40, $"Description '{sample.Description}' is longer than 40 characters.");
        }
    }

    [Fact]
    public void Body_sample_is_the_existing_sample_unchanged()
    {
        var body = Api.All()[0].Build();
        Assert.Equal("İlk kalıp çalışması", body.Name);
        Assert.Equal(["Ön beden · örnek", "Arka beden · örnek"], body.Pieces.Select(p => p.Name).ToArray());
        Assert.Equal(BodyFront, body.Pieces[0].Points);
        Assert.Equal(BodyBack, body.Pieces[1].Points);
    }

    [Fact]
    public void Skirt_and_sleeve_have_the_chosen_measurements()
    {
        var all = Api.All();
        for (var s = 0; s < Expected.Length; s++)
        {
            var document = all[s].Build();
            Assert.Equal(Expected[s].Title, document.Name);
            Assert.Equal(Expected[s].Pieces.Select(p => p.Name).ToArray(), document.Pieces.Select(p => p.Name).ToArray());
            for (var i = 0; i < Expected[s].Pieces.Length; i++)
                Assert.Equal(Expected[s].Pieces[i].Points, document.Pieces[i].Points);
        }
        var skirt = all[1].Build();
        foreach (var panel in skirt.Pieces)
        {
            var b = Geometry.Bounds(panel.Points);
            Assert.Equal(250, b.MaxX - b.MinX);   // hip 25 cm
            Assert.Equal(580, b.MaxY - b.MinY);   // length 58 cm
        }
        var front = Geometry.Bounds(skirt.Pieces[0].Points); var back = Geometry.Bounds(skirt.Pieces[1].Points);
        Assert.True(back.MinX - front.MaxX >= 50, "The skirt panels must not touch: a 1 cm seam allowance must fit between them.");
        var sleeve = Geometry.Bounds(all[2].Build().Pieces.Single().Points);
        Assert.Equal(340, sleeve.MaxX - sleeve.MinX);   // bicep 34 cm
        Assert.Equal(600, sleeve.MaxY - sleeve.MinY);   // length 60 cm
    }

    [Fact]
    public void Every_piece_is_a_plain_valid_closed_contour_named_as_a_sample()
    {
        foreach (var sample in Api.All())
        {
            var document = sample.Build();
            ProjectStorage.Validate(document);                 // what MainWindow.LoadDocument runs
            Assert.NotEmpty(document.Pieces);
            Assert.Equal(document.Pieces.Count, document.Pieces.Select(p => p.Id).Distinct().Count());
            Assert.Equal(document.Pieces.Count, document.Pieces.Select(p => p.Name).Distinct(StringComparer.Ordinal).Count());
            Assert.Empty(document.GradingRules);
            Assert.Null(document.NestingSnapshot);
            Assert.Null(document.ImportProvenance);
            foreach (var piece in document.Pieces)
            {
                Assert.EndsWith(" · örnek", piece.Name, StringComparison.Ordinal);
                Assert.True(char.IsUpper(piece.Name[0]), piece.Name);
                Assert.True(piece.Closed, piece.Name);
                Geometry.ValidateContour(piece.Points);
                // Plain straight-edge pieces, so resize and seam allowance apply without "unsupported piece" refusals.
                Assert.Null(piece.Curves);
                Assert.Null(piece.Grainline);
                Assert.Null(piece.Notches);
                Assert.Null(piece.Darts);
                Assert.Null(piece.Metadata);
                Assert.Equal(Guid.Empty, piece.LayerId);
                Assert.NotEqual(piece.Points[0], piece.Points[^1]);
            }
        }
    }

    [Fact]
    public void Build_returns_a_new_document_every_time()
    {
        foreach (var sample in Api.All())
        {
            var first = sample.Build(); var pristine = sample.Build();
            Assert.NotSame(first, pristine);
            first.Name = "Değişti";
            first.Pieces[0].Points[0] = new Point2(-999, -999);
            first.Pieces.RemoveAt(first.Pieces.Count - 1);
            var again = sample.Build();
            Assert.Equal(sample.Title, again.Name);
            Assert.Equal(pristine.Pieces.Count, again.Pieces.Count);
            for (var i = 0; i < pristine.Pieces.Count; i++)
            {
                Assert.Equal(pristine.Pieces[i].Name, again.Pieces[i].Name);
                Assert.Equal(pristine.Pieces[i].Points, again.Pieces[i].Points);
            }
        }
    }

    [Fact]
    public void One_cm_seam_allowance_succeeds_on_every_sample_piece()
    {
        var count = 0;
        foreach (var (sample, _, piece, _) in EveryPiece())
        {
            PatternPiece seam;
            try { seam = PatternTools.Offset(piece.Clone(), 10); }
            catch (Exception ex) when (ex is ArgumentException or InvalidOperationException) { throw new Xunit.Sdk.XunitException($"{sample.Title} / {piece.Name}: PatternTools.Offset(10 mm) refused: {ex.Message}"); }
            Assert.True(seam.Closed);
            Geometry.ValidateContour(seam.Points);
            Assert.True(SeamAllowanceName.IsCreatedByOffset(seam.Name), $"{piece.Name}: seam piece name '{seam.Name}' is not an offset name.");
            var source = Geometry.Bounds(piece.Points); var grown = Geometry.Bounds(seam.Points);
            Assert.True(source.MinX - grown.MinX >= 10 - 1e-6 && grown.MaxX - source.MaxX >= 10 - 1e-6
                && source.MinY - grown.MinY >= 10 - 1e-6 && grown.MaxY - source.MaxY >= 10 - 1e-6,
                $"{piece.Name}: the 10 mm seam outline does not surround the piece ({source} -> {grown}).");
            count++;
        }
        Assert.Equal(5, count);
    }

    // The typed journey of docs/BITIRME_PLANI.md on every sample piece, through the real parser and planner:
    // select by name, "30 x 25 cm yap", "1 cm dikiş payı" (with the window's offset engine), "a4 pdf yap".
    [Fact]
    public void Typed_journey_plans_on_every_sample_piece()
    {
        var count = 0;
        foreach (var (sample, document, piece, select) in EveryPiece())
        {
            var names = document.Pieces.Select(p => p.Name ?? "").ToList();
            var context = new ParserContext(names);
            var view = new DocumentView(document, Guid.NewGuid()) { SeamAllowance = PatternTools.Offset };
            var where = $"{sample.Title} / {piece.Name}";

            Assert.False(string.IsNullOrEmpty(select), $"{where}: no select text in Expected.");
            var selected = CommandPlanner.Plan(CommandParser.Parse(select, context), view, Selection.None);
            Assert.True(selected.IsPlan, $"{where}: '{select}' -> {selected.Refusal?.Code} {selected.Refusal?.Message}");
            Assert.Equal(PlanKind.SelectPiece, selected.Plan!.Kind);
            Assert.Equal(piece.Id, selected.Plan.SelectionAfter);

            var selection = Selection.Of(piece.Id);
            var resize = CommandPlanner.Plan(CommandParser.Parse("30 x 25 cm yap", context), view, selection);
            Assert.True(resize.IsPlan, $"{where}: '30 x 25 cm yap' -> {resize.Refusal?.Code} {resize.Refusal?.Message}");
            Assert.Equal(PlanKind.ResizePiece, resize.Plan!.Kind);
            var resized = resize.Plan.EditedDocument()!.Pieces.Single(p => p.Id == piece.Id);
            var rb = Geometry.Bounds(resized.Points);
            Assert.Equal(300, rb.MaxX - rb.MinX, 6);
            Assert.Equal(250, rb.MaxY - rb.MinY, 6);
            Assert.Equal(piece.Points.Count, resized.Points.Count);
            Geometry.ValidateContour(resized.Points);

            var seam = CommandPlanner.Plan(CommandParser.Parse("1 cm dikiş payı", context), view, selection);
            Assert.True(seam.IsPlan, $"{where}: '1 cm dikiş payı' -> {seam.Refusal?.Code} {seam.Refusal?.Message}");
            Assert.Equal(PlanKind.AddSeamAllowance, seam.Plan!.Kind);
            var withSeam = seam.Plan.EditedDocument()!;
            Assert.Equal(document.Pieces.Count + 1, withSeam.Pieces.Count);
            Assert.Equal(PatternTools.Offset(piece.Clone(), 10).Points, withSeam.Pieces.Single(p => document.Pieces.All(o => o.Id != p.Id)).Points);
            Assert.Equal(piece.Points, withSeam.Pieces.Single(p => p.Id == piece.Id).Points);

            var output = CommandPlanner.Plan(CommandParser.Parse("a4 pdf yap", context), view, selection);
            Assert.True(output.IsPlan, $"{where}: 'a4 pdf yap' -> {output.Refusal?.Code} {output.Refusal?.Message}");
            Assert.True(output.Plan!.Command is HandoffCommand { Target: HandoffTarget.ExportSelectedA4 }, $"{where}: 'a4 pdf yap' planned {output.Plan.Command}.");
            count++;
        }
        Assert.Equal(5, count);
    }
}
