"""鱼模网格的读写，以及可选动作文件的核对。
页面能给琉金、兰寿混入逐顶点动作：.assets-src/ryukin-motion.bin、ranchu-motion.bin，46 帧，每顶点 8 个 float32（位置、w、法线、w），首帧就是静止网格。
仓库不带动作文件，也不带生成它们的工具；没有文件或首帧对不上时，页面用程序步态。"""
import json
from pathlib import Path

import numpy as np

DESK = Path(__file__).resolve().parents[2]
STUDIO, CLIPS = DESK/'public/assets/models/studio', ('gold','ranchu')
FRAMES = 46


def target(name):
    return DESK/'.assets-src'/('ryukin-motion.bin' if name=='gold' else f'{name}-motion.bin')


def mesh(name, studio=None):
    """→ (glTF 描述, 二进制, 顶点视图)。改顶点视图就是改二进制"""
    d = (studio or STUDIO)/f'fish_{name}'
    doc, data = json.loads((d/f'fish_{name}.gltf').read_text('utf8')), bytearray((d/f'fish_{name}.bin').read_bytes())
    def view(key):
        a = doc['accessors'][doc['meshes'][0]['primitives'][0]['attributes'][key]]
        buffer = doc['bufferViews'][a['bufferView']]
        offset = buffer.get('byteOffset',0)+a.get('byteOffset',0)
        width = {'VEC2':2,'VEC3':3,'VEC4':4}[a['type']]
        if a['componentType']!=5126 or buffer.get('byteStride',width*4)!=width*4:
            raise ValueError(f'{name} 的 {key} 需要连续的浮点顶点数据')
        return a, np.frombuffer(data,'<f4',a['count']*width,offset).reshape(-1,width)
    return doc, data, view


def matches(name):
    """现有动作的首帧是不是当前网格。没有动作文件或没有这种鱼的片段返回 None"""
    f = target(name)
    if name not in CLIPS or not f.exists() or not (STUDIO/f'fish_{name}').exists(): return None
    rest = mesh(name)[2]('POSITION')[1]
    if f.stat().st_size!=FRAMES*len(rest)*8*4: return False
    return bool(np.allclose(np.fromfile(f,'<f4',len(rest)*8).reshape(-1,8)[:,:3],rest,atol=1e-5))
