using System.Buffers.Binary;
using System.IO;

namespace TekstilCAD.Desktop;

public partial class PhotoMarkerWindow
{
    // WIC has already identified a PNG. Its optional eXIf chunk may follow IDAT.
    // The photo byte limit also bounds the number of chunks (12 bytes minimum).
    // Read adjacent headers in batches and seek past large compressed payloads.
    private static int PngOrientation(Stream stream)
    {
        Span<byte> buffer = stackalloc byte[8192];
        long size = stream.Length, cursor = 8, start = 0, end = 0;
        while (cursor <= size - 12)
        {
            if (cursor + 8 > end)
            {
                stream.Position = start = cursor;
                end = Math.Min(start + buffer.Length, size);
                stream.ReadExactly(buffer[..(int)(end - start)]);
            }
            var header = buffer.Slice((int)(cursor - start), 8);
            uint length = BinaryPrimitives.ReadUInt32BigEndian(header);
            var type = header[4..];
            if (length > size - cursor - 12 || type.SequenceEqual("IEND"u8))
                break;
            if (type.SequenceEqual("eXIf"u8))
            {
                var orientation = TiffOrientation(stream, cursor + 8, length);
                if (orientation == 1) return 1;
                stream.Position = cursor + 4; // CRC includes the chunk type.
                return PngCrcMatches(stream, length + 4L, buffer) ? orientation : 1;
            }
            cursor += length + 12L;
        }
        return 1;
    }

    private static bool PngCrcMatches(Stream stream, long remaining, Span<byte> buffer)
    {
        // PNG uses IEEE CRC-32. Build its byte table once per orientation check.
        Span<uint> table = stackalloc uint[256];
        for (int i = 0; i < table.Length; i++)
        {
            uint value = (uint)i;
            for (int bit = 0; bit < 8; bit++)
                value = (value >> 1) ^ ((value & 1) == 0 ? 0u : 0xedb88320u);
            table[i] = value;
        }
        uint crc = uint.MaxValue;
        while (remaining > 0)
        {
            var block = buffer[..(int)Math.Min(remaining, buffer.Length)];
            stream.ReadExactly(block);
            foreach (byte value in block)
                crc = (crc >> 8) ^ table[(int)((crc ^ value) & 255)];
            remaining -= block.Length;
        }
        stream.ReadExactly(buffer[..4]);
        return ~crc == BinaryPrimitives.ReadUInt32BigEndian(buffer);
    }

    private static int TiffOrientation(Stream stream, long start, uint size)
    {
        // PNG stores TIFF directly. Only IFD0 describes the full-size image.
        if (size < 26) return 1;
        stream.Position = start;
        Span<byte> entry = stackalloc byte[12];
        stream.ReadExactly(entry[..8]);
        bool little = entry[..2].SequenceEqual("II"u8);
        if (!little && !entry[..2].SequenceEqual("MM"u8)) return 1;
        ushort U16(ReadOnlySpan<byte> data) => little
            ? BinaryPrimitives.ReadUInt16LittleEndian(data) : BinaryPrimitives.ReadUInt16BigEndian(data);
        uint U32(ReadOnlySpan<byte> data) => little
            ? BinaryPrimitives.ReadUInt32LittleEndian(data) : BinaryPrimitives.ReadUInt32BigEndian(data);

        uint offset = U32(entry[4..]);
        if (U16(entry[2..]) != 42 || offset < 8 || offset > size - 6) return 1;
        stream.Position = start + offset;
        stream.ReadExactly(entry[..2]);
        int count = U16(entry);
        if (2 + 12 * count + 4 > size - offset) return 1;
        int orientation = 0;
        for (int i = 0; i < count; i++)
        {
            stream.ReadExactly(entry);
            if (U16(entry) != 274) continue;
            if (orientation != 0 || U16(entry[2..]) != 3 || U32(entry[4..]) != 1) return 1;
            orientation = U16(entry[8..]);
            if (orientation is < 1 or > 8) return 1;
        }
        return orientation == 0 ? 1 : orientation;
    }
}
