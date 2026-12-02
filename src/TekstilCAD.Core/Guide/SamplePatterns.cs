namespace TekstilCAD.Core.Guide;

/// <summary>One ready-made sample a person can open from the start card ("Hazır örneği aç").</summary>
/// <param name="Id">Stable identifier, lower-case ASCII words joined by hyphens.</param>
/// <param name="Title">Project name shown after the sample is opened.</param>
/// <param name="Label">Short text of the choice button, no terminal punctuation.</param>
/// <param name="Description">Second line and help text of the choice button, no terminal punctuation.</param>
public sealed record SamplePattern(string Id, string Title, string Label, string Description)
{
    // Millimetres, y grows downwards like the canvas. Kept private and copied on every Build, so no caller can change a sample.
    private (string Name, Point2[] Points)[] Pieces { get; init; } = [];

    /// <summary>A new, independent document every call: named <see cref="Title"/>, with the sample's plain closed pieces.</summary>
    public ProjectDocument Build() => new()
    {
        Name = Title,
        Pieces = [.. Pieces.Select(piece => new PatternPiece { Name = piece.Name, Points = [.. piece.Points] })],
    };

    internal static SamplePattern Create(string id, string title, string label, string description, params (string Name, Point2[] Points)[] pieces)
        => new(id, title, label, description) { Pieces = pieces };
}

/// <summary>
/// The samples offered by "Hazır örneği aç", in the order the start card shows them. Pure data: the window decides when a
/// sample may be opened (only into a clean, empty project) and opens it as a new, unsaved project.
/// </summary>
public static class SamplePatterns
{
    /// <summary>The window names each choice button <c>AutomationPrefix + Label</c>.</summary>
    public const string AutomationPrefix = "Hazır örnek: ";

    /// <summary>Front and back bodice: the sample the window has always opened, unchanged.</summary>
    private static readonly SamplePattern Body = SamplePattern.Create("on-arka-beden", "İlk kalıp çalışması", "Ön ve arka beden", "Bluz bedeni, iki parça",
        ("Ön beden · örnek", [new(0, 0), new(65, 18), new(105, 0), new(180, 35), new(210, 140), new(190, 200), new(205, 470), new(0, 470)]),
        ("Arka beden · örnek", [new(270, 10), new(350, 20), new(395, 10), new(455, 45), new(485, 145), new(460, 205), new(475, 470), new(270, 470)]));

    /// <summary>
    /// Straight skirt, front and back panels 70 mm apart: hip 25 cm, 20 cm below the waist, length 58 cm; front waist 19 cm with
    /// the centre front 1 cm lower than the side, back waist 18 cm with the centre back 1.5 cm lower; one point on each hip curve.
    /// </summary>
    private static readonly SamplePattern Skirt = SamplePattern.Create("duz-etek", "Düz etek", "Düz etek", "Ön ve arka etek, iki parça",
        ("Ön etek · örnek", [new(0, 10), new(190, 0), new(232, 90), new(250, 200), new(250, 580), new(0, 580)]),
        ("Arka etek · örnek", [new(390, 0), new(570, 15), new(570, 580), new(320, 580), new(320, 200), new(338, 90)]));

    /// <summary>Symmetric straight sleeve: bicep 34 cm, cap height 14 cm (five cap points), length 60 cm, wrist 24 cm.</summary>
    private static readonly SamplePattern Sleeve = SamplePattern.Create("kol", "Kol", "Kol", "Düz kol, tek parça",
        ("Kol · örnek", [new(170, 0), new(240, 20), new(300, 70), new(340, 140), new(290, 600), new(50, 600), new(0, 140), new(40, 70), new(100, 20)]));

    /// <summary>Every sample, in the order the start card offers them; the first is the body sample.</summary>
    public static IReadOnlyList<SamplePattern> All { get; } = [Body, Skirt, Sleeve];
}
