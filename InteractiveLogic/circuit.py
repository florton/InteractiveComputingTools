"""The circuit being edited: parts, the wires between them, and the bend
points (nodes) wires pass through. Positions are canvas coordinates."""
import pygame

GATE_TYPES = ['AND', 'OR', 'NOT', 'NOR', 'NAND', 'XOR', 'XNOR']
PART_SIZES = {'GATE': (100, 50), 'SWITCH': (25, 26), 'LIGHT': (24, 24), 'CLOCK': (48, 25), 'NODE': (19, 19)}
DEFAULT_HALF_PERIOD = 1.0
MAX_GATE_INPUTS = 4
# Clock speeds to choose from, in cycles per second
CLOCK_SPEEDS = [0.1, 0.2, 0.5, 1, 2, 5, 10]


class Part:
    """Anything with a value: a gate, switch, light or clock.
    Inputs are numbered pins; every part except a light has one output."""
    kind = None
    labelPrefix = ''
    inputCount = 0
    hasOutput = True

    def __init__(self, id, rect):
        self.id = id
        self.rect = pygame.Rect(rect)

    @property
    def label(self):
        return self.labelPrefix + str(self.id)

    @property
    def idGroup(self):
        return self.kind

    def OutputPos(self):
        return self.rect.center

    def InputPos(self, pin):
        return self.rect.center

    def PinAt(self, pos):
        """('out', None), ('in', pin) or None for a point on the part."""
        if not self.rect.collidepoint(pos):
            return None
        if self.hasOutput:
            return ('out', None)
        return ('in', 0)

    def __repr__(self):
        return '<%s %s>' % (self.kind, self.id)


class Gate(Part):
    """Gates have 2 to MAX_GATE_INPUTS inputs, chosen by the user, like real
    2-, 3- and 4-input gates (NOT has one). Each input takes one wire."""
    labelPrefix = 'G'

    def __init__(self, kind, id, rect):
        super().__init__(id, rect)
        self.kind = kind
        self.baseInputs = 1 if kind == 'NOT' else 2
        self.maxInputs = 1 if kind == 'NOT' else MAX_GATE_INPUTS
        self.inputCount = self.baseInputs

    @property
    def idGroup(self):
        # all gate types share one numbering, as in the original program
        return 'GATE'

    def OutputPos(self):
        r = self.rect
        return (r.right - r.width // 10, r.centery)

    def InputPos(self, pin):
        return (self.rect.left + self.rect.width // 10, self.rect.top + PinOffset(pin, self.inputCount, self.rect.height))

    def PinAt(self, pos):
        if not self.rect.collidepoint(pos):
            return None
        relX, relY = pos[0] - self.rect.left, pos[1] - self.rect.top
        if relX > 2 * self.rect.width / 3:
            return ('out', None)
        if relX < self.rect.width / 3:
            return ('in', min(self.inputCount - 1, int(relY * self.inputCount / self.rect.height)))
        return None


def PinOffset(pin, count, height):
    """How far down a gate input sits: evenly spaced (a quarter and three
    quarters of the way down for two inputs, as in the gate pictures)."""
    return height * (2 * pin + 1) // (2 * count)


class Switch(Part):
    kind = 'SWITCH'
    labelPrefix = 'S'

    def __init__(self, id, rect, on=False):
        super().__init__(id, rect)
        self.on = on


class Light(Part):
    kind = 'LIGHT'
    labelPrefix = 'L'
    inputCount = 1
    hasOutput = False


class Clock(Part):
    kind = 'CLOCK'
    labelPrefix = 'C'

    def __init__(self, id, rect, halfPeriod=DEFAULT_HALF_PERIOD):
        super().__init__(id, rect)
        # seconds between flips, so a full cycle takes twice this
        self.halfPeriod = halfPeriod

    @property
    def frequency(self):
        """Cycles per second."""
        return 1 / (2 * self.halfPeriod)

    def SpeedText(self):
        hz = self.frequency
        return '%g Hz' % round(hz, 2)

    def NextSpeed(self, step):
        """The half period one preset faster (step > 0) or slower (step < 0)."""
        nearest = min(range(len(CLOCK_SPEEDS)), key=lambda i: abs(CLOCK_SPEEDS[i] - self.frequency))
        index = min(max(nearest + step, 0), len(CLOCK_SPEEDS) - 1)
        return 1 / (2 * CLOCK_SPEEDS[index])

    def OutputPos(self):
        return self.rect.midright


class Node:
    """A bend point. Several wires can share one where they branch."""
    kind = 'NODE'
    idGroup = 'NODE'

    def __init__(self, id, rect):
        self.id = id
        self.rect = pygame.Rect(rect)

    def __repr__(self):
        return '<NODE %s>' % self.id


class Wire:
    """Connects a part's output to one input pin of another part, passing
    through `nodes` in order from the source to the sink."""
    def __init__(self, id, source, sink, pin, nodes=()):
        self.id = id
        self.source = source
        self.sink = sink
        self.pin = pin
        self.nodes = list(nodes)

    def Points(self):
        return [self.source.OutputPos()] + [node.rect.center for node in self.nodes] + [self.sink.InputPos(self.pin)]

    def __repr__(self):
        return '<WIRE %s: %r -> %r pin %s>' % (self.id, self.source, self.sink, self.pin)


def MakePart(kind, id, center):
    size = PART_SIZES['GATE' if kind in GATE_TYPES else kind]
    rect = pygame.Rect((0, 0), size)
    rect.center = center
    if kind in GATE_TYPES:
        return Gate(kind, id, rect)
    return {'SWITCH': Switch, 'LIGHT': Light, 'CLOCK': Clock}[kind](id, rect)


def DistanceToSegment(point, start, end):
    px, py = point
    ax, ay = start
    bx, by = end
    dx, dy = bx - ax, by - ay
    lengthSquared = dx * dx + dy * dy
    t = 0 if lengthSquared == 0 else max(0, min(1, ((px - ax) * dx + (py - ay) * dy) / lengthSquared))
    cx, cy = ax + t * dx, ay + t * dy
    return ((px - cx) ** 2 + (py - cy) ** 2) ** 0.5


class Circuit:
    def __init__(self):
        self.parts = []
        self.wires = []
        self.nodes = []
        # goes up on every change to what is connected to what
        self.version = 0

    # ---------- lookups ----------

    def OfKind(self, *kinds):
        return [part for part in self.parts if part.kind in kinds]

    @property
    def switches(self):
        return self.OfKind('SWITCH')

    @property
    def lights(self):
        return self.OfKind('LIGHT')

    @property
    def clocks(self):
        return self.OfKind('CLOCK')

    def NextId(self, item):
        group = item.idGroup
        ids = [other.id for other in self.parts + self.nodes if other.idGroup == group]
        return max(ids) + 1 if ids else 0

    def NextWireId(self):
        return max((wire.id for wire in self.wires), default=-1) + 1

    def WiresInto(self, part, pin):
        return [wire for wire in self.wires if wire.sink is part and wire.pin == pin]

    def PartAt(self, pos):
        for part in reversed(self.parts):
            if part.rect.collidepoint(pos):
                return part
        return None

    def NodeAt(self, pos):
        for node in reversed(self.nodes):
            if node.rect.collidepoint(pos):
                return node
        return None

    def WireAt(self, pos, tolerance=5):
        for wire in reversed(self.wires):
            points = wire.Points()
            for start, end in zip(points, points[1:]):
                if DistanceToSegment(pos, start, end) <= tolerance:
                    return wire
        return None

    def BranchFrom(self, node):
        """Where a wire branching off at `node` starts: the source and the
        nodes leading up to it."""
        for wire in self.wires:
            if node in wire.nodes:
                return wire.source, wire.nodes[:wire.nodes.index(node) + 1]
        return None, []

    # ---------- changes ----------

    def Add(self, part):
        self.parts.append(part)
        self.version += 1
        return part

    def AddWire(self, wire):
        for node in wire.nodes:
            if node not in self.nodes:
                self.nodes.append(node)
        self.wires.append(wire)
        self.version += 1
        return wire

    def Remove(self, part):
        """Remove a part and every wire attached to it."""
        for wire in [wire for wire in self.wires if wire.source is part or wire.sink is part]:
            self.RemoveWire(wire)
        if part in self.parts:
            self.parts.remove(part)
        self.version += 1

    def ClaimInput(self, part, pin):
        """The pin a new wire into `pin` should use: that pin if it is free,
        else the nearest free one, else None (every input has a wire)."""
        free = [other for other in range(part.inputCount) if not self.WiresInto(part, other)]
        if not free:
            return None
        return min(free, key=lambda other: abs(other - pin))

    def SetInputCount(self, gate, count):
        """Give a gate `count` inputs. Adding puts a new input at the bottom;
        taking away removes an input with no wire. Returns False if it
        can't (out of range, or every input has a wire)."""
        if not isinstance(gate, Gate) or not gate.baseInputs <= count <= gate.maxInputs:
            return False
        empty = [pin for pin in range(gate.inputCount) if not self.WiresInto(gate, pin)]
        if gate.inputCount - count > len(empty):
            return False
        while gate.inputCount < count:
            gate.inputCount += 1
        while gate.inputCount > count:
            empty = [pin for pin in range(gate.inputCount) if not self.WiresInto(gate, pin)]
            if not empty:
                return False
            for wire in self.wires:
                if wire.sink is gate and wire.pin > empty[-1]:
                    wire.pin -= 1
            gate.inputCount -= 1
        self.version += 1
        return True

    def RemoveWire(self, wire):
        if wire in self.wires:
            self.wires.remove(wire)
        # drop bend points no other wire still uses
        used = {node for other in self.wires for node in other.nodes}
        self.nodes = [node for node in self.nodes if node in used]
        self.version += 1

    def RemoveNode(self, node):
        """Remove a bend point and every wire passing through it."""
        for wire in [wire for wire in self.wires if node in wire.nodes]:
            self.RemoveWire(wire)
        if node in self.nodes:
            self.nodes.remove(node)
        self.version += 1

    # ---------- for truth tables ----------

    def Netlist(self):
        """Plain-data description for logic.TruthRows (see logic.py)."""
        index = {part: i for i, part in enumerate(self.parts)}
        parts = []
        for part in self.parts:
            pins = [[index[wire.source] for wire in self.WiresInto(part, pin)] for pin in range(part.inputCount)]
            parts.append((part.kind, pins))
        return {
            'parts': parts,
            'switches': [index[part] for part in self.switches],
            'lights': [index[part] for part in self.lights],
        }

    # ---------- for undo ----------

    def StructureKey(self):
        """Everything the user edits (not switch positions), for spotting
        changes. Sorted, so list order doesn't matter."""
        return (
            tuple(sorted((part.kind, part.id, tuple(part.rect), part.inputCount, getattr(part, 'halfPeriod', 0))
                         for part in self.parts)),
            tuple(sorted((node.id, tuple(node.rect)) for node in self.nodes)),
            tuple(sorted((wire.id, wire.source.kind, wire.source.id, wire.sink.kind, wire.sink.id, wire.pin,
                          tuple(node.id for node in wire.nodes)) for wire in self.wires)),
        )


# ---------- save files ----------
# The file format is the original program's, so old files still load (and
# the original can still open new ones). Everything is plain lists:
#   gate   [None, rect, kind, [], on, id]
#   switch [None, rect, 'SWITCH', [], on, id]
#   light  [None, rect, 'LIGHT', [], on, id]
#   clock  [None, rect, 'CLOCK', [], on, id, secondsBetweenFlips, None]
#   node   [None, rect, 'NODE', [], False, id, wiresThroughIt]
#   wire   [[anchor, (kind, id), (x, y)], [anchor, (kind, id), (x, y)], 'LINE', id, on, [nodeIds]]
#   file   [gates, wires, switches, lights, clocks, nodes]
# Anchors say which end of a part a wire is on:
#   0 NOT input, 1 gate output, 2 lower gate input, 3 upper gate input,
#   4 switch, 5 light, 6 clock, and (new) 10 + n for input n of a gate
#   with more than two inputs, which the original program doesn't know.
# (New) a gate's record ends with its number of inputs.
# The original program allowed several wires on one gate input and OR'd
# them; loading gives each of those wires an input of its own.

SOURCE_ANCHORS = {'SWITCH': 4, 'CLOCK': 6}
GATE_OUTPUT_ANCHOR = 1
EXTRA_INPUT_ANCHOR = 10

def SinkAnchor(part, pin):
    if part.kind == 'LIGHT':
        return 5
    if part.inputCount == 1:
        return 0
    if part.inputCount == 2:
        return 3 if pin == 0 else 2
    return EXTRA_INPUT_ANCHOR + pin

def PinFromAnchor(anchor):
    if anchor >= EXTRA_INPUT_ANCHOR:
        return anchor - EXTRA_INPUT_ANCHOR
    return 1 if anchor == 2 else 0

def SpreadInputs(circuit, gate, savedCount=None):
    """Set a loaded gate's number of inputs, giving each wire into it an
    input of its own as far as it can (old files could stack them)."""
    count = min(max(savedCount or gate.baseInputs, gate.baseInputs), gate.maxInputs)
    pins = [circuit.WiresInto(gate, pin) for pin in range(gate.maxInputs + 1)]
    if all(len(wires) <= 1 for wires in pins) and not any(pins[count:]):
        gate.inputCount = count
        return
    pins = [circuit.WiresInto(gate, pin) for pin in range(max(gate.inputCount, 1 + max(
        (wire.pin for wire in circuit.wires if wire.sink is gate), default=0)))]
    newPins = []
    for index, wires in enumerate(pins):
        if not wires:
            if index < gate.baseInputs:
                newPins.append([])
            continue
        for wire in wires:
            if len(newPins) < gate.maxInputs:
                newPins.append([wire])
            else:
                newPins[-1].append(wire)
    while len(newPins) < gate.baseInputs:
        newPins.append([])
    for pin, wires in enumerate(newPins):
        for wire in wires:
            wire.pin = pin
    gate.inputCount = len(newPins)

def ToSaveData(circuit):
    def PartData(part):
        on = bool(getattr(part, 'on', False))
        data = [None, pygame.Rect(part.rect), part.kind, [], on, part.id]
        if part.kind == 'CLOCK':
            data += [part.halfPeriod, None]
        elif part.kind in GATE_TYPES:
            data.append(part.inputCount)
        return data

    gates = [PartData(part) for part in circuit.parts if part.kind in GATE_TYPES]
    wires = []
    for wire in circuit.wires:
        sourceAnchor = SOURCE_ANCHORS.get(wire.source.kind, GATE_OUTPUT_ANCHOR)
        wires.append([
            [sourceAnchor, (wire.source.kind, wire.source.id), wire.source.OutputPos()],
            [SinkAnchor(wire.sink, wire.pin), (wire.sink.kind, wire.sink.id), wire.sink.InputPos(wire.pin)],
            'LINE', wire.id, False, [node.id for node in wire.nodes]])
    nodes = []
    for node in circuit.nodes:
        users = sum(node in wire.nodes for wire in circuit.wires)
        nodes.append([None, pygame.Rect(node.rect), 'NODE', [], False, node.id, users])
    return [gates, wires,
            [PartData(part) for part in circuit.switches],
            [PartData(part) for part in circuit.lights],
            [PartData(part) for part in circuit.clocks],
            nodes]

def FromSaveData(data):
    gates, wires, switches, lights, clocks, nodes = data
    circuit = Circuit()
    savedCounts = {}
    for item in gates:
        gate = Gate(item[2], item[5], item[1])
        savedCounts[gate] = item[6] if len(item) > 6 else None
        circuit.parts.append(gate)
    for item in switches:
        circuit.parts.append(Switch(item[5], item[1], bool(item[4])))
    for item in lights:
        circuit.parts.append(Light(item[5], item[1]))
    for item in clocks:
        halfPeriod = item[6] if len(item) > 6 and item[6] else DEFAULT_HALF_PERIOD
        circuit.parts.append(Clock(item[5], item[1], halfPeriod))
    nodesById = {}
    for item in nodes:
        nodesById[item[5]] = Node(item[5], item[1])
        circuit.nodes.append(nodesById[item[5]])

    partsByKey = {(part.kind, part.id): part for part in circuit.parts}
    for item in wires:
        start, end = item[0], item[1]
        source = partsByKey.get(tuple(start[1]))
        sink = partsByKey.get(tuple(end[1]))
        if source is None or sink is None:
            raise ValueError('A wire connects to a part that is missing from the file')
        circuit.wires.append(Wire(item[3], source, sink, PinFromAnchor(end[0]),
                                  [nodesById[nodeId] for nodeId in item[5]]))
    for part in circuit.parts:
        if isinstance(part, Gate):
            SpreadInputs(circuit, part, savedCounts[part])
    # drop bend points no wire uses
    used = {node for wire in circuit.wires for node in wire.nodes}
    circuit.nodes = [node for node in circuit.nodes if node in used]
    return circuit
