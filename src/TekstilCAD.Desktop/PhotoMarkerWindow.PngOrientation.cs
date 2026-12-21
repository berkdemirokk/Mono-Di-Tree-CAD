using System.Buffers.Binary;
using System.IO;

namespace TekstilCAD.Desktop;

public partial class PhotoMarkerWindow
{
    // WIC has already identified a PNG. Its optional eXIf chunk may follow IDAT.
    // Skip compressed pixels and limit both chunk scans and optional metadata.
    private static int PngOrientation(Stream stream)
    {
        stream.Position = 8;
        Span<byte> header = stackalloc byte[8];
        for (int i = 0; i < 65_536 && stream.Length - stream.Position >= 12; i++)
        {
            stream.ReadExactly(header);
            uint length = BinaryPrimitives.ReadUInt32BigEndian(header);
            var type = header[4..];
            if (length > stream.Length - stream.Position - 4 || type.SequenceEqual("IEND"u8))
                break;
            if (!type.SequenceEqual("eXIf"u8))
            {
                stream.Position += length + 4L;
                continue;
            }

            if (length is < 26 or > 1_048_576) break;
            byte[] chunk = new byte[4 + (int)length];
            type.CopyTo(chunk);
            stream.ReadExactly(chunk.AsSpan(4));
            stream.ReadExactly(header[..4]);
            // PNG CRC covers the chunk type and data, not the length.
            uint crc = uint.MaxValue;
            foreach (byte value in chunk)
            {
                crc ^= value;
                for (int bit = 0; bit < 8; bit++)
                    crc = (crc >> 1) ^ ((crc & 1) == 0 ? 0u : 0xedb88320u);
            }
            if (~crc != BinaryPrimitives.ReadUInt32BigEndian(header)) break;
            return TiffOrientation(chunk.AsSpan(4));
        }
        return 1;
    }

    private static int TiffOrientation(ReadOnlySpan<byte> tiff)
    {
        // PNG stores TIFF directly. Only IFD0 describes the full-size image.
        if (tiff.Length < 26) return 1;
        bool little = tiff[..2].SequenceEqual("II"u8);
        if (!little && !tiff[..2].SequenceEqual("MM"u8)) return 1;
        ushort U16(ReadOnlySpan<byte> data) => little
            ? BinaryPrimitives.ReadUInt16LittleEndian(data) : BinaryPrimitives.ReadUInt16BigEndian(data);
        uint U32(ReadOnlySpan<byte> data) => little
            ? BinaryPrimitives.ReadUInt32LittleEndian(data) : BinaryPrimitives.ReadUInt32BigEndian(data);

        uint offset = U32(tiff[4..]);
        if (U16(tiff[2..]) != 42 || offset < 8 || offset > tiff.Length - 6) return 1;
        var directory = tiff[(int)offset..];
        int count = U16(directory);
        if (2 + 12 * count + 4 > directory.Length) return 1;
        int orientation = 0;
        for (int i = 0; i < count; i++)
        {
            var entry = directory.Slice(2 + 12*i, 12);
            if (U16(entry) != 274) continue;
            if (orientation != 0 || U16(entry[2..]) != 3 || U32(entry[4..]) != 1) return 1;
            orientation = U16(entry[8..]);
            if (orientation is < 1 or > 8) return 1;
        }
        return orientation == 0 ? 1 : orientation;
    }
}
