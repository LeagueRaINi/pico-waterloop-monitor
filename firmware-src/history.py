# =========================================================
# HISTORY
# One entry per bucket, oldest first, newest last.  An entry may be None,
# meaning "no data for that bucket" - the graph breaks the line there instead
# of inventing a value.  Every series shares the same bucket clock, so a given
# index is the same moment in time on both graphs.
# =========================================================
from array import array

import link
from config import HISTORY_POINTS, FINE_POINTS


class Series:
    """
    A rolling window of bucket averages, plus the bucket being filled.

    `hist` is a packed `array('f')`, not a list - each entry costs 4 bytes
    instead of a boxed float object's ~20, which is what makes the second,
    finer-grained history buffer for the zoomed-in view affordable. Arrays
    cannot hold `None`, so a missing bucket is NaN instead; every reader
    of `hist` treats `v != v` (true only for NaN) as "no data here". This
    MicroPython build's array has no `.pop()` at all (confirmed on the
    actual device, not just from the docs) - trimming is a slice
    assignment to an empty array instead, which it does support.
    """

    __slots__ = ("hist", "_total", "_count", "_max")

    def __init__(self, max_points=HISTORY_POINTS):
        self.hist = array("f")
        self._total = 0.0
        self._count = 0
        self._max = max_points

    def add(self, value):
        if value is not None:
            self._total += value
            self._count += 1

    def _bucket_avg(self):
        return (self._total / self._count) if self._count else float("nan")

    def close(self):
        """Commit the open bucket to history and start a fresh one."""
        self.hist.append(self._bucket_avg())
        excess = len(self.hist) - self._max
        if excess > 0:
            self.hist[0:excess] = array("f")
        self._total = 0.0
        self._count = 0

    def push_live(self):
        """
        Temporarily append the still-open bucket so the graphs move between
        bucket boundaries instead of freezing for a whole bucket at a time.

        `hist` is allowed to run one over the cap - trimming it would
        discard a real bucket that pop_live() could not put back.  The
        plotter just lets the oldest point fall off the left edge.
        """
        self.hist.append(self._bucket_avg())

    def pop_live(self):
        if self.hist:
            self.hist[-1:] = array("f")


loop_s  = Series()      # coolant, from the thermistor
cpu_s   = Series()      # cpu hotspot
gpu_s   = Series()      # gpu hotspot
cpu_w_s = Series()      # cpu package power
gpu_w_s = Series()      # gpu board power

ALL_SERIES = (loop_s, cpu_s, gpu_s, cpu_w_s, gpu_w_s)

# Same five, at FINE_BUCKET_SECONDS resolution, for the shortest zoom level.
loop_fine  = Series(FINE_POINTS)
cpu_fine   = Series(FINE_POINTS)
gpu_fine   = Series(FINE_POINTS)
cpu_w_fine = Series(FINE_POINTS)
gpu_w_fine = Series(FINE_POINTS)

ALL_FINE_SERIES = (loop_fine, cpu_fine, gpu_fine, cpu_w_fine, gpu_w_fine)

# =========================================================
# HISTORY BOOKKEEPING
# =========================================================
def accumulate(loop_temp):
    loop_s.add(loop_temp)
    loop_fine.add(loop_temp)
    # Only fold PC values in while the link is alive, so a dead bridge leaves
    # a gap in the history rather than a flat line at the last known value.
    if link.pc_link_fresh():
        cpu_s.add(link.pc_cpu)
        gpu_s.add(link.pc_gpu)
        cpu_w_s.add(link.pc_cpu_w)
        gpu_w_s.add(link.pc_gpu_w)
        cpu_fine.add(link.pc_cpu)
        gpu_fine.add(link.pc_gpu)
        cpu_w_fine.add(link.pc_cpu_w)
        gpu_w_fine.add(link.pc_gpu_w)


def close_bucket():
    for series in ALL_SERIES:
        series.close()


def close_fine_bucket():
    for series in ALL_FINE_SERIES:
        series.close()


def push_live():
    for series in ALL_SERIES:
        series.push_live()
    for series in ALL_FINE_SERIES:
        series.push_live()


def pop_live():
    for series in ALL_SERIES:
        series.pop_live()
    for series in ALL_FINE_SERIES:
        series.pop_live()
