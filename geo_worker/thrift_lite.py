"""Minimal Thrift compact-protocol decoder for Parquet footers (read-only).

Used by geo_worker/acquire.py to read only the leading row-group statistics of a
remote Parquet footer (HTTP range requests) without downloading the whole footer.
Decodes structs into {field_id: value}. Raises EOFError when the buffer ends.
"""
import struct


class Reader:
    def __init__(self, data, on_item=None):
        self.b = data
        self.i = 0
        self.on_item = on_item

    def byte(self):
        if self.i >= len(self.b):
            raise EOFError
        v = self.b[self.i]
        self.i += 1
        return v

    def varint(self):
        shift = 0
        out = 0
        while True:
            v = self.byte()
            out |= (v & 0x7F) << shift
            if not v & 0x80:
                return out
            shift += 7

    def zigzag(self):
        n = self.varint()
        return (n >> 1) ^ -(n & 1)

    def binary(self):
        n = self.varint()
        if self.i + n > len(self.b):
            raise EOFError
        v = bytes(self.b[self.i:self.i + n])
        self.i += n
        return v

    def value(self, t, path=()):
        if t in (1, 2):  # bool in field header
            return t == 1
        if t == 3:
            return self.byte()
        if t in (4, 5, 6):
            return self.zigzag()
        if t == 7:
            if self.i + 8 > len(self.b):
                raise EOFError
            v = struct.unpack_from("<d", self.b, self.i)[0]
            self.i += 8
            return v
        if t == 8:
            return self.binary()
        if t in (9, 10):
            h = self.byte()
            n = h >> 4
            et = h & 0x0F
            if n == 15:
                n = self.varint()
            out = []
            for _ in range(n):
                if et in (1, 2):
                    out.append(self.byte() == 1)
                else:
                    out.append(self.value(et, path))
                if self.on_item is not None:
                    self.on_item(path, out)
            return out
        if t == 11:
            raise ValueError("thrift map unsupported")
        if t == 12:
            return self.struct(path)
        raise ValueError(f"unknown thrift type {t}")

    def struct(self, path=()):
        out = {}
        last = 0
        while True:
            h = self.byte()
            if h == 0:
                return out
            t = h & 0x0F
            d = h >> 4
            fid = last + d if d else self.zigzag()
            last = fid
            out[fid] = self.value(t, path + (fid,))
