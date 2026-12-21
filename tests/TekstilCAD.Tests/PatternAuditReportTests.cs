using System.Text.Json.Nodes;
using TekstilCAD.FileFormats;

namespace TekstilCAD.Tests;

public sealed class PatternAuditReportTests
{
    private static readonly string Hash = new('a', 64);
    private static readonly string Signature = new('b', 64);
    private const string Dxf = "archive/piece.dxf";
    private const string Contract = "archive/contract.json";

    private static JsonObject Check(string id, string size, bool physical, string dependency) => new()
    {
        ["model"] = "Ornek", ["revision"] = "r01", ["size"] = size, ["check"] = id,
        ["assessment"] = physical ? "physical" : "digital", ["status"] = physical ? "blocked" : "pass",
        ["inputSignature"] = Signature, ["dependencies"] = new JsonArray(dependency),
        ["message"] = "Ölçüm kaydı", ["issues"] = new JsonArray(),
        ["metrics"] = new JsonObject { ["P01"] = new JsonObject { ["closureGapMm"] = 0.15 } }
    };

    private static JsonObject Fixture(string version = "2.3.0-csharp") => new()
    {
        ["schema"] = 1, ["version"] = version, ["language"] = "C#", ["productionApproved"] = false,
        ["model"] = "Ornek", ["revision"] = "r01", ["sizes"] = new JsonArray("36", "38"),
        ["createdAtUtc"] = "2026-12-01T10:45:25.0000000Z", ["sourceRefreshError"] = null,
        ["changedDuringRun"] = new JsonArray(),
        ["fingerprints"] = new JsonObject {
            [Dxf] = new JsonObject { ["sha256"] = Hash, ["bytes"] = 42 },
            [Contract] = new JsonObject { ["sha256"] = Hash, ["bytes"] = 42 }
        },
        ["checks"] = new JsonArray(Check("topology", "36", false, Dxf), Check("physical-fit", "36", true, Contract),
            Check("topology", "38", false, Contract), Check("physical-fit", "38", true, Contract))
    };

    private static PatternAuditReport Load(JsonObject report, string? hash = null, long? bytes = null)
    {
        string path = Path.GetTempFileName();
        try
        {
            File.WriteAllText(path, report.ToJsonString());
            return PatternAuditReport.Load(path, hash, bytes);
        }
        finally { File.Delete(path); }
    }

    [Theory]
    [InlineData("2.2.1-csharp")]
    [InlineData("2.3.0-csharp")]
    [InlineData("2.3.1-csharp")]
    public void MatchesOnlyRecordedDxfInputsForEachCheckAndRequiresLengthAndDigest(string version)
    {
        var json = Fixture(version);
        var report = Load(json, Hash.ToUpperInvariant(), 42);
        Assert.Equal(version, report.EngineVersion);
        Assert.Equal("Ornek", report.Model);
        Assert.Equal("r01", report.Revision);
        Assert.Equal(new[] { "36", "38" }, report.Sizes);
        Assert.Equal(Signature, report.Checks[0].InputSignature);
        Assert.Equal("P01 / Kapanış aralığı (mm) = 0.15", Assert.Single(report.Checks[0].NumericMetrics));
        Assert.True(report.Checks[0].MatchesHistoricalDxf);
        Assert.Equal("pass", report.Checks[0].Status);
        Assert.True(report.Checks[1].IsPhysical);
        Assert.Equal("blocked", report.Checks[1].Status);
        Assert.False(report.Checks[1].MatchesHistoricalDxf);
        Assert.False(report.Checks[2].MatchesHistoricalDxf);
        Assert.False(Load(json, Hash, 41).Checks[0].MatchesHistoricalDxf);
        Assert.False(Load(json, Signature, 42).Checks[0].MatchesHistoricalDxf);
        foreach (var mismatch in new[] { Load(json, Hash, 41), Load(json, Signature, 42), Load(json, Hash, null) })
        {
            Assert.True(mismatch.Checks[0].IsStale);
            Assert.Equal("blocked", mismatch.Checks[0].Status);
            Assert.Equal("pass", mismatch.Checks[0].RecordedStatus);
            Assert.False(mismatch.Checks[2].IsStale);
        }
    }

    [Theory]
    [InlineData(true)]
    [InlineData(false)]
    public void OneMatchingDxfCannotApproveAnAdditionalSource(bool extraFirst)
    {
        var json = Fixture("2.3.1-csharp");
        const string other = "archive/other.DXF";
        json["fingerprints"]![other] = new JsonObject { ["sha256"] = Signature, ["bytes"] = 42 };
        json["checks"]![0]!["dependencies"] = extraFirst ? new JsonArray(other, Dxf) : new JsonArray(Dxf, other);
        var report = Load(json, Hash, 42);
        Assert.False(report.Checks[0].MatchesHistoricalDxf);
        Assert.True(report.Checks[0].DxfContextConflict);
        Assert.True(report.Checks[0].IsStale);
        Assert.Equal("blocked", report.Checks[0].Status);
        Assert.Equal("pass", report.Checks[0].RecordedStatus);
        Assert.False(report.Checks[2].IsStale);
    }

    [Theory]
    [InlineData("2.3.2-csharp")]
    [InlineData("2.3.1")]
    [InlineData("2.3.1-csharp-preview")]
    public void RejectsUnsupportedEngineVersionsEvenWhenAllRowsAreValid(string version)
    {
        Assert.Throws<InvalidDataException>(() => Load(Fixture(version)));
    }

    [Theory]
    [InlineData("2.2.1-csharp")]
    [InlineData("2.3.1-csharp")]
    public void ChangesInvalidateAffectedRowsAndRefreshFailureInvalidatesEveryRow(string version)
    {
        var json = Fixture(version);
        json["changedDuringRun"] = new JsonArray(Dxf);
        var report = Load(json);
        Assert.True(report.ChangedDuringRun);
        Assert.True(report.Checks[0].IsStale);
        Assert.Equal("blocked", report.Checks[0].Status);
        Assert.Equal("pass", report.Checks[0].RecordedStatus);
        Assert.False(report.Checks[2].IsStale);
        Assert.Equal("pass", report.Checks[2].Status);
        json["sourceRefreshError"] = "Kaynak yenilenemedi.";
        Assert.All(Load(json).Checks, check => Assert.True(check.IsStale));
    }

    [Theory]
    [InlineData("model", "Farkli")]
    [InlineData("revision", "r02")]
    [InlineData("size", "40")]
    [InlineData("status", "approved")]
    [InlineData("check", "Physical-fit")]
    [InlineData("assessment", "physical")]
    [InlineData("inputSignature", "invalid")]
    public void RejectsWrongRowScopeOrEvidence(string field, string value)
    {
        var json = Fixture();
        json["checks"]![0]![field] = value;
        Assert.Throws<InvalidDataException>(() => Load(json));
    }

    [Theory]
    [InlineData("2.3.0-csharp")]
    [InlineData("2.3.1-csharp")]
    public void RejectsUnanchoredDependenciesDuplicateChecksAndPhysicalApproval(string version)
    {
        var json = Fixture(version);
        json["checks"]![0]!["dependencies"] = new JsonArray("missing.dxf");
        Assert.Throws<InvalidDataException>(() => Load(json));
        json = Fixture(version);
        json["checks"]!.AsArray().Add(json["checks"]![0]!.DeepClone());
        Assert.Throws<InvalidDataException>(() => Load(json));
        json = Fixture(version);
        json["checks"]![1]!["status"] = "pass";
        Assert.Throws<InvalidDataException>(() => Load(json));
        json = Fixture(version);
        json["productionApproved"] = true;
        Assert.Throws<InvalidDataException>(() => Load(json));
    }

    [Fact]
    public void RejectsNonReportJsonIncludingTheEnginesLatestPointer()
    {
        var pointer = new JsonObject { ["report"] = "ignored/report.json", ["html"] = "ignored/report.html" };
        Assert.Throws<InvalidDataException>(() => Load(pointer));
    }

    [Fact]
    public void DifferentCoverageAcrossSizesOrAnUnknownChangedInputInvalidatesReport()
    {
        var json = Fixture();
        json["checks"]!.AsArray().RemoveAt(3);
        Assert.Throws<InvalidDataException>(() => Load(json));
        json = Fixture();
        json["changedDuringRun"] = new JsonArray("unknown.file");
        Assert.Throws<InvalidDataException>(() => Load(json));
    }

    [Fact]
    public void UnreadableDependencySuppressesOnlyItsRowsAndSingleCheckIsSupported()
    {
        var json = Fixture();
        var checks = json["checks"]!.AsArray();
        checks.RemoveAt(3);
        checks.RemoveAt(1);
        json["fingerprints"]![Dxf] = new JsonObject { ["error"] = "FileNotFoundException" };
        var report = Load(json);
        Assert.Equal("blocked", report.Checks[0].Status);
        Assert.Equal("pass", report.Checks[0].RecordedStatus);
        Assert.True(report.Checks[0].HasUnreadableSource);
        Assert.Equal("pass", report.Checks[1].Status);
    }
}
