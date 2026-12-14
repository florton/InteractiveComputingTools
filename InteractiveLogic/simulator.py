"""Event-driven simulation in real time.

Time is in seconds on time.monotonic(), the same clock in every process.
Every gate reacts GATE_DELAY after its inputs change; wires and lights react
instantly. Clocks flip at exact times. So the circuit behaves the same no
matter how often run_until is called (that is, whatever the frame rate).
"""
import heapq
import itertools
from logic import X, GateOutput, Resolve, IsConflict
from circuit import Gate, Switch, Light, Clock

GATE_DELAY = 0.01
# After a longer stall (the computer slept, say), the circuit is treated as
# paused instead of replaying everything it missed
MAX_CATCH_UP = 5.0
# Upper bound on work per run_until call, so a runaway circuit can't freeze
# the window; the simulation then runs slower than real time
MAX_EVENTS_PER_RUN = 20000

SET, FLIP = 0, 1


class Simulator:
    def __init__(self, circuit, now):
        self.circuit = circuit
        self.Reset(now)

    def Reset(self, now):
        """Start over: switches as they are, clocks low, gates unknown until they react."""
        self.now = now
        self.queue = []
        self.order = itertools.count()
        self.value = {}       # part -> its output value (a light: what it shows)
        self.heading = {}     # gate -> the value it will have once pending changes land
        self.clockRun = {}    # clock -> which run of flips is current (changing speed starts a new one)
        self.version = None
        self.recording = False
        self.samples = []     # [time, [(label, value), ...], [switches, lights, clocks]]
        self.lastObserved = None
        self.changes = 0      # goes up whenever any value changes (to know when to redraw)
        self.Sync()

    # ---------- keeping up with edits ----------

    def Sync(self):
        """Pick up parts and wires added or removed since last time."""
        if self.version == self.circuit.version:
            return
        self.version = self.circuit.version
        live = set(self.circuit.parts)
        for part in list(self.value):
            if part not in live:
                del self.value[part]
                self.heading.pop(part, None)
                self.clockRun.pop(part, None)
        for part in self.circuit.parts:
            if part not in self.value:
                if isinstance(part, Switch):
                    self.value[part] = part.on
                elif isinstance(part, Clock):
                    self.value[part] = False
                    self.StartClock(part, self.now)
                else:
                    self.value[part] = X

        self.drivers = {}
        self.fanout = {part: set() for part in self.circuit.parts}
        for wire in self.circuit.wires:
            self.drivers.setdefault((wire.sink, wire.pin), []).append(wire.source)
            self.fanout[wire.source].add(wire.sink)

        for part in self.circuit.parts:
            self.Evaluate(part, self.now)
        self.Observe(self.now)

    # ---------- reading values ----------

    def PinValues(self, part, pin):
        return [self.value[source] for source in self.drivers.get((part, pin), [])]

    def Inputs(self, part):
        return [Resolve(self.PinValues(part, pin)) for pin in range(part.inputCount)]

    def IsShorted(self, part, pin):
        return IsConflict(self.PinValues(part, pin))

    def WireCount(self, part, pin):
        return len(self.drivers.get((part, pin), []))

    # ---------- changing values ----------

    def Schedule(self, time, action, part, value=None):
        heapq.heappush(self.queue, (time, next(self.order), action, part, value))

    def StartClock(self, clock, time):
        run = self.clockRun.get(clock, 0) + 1
        self.clockRun[clock] = run
        self.Schedule(time + clock.halfPeriod, FLIP, clock, run)

    def SetClockSpeed(self, clock, halfPeriod, time):
        """Change how fast a clock flips; the next flip is one new half
        period from now."""
        clock.halfPeriod = halfPeriod
        if clock in self.value:
            self.StartClock(clock, max(time, self.now))

    def SetSwitch(self, switch, on, time):
        switch.on = on
        self.Schedule(max(time, self.now), SET, switch, on)

    def Evaluate(self, part, time):
        """Work out a part's new value from its inputs at `time`."""
        if isinstance(part, Gate):
            new = GateOutput(part.kind, self.Inputs(part))
            if new != self.heading.get(part, self.value[part]):
                self.heading[part] = new
                self.Schedule(time + GATE_DELAY, SET, part, new)
        elif isinstance(part, Light):
            new = self.Inputs(part)[0]
            if new != self.value[part]:
                self.value[part] = new
                self.changes += 1

    def RunUntil(self, target):
        self.Sync()
        if target - self.now > MAX_CATCH_UP:
            # treat the gap as a pause: everything pending moves later
            gap = target - self.now
            self.queue = [(event[0] + gap,) + event[1:] for event in self.queue]
            heapq.heapify(self.queue)
            self.now = target
        events = 0
        while self.queue and self.queue[0][0] <= target and events < MAX_EVENTS_PER_RUN:
            time = self.queue[0][0]
            changed = set()
            # everything happening at this instant, then whatever it affects
            while self.queue and self.queue[0][0] == time:
                _, _, action, part, value = heapq.heappop(self.queue)
                events += 1
                if part not in self.value:
                    continue  # deleted since
                if action == FLIP:
                    if value != self.clockRun.get(part):
                        continue  # from before a speed change
                    self.Schedule(time + part.halfPeriod, FLIP, part, value)
                    value = not self.value[part]
                if self.value[part] != value:
                    self.value[part] = value
                    self.changes += 1
                    changed.add(part)
            self.now = time
            for sink in {sink for part in changed for sink in self.fanout.get(part, ())}:
                self.Evaluate(sink, time)
            self.Observe(time)
        if not self.queue or self.queue[0][0] > target:
            self.now = target

    # ---------- timing diagram samples ----------

    def Observed(self):
        parts = self.circuit.switches + self.circuit.lights + self.circuit.clocks
        return [(part.label, self.value[part]) for part in parts]

    def Counts(self):
        return [len(self.circuit.switches), len(self.circuit.lights), len(self.circuit.clocks)]

    def Observe(self, time):
        """Record a sample when a switch, light or clock changed."""
        observed = self.Observed()
        if observed != self.lastObserved:
            self.lastObserved = observed
            if self.recording:
                self.samples.append([time, observed, self.Counts()])

    def StartRecording(self):
        self.Sync()
        self.recording = True
        self.samples = [[self.now, self.Observed(), self.Counts()]]

    def StopRecording(self):
        self.recording = False
        self.samples = []

    def TakeSamples(self):
        samples, self.samples = self.samples, []
        return samples
