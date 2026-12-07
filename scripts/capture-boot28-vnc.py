#!/usr/bin/env python3
"""Capture one frame from a QEMU VNC UNIX socket as PNG, and optionally send input.

QEMU's QMP screendump cannot read a VirGL scanout under egl-headless (it
reports "no surface"), but egl-headless copies every flushed scanout into the
surface it serves over VNC. This is a minimal RFB 3.8 client (no
authentication, raw encoding) for a probe started with --vnc-socket.
"""
import argparse
import socket
import struct
import time
import zlib


def recv_exact(sock, n):
    data = bytearray()
    while len(data) < n:
        chunk = sock.recv(n - len(data))
        if not chunk:
            raise ConnectionError("VNC server closed the connection")
        data += chunk
    return bytes(data)


def handshake(sock):
    version = recv_exact(sock, 12)
    if not version.startswith(b"RFB "):
        raise ValueError(f"not an RFB server: {version!r}")
    sock.sendall(b"RFB 003.008\n")
    count = recv_exact(sock, 1)[0]
    if count == 0:
        length = struct.unpack(">I", recv_exact(sock, 4))[0]
        raise ConnectionError(recv_exact(sock, length).decode(errors="replace"))
    types = recv_exact(sock, count)
    if 1 not in types:
        raise ValueError(f"server requires authentication: {list(types)}")
    sock.sendall(b"\x01")
    if struct.unpack(">I", recv_exact(sock, 4))[0] != 0:
        raise ConnectionError("VNC security handshake failed")
    sock.sendall(b"\x01")  # shared session
    width, height = struct.unpack(">HH", recv_exact(sock, 4))
    recv_exact(sock, 16)  # server pixel format; we set our own below
    name_length = struct.unpack(">I", recv_exact(sock, 4))[0]
    recv_exact(sock, name_length)
    # 32 bpp, depth 24, little endian, true colour, R at bit 16, G 8, B 0.
    sock.sendall(struct.pack(">BxxxBBBBHHHBBBxxx", 0, 32, 24, 0, 1, 255, 255, 255, 16, 8, 0))
    sock.sendall(struct.pack(">BxH i", 2, 1, 0))  # encodings: raw only
    return width, height


def read_frame(sock, width, height):
    frame = bytearray(width * height * 4)
    sock.sendall(struct.pack(">BBHHHH", 3, 0, 0, 0, width, height))
    while True:
        kind = recv_exact(sock, 1)[0]
        if kind == 0:
            break
        if kind == 2:  # bell
            continue
        if kind == 3:  # server cut text
            recv_exact(sock, 3)
            recv_exact(sock, struct.unpack(">I", recv_exact(sock, 4))[0])
            continue
        raise ValueError(f"unexpected server message {kind}")
    recv_exact(sock, 1)
    rectangles = struct.unpack(">H", recv_exact(sock, 2))[0]
    for _ in range(rectangles):
        x, y, w, h, encoding = struct.unpack(">HHHHi", recv_exact(sock, 12))
        if encoding == -223:  # desktop size
            width, height = w, h
            frame = bytearray(width * height * 4)
            continue
        if encoding != 0:
            raise ValueError(f"unexpected encoding {encoding}")
        pixels = recv_exact(sock, w * h * 4)
        for row in range(h):
            start = ((y + row) * width + x) * 4
            frame[start:start + w * 4] = pixels[row * w * 4:(row + 1) * w * 4]
    return width, height, frame


def write_png(path, width, height, bgrx):
    rows = bytearray()
    for y in range(height):
        rows.append(0)
        line = bgrx[y * width * 4:(y + 1) * width * 4]
        rgb = bytearray(width * 3)
        rgb[0::3] = line[2::4]
        rgb[1::3] = line[1::4]
        rgb[2::3] = line[0::4]
        rows += rgb

    def chunk(tag, data):
        body = tag + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)

    with open(path, "wb") as out:
        out.write(b"\x89PNG\r\n\x1a\n")
        out.write(chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)))
        out.write(chunk(b"IDAT", zlib.compress(bytes(rows), 6)))
        out.write(chunk(b"IEND", b""))


def click(sock, x, y):
    # QEMU's USB tablet drops a move that is followed at once by a button
    # change, so move first (twice, in case the pointer is already there),
    # and let the guest poll it before pressing.
    sock.sendall(struct.pack(">BBHH", 5, 0, max(x - 1, 0), y))
    time.sleep(0.4)
    sock.sendall(struct.pack(">BBHH", 5, 0, x, y))
    time.sleep(0.4)
    sock.sendall(struct.pack(">BBHH", 5, 1, x, y))
    time.sleep(0.15)
    sock.sendall(struct.pack(">BBHH", 5, 0, x, y))


KEYSYMS = {"tab": 0xFF09, "enter": 0xFF0D, "escape": 0xFF1B, "backspace": 0xFF08,
           "left": 0xFF51, "up": 0xFF52, "right": 0xFF53, "down": 0xFF54,
           "shift": 0xFFE1, "ctrl": 0xFFE3, "alt": 0xFFE9, "super": 0xFFEB, "space": 0x20}


def press_keys(sock, combo):
    """Press a key or a chord such as "shift+tab"; single characters are sent as themselves."""
    syms = [KEYSYMS[k] if k in KEYSYMS else ord(k) for k in combo.lower().split("+")]
    for sym in syms:
        sock.sendall(struct.pack(">BBxxI", 4, 1, sym))
        time.sleep(0.05)
    time.sleep(0.15)
    for sym in reversed(syms):
        sock.sendall(struct.pack(">BBxxI", 4, 0, sym))
        time.sleep(0.05)
    time.sleep(0.5)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("socket", help="the probe's vnc.sock")
    parser.add_argument("png", help="output PNG path")
    parser.add_argument("--click", metavar="X,Y", action="append", default=[],
                        help="send a left click at X,Y (absolute pointer) before capturing")
    parser.add_argument("--key", metavar="KEY", action="append", default=[],
                        help="press a key or chord (tab, enter, shift+tab, super, a, ...) before "
                             "capturing; keys go to the guest's keyboard, which Android does use")
    parser.add_argument("--settle", type=float, default=0.0,
                        help="seconds to wait after input before capturing")
    args = parser.parse_args()
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    sock.settimeout(120)
    sock.connect(args.socket)
    width, height = handshake(sock)
    for point in args.click:
        x, y = (int(v) for v in point.split(","))
        click(sock, x, y)
    for combo in args.key:
        press_keys(sock, combo)
    if args.settle:
        time.sleep(args.settle)
    width, height, frame = read_frame(sock, width, height)
    write_png(args.png, width, height, frame)
    print(f"{args.png} {width}x{height}")


if __name__ == "__main__":
    main()
