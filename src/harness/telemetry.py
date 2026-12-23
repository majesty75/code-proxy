"""Samples of a running recording for the trace monitor."""


class Samples:
    """Totals over time, thinned out so that a run of any length keeps a bounded number of points.

    records: what TRACE32 holds at that moment. Rates are left to the reader, because the time
    between two samples varies.
    """

    LIMIT = 240

    def __init__(self, interval: float = 2.0):
        self._interval, self._due = interval, 0.0
        self.points: list[dict] = []

    def due(self, seconds: float) -> bool:
        return seconds >= self._due

    def add(self, seconds: float, records: int, counts: dict[str, int]) -> list[dict]:
        """seconds: since the recording was armed. counts: lines with PASSED and FAILED so far."""
        self.points.append({"t": round(seconds, 1), "records": records, **counts})
        if len(self.points) > self.LIMIT:
            self.points = self.points[::2]
            self._interval *= 2
        self._due = seconds + self._interval
        return list(self.points)
