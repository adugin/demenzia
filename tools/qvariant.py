#!/usr/bin/env python3
"""Minimal QDataStream/QVariant reader, enough for what QSettings writes.

QSettings serialises non-native values with QDataStream (version Qt_4_0) as
  quint32 typeId | quint8 isNull | payload
Strings are UTF-16BE with a byte length; containers are length-prefixed.
"""
import struct, sys, json

# QMetaType ids as written by QDataStream
T_BOOL, T_INT, T_UINT, T_LONGLONG, T_ULONGLONG = 1, 2, 3, 4, 5
T_DOUBLE, T_MAP, T_LIST, T_STRING, T_STRINGLIST, T_BYTEARRAY = 6, 8, 9, 10, 11, 12


class R:
    # QSettings writes with QDataStream::Qt_4_0 (no isNull byte after the type);
    # the value SecureQSettings encrypts is written with the build's default
    # stream version, which does emit one. Hence the flag.
    def __init__(self, b, isnull=False):
        self.b = b
        self.i = 0
        self.isnull = isnull

    def take(self, n):
        if self.i + n > len(self.b):
            raise EOFError(f"want {n} at {self.i}, have {len(self.b) - self.i}")
        v = self.b[self.i:self.i + n]
        self.i += n
        return v

    def u8(self):
        return self.take(1)[0]

    def u32(self):
        return struct.unpack(">I", self.take(4))[0]

    def i32(self):
        return struct.unpack(">i", self.take(4))[0]

    def i64(self):
        return struct.unpack(">q", self.take(8))[0]

    def f64(self):
        return struct.unpack(">d", self.take(8))[0]

    def qbytes(self):
        n = self.u32()
        if n == 0xFFFFFFFF:
            return None
        return self.take(n)

    def qstr(self):
        n = self.u32()
        if n == 0xFFFFFFFF:
            return None
        return self.take(n).decode("utf-16-be")

    def qvariant(self):
        t = self.u32()
        if self.isnull:
            self.u8()
        if t == T_BOOL:
            return bool(self.u8())
        if t == T_INT:
            return self.i32()
        if t == T_UINT:
            return self.u32()
        if t in (T_LONGLONG, T_ULONGLONG):
            return self.i64()
        if t == T_DOUBLE:
            return self.f64()
        if t == T_STRING:
            return self.qstr()
        if t == T_BYTEARRAY:
            v = self.qbytes()
            return None if v is None else v.decode("utf-8", "replace")
        if t == T_STRINGLIST:
            return [self.qstr() for _ in range(self.u32())]
        if t == T_LIST:
            return [self.qvariant() for _ in range(self.u32())]
        if t == T_MAP:
            n = self.u32()
            d = {}
            for _ in range(n):
                k = self.qstr()
                d[k] = self.qvariant()
            return d
        raise ValueError(f"unhandled QMetaType id {t} at offset {self.i}")


def load(path):
    with open(path, "rb") as f:
        raw = f.read()
    last = None
    for flag in (False, True):
        try:
            r = R(raw, flag)
            v = r.qvariant()
            if r.i == len(raw):
                return v
            last = ValueError(f"trailing {len(raw)-r.i} bytes (isnull={flag})")
        except Exception as e:
            last = e
    raise last


if __name__ == "__main__":
    v = load(sys.argv[1])
    print(json.dumps(v, ensure_ascii=False, indent=2)[:int(sys.argv[2]) if len(sys.argv) > 2 else 4000])
