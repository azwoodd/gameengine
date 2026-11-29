"""Generate original 4x4 PNG source maps for the DirectXTex smoke test."""
import struct
import sys
import zlib
from pathlib import Path

def png(colour):
    def chunk(tag, data):
        return struct.pack(">I",len(data))+tag+data+struct.pack(">I",zlib.crc32(tag+data))
    return (bytes.fromhex("89504e470d0a1a0a")+
            chunk(b"IHDR",struct.pack(">IIBBBBB",4,4,8,6,0,0,0))+
            chunk(b"IDAT",zlib.compress((bytes([0])+bytes(colour)*4)*4))+chunk(b"IEND",b""))

if __name__ == "__main__":
    out = Path(sys.argv[1])
    out.mkdir(exist_ok=True)
    for name, colour in {"base":[175,61,33,255],"orm":[241,112,9,255],"normal":[128,128,255,255]}.items():
        (out/(name+".png")).write_bytes(png(colour))
