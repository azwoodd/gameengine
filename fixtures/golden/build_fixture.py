"""Recreate the synthetic GLB from its metre-scale source. No external packages."""
import json
from pathlib import Path
import struct
import zlib

def pixel(rgba):
    def chunk(tag,data):
        return struct.pack(">I",len(data))+tag+data+struct.pack(">I",zlib.crc32(tag+data))
    return (b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",struct.pack(">IIBBBBB",1,1,8,6,0,0,0))
            +chunk(b"IDAT",zlib.compress(bytes([0,*rgba])))+chunk(b"IEND",b""))

def build(g):
    blob = bytearray()
    views = []
    def append(data):
        blob.extend(bytes(-len(blob)%4))
        views.append(dict(buffer=0,byteOffset=len(blob),byteLength=len(data)))
        blob.extend(data)
        return len(views)-1
    append(b"".join(struct.pack("<3f",*p) for p in g["points"]))
    append(struct.pack("<12H",*g["indices"]))
    append(b"".join(struct.pack("<2f",*p) for p in g["uv"]))
    images = [{"bufferView":append(pixel(p)),"mimeType":"image/png"} for p in
              (g["rgba"],[*g["orm"],255])]
    meta = dict(asset={"version":"2.0","generator":"Bobbin Mill fixture"},scene=0,
                scenes=[{"nodes":[0]}],nodes=[{"mesh":0}],buffers=[{"byteLength":len(blob)}],
                bufferViews=views,images=images,textures=[{"source":0},{"source":1}],
                materials=[{"doubleSided":True,"occlusionTexture":{"index":1},
                            "pbrMetallicRoughness":{"baseColorTexture":{"index":0},
                            "metallicRoughnessTexture":{"index":1}}}],
                meshes=[{"primitives":[{"attributes":{"POSITION":0,"TEXCOORD_0":2},
                                        "indices":1,"material":0}]}],
                accessors=[{"bufferView":0,"componentType":5126,"count":4,"type":"VEC3",
                            "min":g["bounds"][0],"max":g["bounds"][1]},
                           {"bufferView":1,"componentType":5123,"count":12,"type":"SCALAR"},
                           {"bufferView":2,"componentType":5126,"count":4,"type":"VEC2"}])
    j = json.dumps(meta,separators=(",",":")).encode()
    j += b" "*(-len(j)%4)
    blob.extend(bytes(-len(blob)%4))
    body = struct.pack("<I4s",len(j),b"JSON")+j+struct.pack("<I4s",len(blob),b"BIN\0")+blob
    return struct.pack("<4sII",b"glTF",2,12+len(body))+body

if __name__=="__main__":
    base = Path(__file__).parent
    (base/"wedge.glb").write_bytes(build(json.loads((base/"geometry.json").read_text())))
