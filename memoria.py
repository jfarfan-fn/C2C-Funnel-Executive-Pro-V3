"""Mide RSS y máximo del proceso sin registrar datos ni credenciales."""
import resource
from pathlib import Path
from time import perf_counter


def memory():
    rss = None
    for line in Path("/proc/self/status").read_text().splitlines():
        if line.startswith("VmRSS:"):
            rss = round(int(line.split()[1]) / 1024, 2)
            break
    return rss, round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 2)


def measured(logger, stage, action, *args):
    before, _ = memory()
    started = perf_counter()
    try:
        return action(*args)
    finally:
        after, peak = memory()
        logger.info("funnel fase=%s ms=%.2f rss_inicio_mb=%s rss_final_mb=%s pico_proceso_mb=%s",
                    stage, (perf_counter()-started)*1000, before, after, peak)
