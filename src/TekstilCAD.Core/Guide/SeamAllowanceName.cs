using System.Text.RegularExpressions;

namespace TekstilCAD.Core.Guide;

/// <summary>
/// Recognises the name the seam allowance tool (PatternTools.Offset) gives the piece it creates: the source name followed by
/// exactly one of its suffixes, at the very end of the name:
/// <code>
/// "&lt;source&gt; · dikiş payı &lt;n&gt; mm"
/// "&lt;source&gt; · dikiş payı istenen &lt;n&gt; mm, hesaplanan &lt;n&gt; mm"
/// </code>
/// (the zero-allowance form "· dikiş payı 0 mm" is the first one). The numbers are written with the current culture's general
/// format, so a comma or dot decimal separator and an exponent ("1E-06") are accepted. Anything after the suffix (for example the
/// " kopya" a copy appends, or " · M" a graded size appends) means the piece is not a freshly created seam allowance.
/// Used by the "İlk adımlar" checklist; no clock, no I/O.
/// </summary>
public static class SeamAllowanceName
{
    // ASCII digits only: .NET never formats a double with native digits. One non-digit, non-space decimal separator at most.
    private const string Number = @"[0-9]+(?:[^0-9\s][0-9]+)?(?:[Ee][+-]?[0-9]+)?";

    private static readonly Regex Suffix = new(
        $@" · dikiş payı (?:{Number} mm|istenen {Number} mm, hesaplanan {Number} mm)\z",
        RegexOptions.CultureInvariant | RegexOptions.ExplicitCapture, TimeSpan.FromMilliseconds(100));

    /// <summary>True when <paramref name="name"/> ends with one of the seam allowance tool's suffixes. Never throws.</summary>
    public static bool IsCreatedByOffset(string? name)
    {
        if (string.IsNullOrEmpty(name) || name.Length > 4096) return false;
        try { return Suffix.IsMatch(name); }
        catch (RegexMatchTimeoutException) { return false; }
    }
}
