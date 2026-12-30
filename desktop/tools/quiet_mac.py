"""Apple Silicon 本机流畅度取样。统一内存没有独立显存负载计数器，和 4K 独显门禁分开。"""
import ctypes
from pathlib import Path
import re
import statistics
import subprocess
import time


def read(*cmd):
    return subprocess.check_output(cmd, text=True, timeout=3)


def gpu(samples=4, gap=.25):
    rows = []
    for i in range(samples):
        if i:
            time.sleep(gap)
        data = read('/usr/sbin/ioreg','-r','-c','IOAccelerator','-l','-d','1')
        rows.append([max(map(int, re.findall(r'"'+k+r' Utilization %"\s*=\s*(\d+)',data))) for k in ('Device','Renderer','Tiler')])
    return dict(apple=True,samples=rows,util=statistics.median(max(r) for r in rows))


def power():
    mode = int(re.search(r'lowpowermode\s+(\d+)',read('/usr/bin/pmset','-g','live'))[1])
    thermal = read('/usr/bin/pmset','-g','therm').strip()
    limits = [int(x) for x in re.findall(r'(?:CPU_Speed_Limit|CPU_Scheduler_Limit)\s*=\s*(\d+)',thermal)]
    if not limits and 'No CPU power status has been recorded' not in thermal:
        raise ValueError(thermal)
    warnings = [int(x) for x in re.findall(r'(?:Thermal_Level|Performance_Level)\s*=\s*(\d+)',thermal)]
    return dict(source=read('/usr/bin/pmset','-g','batt').splitlines()[0],lowPower=mode,thermal=thermal,
                warning=any(warnings),percent=min(limits,default=100),mhz=0)


def cpu(seconds=1.):
    # HOST_CPU_LOAD_INFO 的 user、system、idle、nice 四个累计时钟。
    lib = ctypes.CDLL('/usr/lib/libSystem.B.dylib')
    def ticks():
        a, n = (ctypes.c_uint*4)(), ctypes.c_uint(4)
        if lib.host_statistics(lib.mach_host_self(),3,a,ctypes.byref(n)) or n.value!=4:
            raise OSError('host_statistics 失败')
        return a
    start = ticks()
    time.sleep(seconds)
    delta = [(b-a) % 2**32 for a,b in zip(start,ticks())]
    return round(100*(1-delta[2]/sum(delta)),1)


def heavy(names):
    tasks = (s.split(None,1) for s in read('/bin/ps','-A','-o','pid=,comm=').splitlines())
    return [f'{Path(cmd).name}（{pid}）' for pid,cmd in tasks if Path(cmd).name.lower()+'.exe' in names]
