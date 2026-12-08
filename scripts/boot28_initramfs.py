"""Shared helpers for reading BOOT28 newc initramfs archives."""

HEADER_SIZE = 110
ALIGN = 4


def align4(value):
    return (value + ALIGN - 1) & ~(ALIGN - 1)


def parse_newc(data):
    """Parse concatenated ``070701`` newc archives without extracting paths."""
    entries = []
    offset = 0
    while offset < len(data):
        gap_start = offset
        while offset < len(data) and data[offset:offset + 6] != b"070701":
            if data[offset] != 0:
                raise ValueError(f"unexpected non-padding byte at initramfs offset {offset}")
            offset += 1
        if offset == len(data):
            break
        start = offset
        if start + HEADER_SIZE > len(data):
            raise ValueError("truncated newc header")
        header = data[start:start + HEADER_SIZE]
        fields = [int(header[index:index + 8], 16)
                  for index in range(6, HEADER_SIZE, 8)]
        namesize = fields[11]
        filesize = fields[6]
        if namesize < 1:
            raise ValueError("newc entry has an empty filename")
        name_start = start + HEADER_SIZE
        name_end = name_start + namesize
        data_start = align4(name_end)
        data_end = data_start + filesize
        end = align4(data_end)
        if end > len(data):
            raise ValueError("truncated newc name or file payload")
        raw_name = data[name_start:name_end]
        if not raw_name.endswith(b"\0"):
            raise ValueError("newc filename is not NUL terminated")
        try:
            name = raw_name[:-1].decode("utf-8")
        except UnicodeDecodeError as error:
            raise ValueError("newc filename is not UTF-8") from error
        entries.append({
            "name": name,
            "header": header,
            "fields": fields,
            "start": start,
            "end": end,
            "gap": data[gap_start:start],
            "name_region": data[name_start:data_start],
            "payload": data[data_start:data_end],
            "raw": data[start:end],
        })
        offset = end
    return entries, data[offset:]
