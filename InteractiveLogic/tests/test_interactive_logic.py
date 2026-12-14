"""Tests for Interactive Logic. Run from the InteractiveLogic folder:

    python -m unittest discover tests

They run headless (no windows appear).
"""
import os
import sys
import json
import base64
import pickle
import tempfile
import unittest
import multiprocessing
from concurrent.futures import ProcessPoolExecutor

os.environ['SDL_VIDEODRIVER'] = 'dummy'
os.environ['SDL_AUDIODRIVER'] = 'dummy'
os.environ['PYGAME_HIDE_SUPPORT_PROMPT'] = '1'
HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.dirname(HERE)
sys.path.insert(0, APP)

import pygame
import logic
import saveload
import panels
import webio
import editor as editorModule
from logic import X
from circuit import Circuit, Gate, Node, Wire, MakePart, MAX_GATE_INPUTS, CLOCK_SPEEDS
from simulator import Simulator, GATE_DELAY, MAX_CATCH_UP
from editor import Editor, MIN_SIZE, SIDEBAR_WIDTH

SAVED = os.path.join(APP, 'Saved Circuits')


def Build(*kinds):
    """A circuit with one part per kind, laid out in a row."""
    circuit = Circuit()
    parts = []
    for index, kind in enumerate(kinds):
        part = MakePart(kind, 0, (100 + 150 * index, 100))
        part.id = circuit.NextId(part)
        parts.append(circuit.Add(part))
    return circuit, parts

def Connect(circuit, source, sink, pin=0):
    pin = circuit.ClaimInput(sink, pin)
    assert pin is not None, 'no free input on %r' % sink
    return circuit.AddWire(Wire(circuit.NextWireId(), source, sink, pin))


# ---------- logic ----------

class Logic(unittest.TestCase):
    def test_two_input_gates(self):
        table = {
            'AND':  [0, 0, 0, 1], 'OR':   [0, 1, 1, 1], 'NAND': [1, 1, 1, 0],
            'NOR':  [1, 0, 0, 0], 'XOR':  [0, 1, 1, 0], 'XNOR': [1, 0, 0, 1],
        }
        for kind, expected in table.items():
            got = [int(logic.GateOutput(kind, [a, b])) for a in (False, True) for b in (False, True)]
            self.assertEqual(got, expected, kind)

    def test_three_input_gates(self):
        self.assertIs(logic.GateOutput('AND', [True, True, False]), False)
        self.assertIs(logic.GateOutput('AND', [True, True, True]), True)
        self.assertIs(logic.GateOutput('OR', [False, False, True]), True)
        self.assertIs(logic.GateOutput('XOR', [True, True, True]), False)   # exactly one, not parity

    def test_unknown_values(self):
        self.assertIs(logic.GateOutput('AND', [False, X]), False)   # a 0 settles an AND
        self.assertIs(logic.GateOutput('AND', [True, X]), X)
        self.assertIs(logic.GateOutput('OR', [True, X]), True)      # a 1 settles an OR
        self.assertIs(logic.GateOutput('OR', [False, X]), X)
        self.assertIs(logic.GateOutput('NOT', [X]), X)
        self.assertIs(logic.GateOutput('XOR', [True, X]), X)

    def test_wires_on_one_pin(self):
        # only old files can have these now
        self.assertIs(logic.Resolve([]), False)              # unconnected reads as 0
        self.assertIs(logic.Resolve([True, True]), True)
        self.assertIs(logic.Resolve([True, False]), X)       # short circuit

    def test_loop_with_fanout_is_detected(self):
        # the original loop detector recursed forever on this circuit
        circuit, (s, g0, g1, g2, light) = Build('SWITCH', 'NOT', 'OR', 'OR', 'LIGHT')
        circuit.SetInputCount(g1, 3)
        Connect(circuit, s, g0)
        Connect(circuit, g0, g1, 0)
        Connect(circuit, g0, g1, 1)
        Connect(circuit, g2, g1, 2)
        Connect(circuit, g1, g2)
        Connect(circuit, g1, light)
        self.assertTrue(logic.FindLoop(circuit.Netlist()))

    def test_fanout_without_loop(self):
        circuit, (s, g0, g1, light) = Build('SWITCH', 'NOT', 'XOR', 'LIGHT')
        Connect(circuit, s, g0)
        Connect(circuit, g0, g1, 0)
        Connect(circuit, g0, g1, 1)
        Connect(circuit, g1, light)
        netlist = circuit.Netlist()
        self.assertFalse(logic.FindLoop(netlist))
        self.assertEqual(logic.TruthRows(netlist, 0, 2), [[False], [False]])

    def test_full_adder_truth_table(self):
        netlist = saveload.ReadCircuit(os.path.join(SAVED, 'FullAdder.logic')).Netlist()
        rows = logic.TruthRows(netlist, 0, 8)
        columns = sorted(zip(*rows))
        sums = [bin(row).count('1') for row in range(8)]
        expected = sorted([tuple(n % 2 == 1 for n in sums), tuple(n >= 2 for n in sums)])
        self.assertEqual(columns, expected)

    def test_four_to_one_mux_truth_table(self):
        # the original program OR'd several wires on one input; this circuit
        # relied on that for its 3-input ANDs and 4-input OR
        netlist = saveload.ReadCircuit(os.path.join(SAVED, '4-1Mux.logic')).Netlist()
        for row, (out,) in enumerate(logic.TruthRows(netlist, 0, 64)):
            s = logic.SwitchValues(row, 6)
            self.assertEqual(out, [s[2], s[3], s[4], s[5]][s[0] + 2 * s[1]], s)


# ---------- the circuit model ----------

class Model(unittest.TestCase):
    def test_choosing_how_many_inputs(self):
        circuit, (gate, a, b) = Build('AND', 'SWITCH', 'SWITCH')
        self.assertEqual(gate.inputCount, 2)
        self.assertTrue(circuit.SetInputCount(gate, 4))
        self.assertFalse(circuit.SetInputCount(gate, MAX_GATE_INPUTS + 1))
        self.assertFalse(circuit.SetInputCount(gate, 1))
        Connect(circuit, a, gate, 0)
        Connect(circuit, b, gate, 3)
        self.assertTrue(circuit.SetInputCount(gate, 2))      # takes away the empty ones
        self.assertEqual(sorted(w.pin for w in circuit.wires), [0, 1])
        self.assertTrue(circuit.SetInputCount(gate, 3))      # new input at the bottom, empty
        self.assertEqual(sorted(w.pin for w in circuit.wires), [0, 1])
        self.assertFalse(circuit.SetInputCount(gate, 1))

    def test_one_wire_per_input(self):
        circuit, (a, b, c, gate) = Build('SWITCH', 'SWITCH', 'SWITCH', 'AND')
        Connect(circuit, a, gate, 0)
        self.assertEqual(circuit.ClaimInput(gate, 0), 1)     # the free one instead
        Connect(circuit, b, gate, 0)
        self.assertIsNone(circuit.ClaimInput(gate, 0))       # full
        self.assertEqual(gate.inputCount, 2)                 # never grows by itself

    def test_not_gates_and_lights_take_one_wire(self):
        circuit, (a, b, g, light) = Build('SWITCH', 'SWITCH', 'NOT', 'LIGHT')
        Connect(circuit, a, g)
        Connect(circuit, a, light)
        self.assertIsNone(circuit.ClaimInput(g, 0))
        self.assertIsNone(circuit.ClaimInput(light, 0))
        self.assertFalse(circuit.SetInputCount(g, 2))

    def test_deleting_a_wire_keeps_the_inputs(self):
        circuit, (a, b, c, gate) = Build('SWITCH', 'SWITCH', 'SWITCH', 'OR')
        circuit.SetInputCount(gate, 3)
        wires = [Connect(circuit, source, gate) for source in (a, b, c)]
        circuit.RemoveWire(wires[1])
        self.assertEqual(gate.inputCount, 3)

    def test_clock_speeds(self):
        circuit, (clock,) = Build('CLOCK')
        self.assertEqual(clock.SpeedText(), '0.5 Hz')
        clock.halfPeriod = clock.NextSpeed(1)
        self.assertEqual(clock.SpeedText(), '1 Hz')
        for _ in range(20):
            clock.halfPeriod = clock.NextSpeed(1)
        self.assertEqual(clock.frequency, CLOCK_SPEEDS[-1])
        for _ in range(20):
            clock.halfPeriod = clock.NextSpeed(-1)
        self.assertEqual(clock.frequency, CLOCK_SPEEDS[0])

    def test_deleting_a_node_deletes_its_wires(self):
        circuit, (s, light) = Build('SWITCH', 'LIGHT')
        node = Node(0, pygame.Rect(0, 0, 19, 19))
        circuit.AddWire(Wire(0, s, light, 0, [node]))
        circuit.RemoveNode(node)
        self.assertEqual((circuit.wires, circuit.nodes), ([], []))

    def test_branch_from_node(self):
        circuit, (s, l0, l1) = Build('SWITCH', 'LIGHT', 'LIGHT')
        n0, n1 = Node(0, pygame.Rect(0, 0, 19, 19)), Node(1, pygame.Rect(50, 0, 19, 19))
        circuit.AddWire(Wire(0, s, l0, 0, [n0, n1]))
        self.assertEqual(circuit.BranchFrom(n0), (s, [n0]))
        circuit.AddWire(Wire(1, s, l1, 0, [n0]))
        circuit.RemoveWire(circuit.wires[0])
        self.assertEqual(circuit.nodes, [n0])   # still used by the branch


# ---------- save files ----------

class SaveFiles(unittest.TestCase):
    def test_old_python2_saves_load(self):
        for name in os.listdir(SAVED):
            circuit = saveload.ReadCircuit(os.path.join(SAVED, name))
            self.assertTrue(circuit.parts, name)
            for wire in circuit.wires:
                self.assertLess(wire.pin, wire.sink.inputCount, name)
                if isinstance(wire.sink, Gate):   # (test.logic has two wires into a light)
                    self.assertEqual(len(circuit.WiresInto(wire.sink, wire.pin)), 1, name)

    def test_round_trip_keeps_everything(self):
        circuit = saveload.ReadCircuit(os.path.join(SAVED, '4-1Mux.logic'))
        circuit.switches[0].on = True
        gate = circuit.OfKind('NOT')[0]
        clock = MakePart('CLOCK', 0, (50, 50))
        clock.halfPeriod = 0.1
        circuit.Add(clock)
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'copy.logic')
            saveload.WriteCircuit(circuit, path)
            again = saveload.ReadCircuit(path)
        self.assertEqual(again.StructureKey(), circuit.StructureKey())
        self.assertTrue(again.switches[0].on)
        self.assertEqual(again.clocks[0].halfPeriod, 0.1)

    def test_empty_extra_inputs_survive_saving(self):
        circuit, (gate,) = Build('AND')
        circuit.SetInputCount(gate, 4)
        again = saveload.BytesToCircuit(saveload.CircuitToBytes(circuit))
        self.assertEqual(again.parts[0].inputCount, 4)

    def test_malicious_save_file_is_refused(self):
        class Evil:
            def __reduce__(self):
                return (os.system, ('echo hacked',))
        with self.assertRaises(pickle.UnpicklingError):
            saveload.BytesToCircuit(pickle.dumps([[], [], [Evil()], [], [], []]))


# ---------- simulation ----------

def RunFrames(sim, start, end, fps):
    t = start
    while t < end:
        t = min(end, t + 1 / fps)
        sim.RunUntil(t)

def Rises(samples, label):
    values = [(t, dict(observed)[label]) for t, observed, _ in samples]
    return [round(t, 9) for (t, on), (_, before) in zip(values[1:], values) if on and not before]

class Simulation(unittest.TestCase):
    def test_gate_delay_is_exact(self):
        circuit, (s, n1, n2, light) = Build('SWITCH', 'NOT', 'NOT', 'LIGHT')
        Connect(circuit, s, n1)
        Connect(circuit, n1, n2)
        Connect(circuit, n2, light)
        sim = Simulator(circuit, 0.0)
        sim.RunUntil(1.0)
        self.assertIs(sim.value[light], False)
        sim.StartRecording()
        sim.SetSwitch(s, True, 2.0)
        sim.RunUntil(3.0)
        self.assertEqual(Rises(sim.TakeSamples(), 'L0'), [2.0 + 2 * GATE_DELAY])

    def test_same_result_at_any_frame_rate(self):
        def Trace(fps):
            circuit, (clock, gate, s, light) = Build('CLOCK', 'AND', 'SWITCH', 'LIGHT')
            clock.halfPeriod = 0.25
            Connect(circuit, clock, gate)
            Connect(circuit, s, gate)
            Connect(circuit, gate, light)
            sim = Simulator(circuit, 100.0)
            sim.StartRecording()
            sim.SetSwitch(s, True, 100.0)
            RunFrames(sim, 100.0, 103.0, fps)
            return [(round(t, 9), values) for t, values, _ in sim.TakeSamples()]
        fast = Trace(240)
        for fps in (60, 7, 0.5):
            self.assertEqual(Trace(fps), fast)
        samples = [(t, values, None) for t, values in fast]
        self.assertEqual(Rises(samples, 'C0')[:3], [100.25, 100.75, 101.25])
        self.assertEqual(Rises(samples, 'L0')[:3], [round(t + GATE_DELAY, 9) for t in (100.25, 100.75, 101.25)])

    def test_changing_clock_speed(self):
        circuit, (clock,) = Build('CLOCK')
        sim = Simulator(circuit, 0.0)
        sim.StartRecording()
        sim.RunUntil(1.5)                        # flipped high at 1.0
        sim.SetClockSpeed(clock, 0.25, 1.5)      # now 2 Hz
        sim.RunUntil(3.0)
        samples = sim.TakeSamples()
        flips = [round(t, 9) for t, _, _ in samples[1:]]
        self.assertEqual(flips, [1.0, 1.75, 2.0, 2.25, 2.5, 2.75, 3.0])

    def test_short_circuit_in_old_files_is_unknown(self):
        circuit, (a, b, light) = Build('SWITCH', 'SWITCH', 'LIGHT')
        circuit.AddWire(Wire(0, a, light, 0))
        circuit.AddWire(Wire(1, b, light, 0))
        sim = Simulator(circuit, 0.0)
        sim.RunUntil(0.1)
        self.assertIs(sim.value[light], False)      # both off: they agree
        sim.SetSwitch(a, True, 0.2)
        sim.RunUntil(0.3)
        self.assertIs(sim.value[light], X)
        self.assertTrue(sim.IsShorted(light, 0))

    def test_sr_latch_holds_its_state(self):
        circuit, (s, r, q, nq, light) = Build('SWITCH', 'SWITCH', 'NOR', 'NOR', 'LIGHT')
        Connect(circuit, r, q, 0)
        Connect(circuit, nq, q, 1)
        Connect(circuit, s, nq, 0)
        Connect(circuit, q, nq, 1)
        Connect(circuit, q, light)
        sim = Simulator(circuit, 0.0)
        sim.RunUntil(1.0)
        self.assertIs(sim.value[light], X)          # never set: unknown, like a real latch
        sim.SetSwitch(s, True, 1.0)
        sim.SetSwitch(s, False, 1.5)
        sim.RunUntil(2.0)
        self.assertIs(sim.value[light], True)       # set, and it stays set
        sim.SetSwitch(r, True, 2.0)
        sim.SetSwitch(r, False, 2.5)
        sim.RunUntil(3.0)
        self.assertIs(sim.value[light], False)

    def test_ring_oscillator(self):
        circuit, (gate, light) = Build('NOT', 'LIGHT')
        Connect(circuit, gate, gate)
        Connect(circuit, gate, light)
        sim = Simulator(circuit, 0.0)
        # a NOT feeding itself starts unknown and stays unknown, as in a
        # real circuit with no way to settle; nudge it with a known value
        sim.value[gate] = False
        sim.Evaluate(gate, 0.0)
        sim.StartRecording()
        sim.RunUntil(1.0)
        changes = len(sim.TakeSamples()) - 1
        self.assertAlmostEqual(changes, 1.0 / GATE_DELAY, delta=2)

    def test_long_stall_counts_as_a_pause(self):
        circuit, (clock,) = Build('CLOCK')
        sim = Simulator(circuit, 0.0)
        sim.StartRecording()
        sim.RunUntil(0.5)
        sim.RunUntil(0.5 + MAX_CATCH_UP + 100)     # the computer slept
        self.assertLess(len(sim.TakeSamples()), 5)

    def test_edits_while_running(self):
        circuit, (s, gate, light) = Build('SWITCH', 'NOT', 'LIGHT')
        Connect(circuit, s, gate)
        Connect(circuit, gate, light)
        sim = Simulator(circuit, 0.0)
        sim.RunUntil(1.0)
        self.assertIs(sim.value[light], True)
        circuit.Remove(gate)
        sim.RunUntil(2.0)
        self.assertIs(sim.value[light], False)
        self.assertNotIn(gate, sim.value)


# ---------- truth tables ----------

class TruthTables(unittest.TestCase):
    def netlist(self):
        circuit, parts = Build(*(['SWITCH'] * 8 + ['XOR'] * 4 + ['OR', 'LIGHT']))
        switches, xors, final, light = parts[:8], parts[8:12], parts[12], parts[13]
        for index, gate in enumerate(xors):
            Connect(circuit, switches[2 * index], gate, 0)
            Connect(circuit, switches[2 * index + 1], gate, 1)
        circuit.SetInputCount(final, 4)
        for gate in xors:
            Connect(circuit, gate, final)
        Connect(circuit, final, light)
        return circuit.Netlist()

    def run_job(self, job):
        while not job.Step():
            pass
        return job.Rows()

    def test_a_slice_per_frame(self):
        netlist = self.netlist()
        job = panels.TruthTableJob(netlist)
        self.assertFalse(job.parallel)
        self.assertEqual(self.run_job(job), logic.TruthRows(netlist, 0, 256))

    def test_parallel_matches(self):
        netlist = self.netlist()
        with ProcessPoolExecutor(max_workers=2, mp_context=multiprocessing.get_context('spawn')) as pool:
            job = panels.TruthTableJob(netlist, lambda: pool, inlineWork=0)
            self.assertTrue(job.parallel)
            self.assertEqual(self.run_job(job), logic.TruthRows(netlist, 0, 256))


# ---------- the browser's file helpers, with a stand-in for the page ----------

class FakeStorage:
    def __init__(self):
        self.items = {}
    def setItem(self, key, value):
        self.items[key] = value
    def getItem(self, key):
        return self.items.get(key)

class FakeWindow:
    def __init__(self):
        self.localStorage = FakeStorage()
        self.downloads = []
        self.pickerOpened = 0
    def eval(self, code):
        self.interactiveLogicUploaded = ''
    def interactiveLogicDownload(self, name, data):
        self.downloads.append((name, base64.b64decode(data)))
    def interactiveLogicPickFile(self):
        self.pickerOpened += 1
    def UserPicks(self, name, data):
        self.interactiveLogicUploaded = json.dumps({'name': name, 'data': base64.b64encode(data).decode()})


class WebFiles(unittest.TestCase):
    def setUp(self):
        self.window = FakeWindow()
        self.window.eval(webio.HELPERS)
        webio._window = self.window

    def tearDown(self):
        webio._window = None

    def test_download_pick_and_store(self):
        webio.Download('a.logic', b'\x00\x01data')
        self.assertEqual(self.window.downloads, [('a.logic', b'\x00\x01data')])
        self.assertIsNone(webio.TakePickedFile())
        webio.PickFile()
        self.window.UserPicks('b.logic', b'\xff bytes')
        self.assertEqual(webio.TakePickedFile(), ('b.logic', b'\xff bytes'))
        self.assertIsNone(webio.TakePickedFile())          # only once
        self.assertIsNone(webio.Stored())
        webio.Store(b'\x80 circuit')
        self.assertEqual(webio.Stored(), b'\x80 circuit')


# ---------- the real editor, driven by scripted events ----------

M, D, U = pygame.MOUSEMOTION, pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP

def move(x, y, buttons=(0, 0, 0), rel=(0, 0)):
    return [pygame.event.Event(M, pos=(x, y), rel=rel, buttons=buttons)]

def press(x, y, button=1):
    return [pygame.event.Event(M, pos=(x, y), rel=(0, 0), buttons=(0, 0, 0)),
            pygame.event.Event(D, pos=(x, y), button=button)]

def release(x, y, button=1):
    return [pygame.event.Event(U, pos=(x, y), button=button)]

def wheel(x, y, amount):
    return move(x, y) + [pygame.event.Event(pygame.MOUSEWHEEL, x=0, y=amount, flipped=False,
                                            precise_x=0.0, precise_y=float(amount))]

def key(k, mod=0):
    return [pygame.event.Event(pygame.KEYDOWN, key=k, mod=mod, unicode='', scancode=0)]

def click(x, y, button=1):
    yield press(x, y, button)
    yield release(x, y, button)
    yield []

def frames(n):
    for _ in range(n):
        yield []


class EditorTest(unittest.TestCase):
    """Each test writes a script: a generator yielding one list of events per
    frame, which can look at self.app between frames."""

    def run_script(self, script, size=(1000, 720)):
        self.t = 1000.0
        self.app = Editor(now=lambda: self.t, size=size)
        self.app.fps = 0
        steps = script()
        done = []
        real_get = pygame.event.get

        def get(*args, **kwargs):
            self.t += 1 / 60
            try:
                return next(steps) or []
            except StopIteration:
                done.append(True)
                return [pygame.event.Event(pygame.QUIT)]
        pygame.event.get = get
        try:
            self.app.Run()
        finally:
            pygame.event.get = real_get
        self.assertTrue(done, 'script did not finish')

    def button(self, name):
        return self.app.buttons[name].center

    def gate_slot(self, index):
        bar = self.app.gateBar
        return (bar.left + bar.width * (2 * index + 1) // 14, 40)

    def spawn(self, name, to):
        yield press(*(self.button(name) if isinstance(name, str) else self.gate_slot(name)))
        yield move(*to, buttons=(1, 0, 0))
        yield release(*to)
        yield []

    def wire(self, *points):
        """Wiring mode, then click each point, then leave wiring mode."""
        yield from click(*self.button('LINE'))
        for point in points:
            yield from click(*point)
        yield from click(700, 700, 3)

    def and_circuit(self):
        """S0 -> AND top input, S1 -> AND bottom input, AND -> L0. AND at (400, 300)."""
        yield from self.spawn('SWITCH', (200, 250))
        yield from self.spawn('SWITCH', (200, 350))
        yield from self.spawn('LIGHT', (600, 300))
        yield from self.spawn(0, (400, 300))
        yield from self.wire((200, 250), (360, 285))
        yield from self.wire((200, 350), (360, 315))
        yield from self.wire((440, 300), (600, 300))

    def light(self):
        return self.app.sim.value[self.app.circuit.lights[0]]

    def test_and_gate_lights_up(self):
        def script():
            yield from self.and_circuit()
            self.assertEqual(len(self.app.circuit.wires), 3)
            yield from frames(5)
            self.assertIs(self.light(), False)
            yield from click(200, 250)
            yield from click(200, 350)
            yield from frames(5)
            self.assertIs(self.light(), True)
            yield from click(200, 350)
            yield from frames(5)
            self.assertIs(self.light(), False)
        self.run_script(script)

    def test_scroll_a_gate_for_more_inputs(self):
        def script():
            yield from self.and_circuit()
            yield from self.spawn('SWITCH', (200, 450))
            yield from self.wire((200, 450), (360, 285))
            self.assertEqual(len(self.app.circuit.wires), 3)      # refused: both inputs taken
            self.assertIn('Scroll over it', self.app.status)
            gate = self.app.circuit.OfKind('AND')[0]
            yield wheel(400, 300, 1)
            self.assertEqual(gate.inputCount, 3)
            yield from self.wire((200, 450), (360, 315))
            self.assertEqual(len(self.app.circuit.wires), 4)
            for switch in self.app.circuit.switches[:2]:
                yield from click(*switch.rect.center)
            yield from frames(5)
            self.assertIs(self.light(), False)       # third input still off
            yield from click(200, 450)
            yield from frames(5)
            self.assertIs(self.light(), True)
            yield key(pygame.K_MINUS)                # every input has a wire: refused
            self.assertEqual(gate.inputCount, 3)
            yield key(pygame.K_z, pygame.KMOD_CTRL)  # undo the wire
            yield move(400, 300)
            yield key(pygame.K_MINUS)
            yield []
            self.assertEqual(self.app.circuit.OfKind('AND')[0].inputCount, 2)
        self.run_script(script)

    def test_a_light_takes_one_wire(self):
        def script():
            yield from self.spawn('SWITCH', (200, 250))
            yield from self.spawn('SWITCH', (200, 350))
            yield from self.spawn('LIGHT', (600, 300))
            yield from self.wire((200, 250), (600, 300))
            yield from click(*self.button('LINE'))
            yield from click(200, 350)
            yield from click(600, 300)
            self.assertIn('already has a wire', self.app.status)
            self.assertIsNotNone(self.app.pending)   # still drawing: pick another input
            yield from click(700, 700, 3)
            self.assertEqual(len(self.app.circuit.wires), 1)
        self.run_script(script)

    def test_clock_speed(self):
        def script():
            yield from self.spawn('CLOCK', (300, 300))
            clock = self.app.circuit.clocks[0]
            yield wheel(300, 300, 1)
            yield wheel(300, 300, 1)
            self.assertEqual(clock.SpeedText(), '2 Hz')
            yield key(pygame.K_MINUS)
            yield []
            self.assertEqual(clock.SpeedText(), '1 Hz')
            yield key(pygame.K_z, pygame.KMOD_CTRL)
            yield []
            self.assertEqual(self.app.circuit.clocks[0].SpeedText(), '2 Hz')
        self.run_script(script)

    def test_cancelled_wire_leaves_nothing_behind(self):
        def script():
            yield from self.spawn('SWITCH', (200, 250))
            yield from click(*self.button('LINE'))
            yield from click(200, 250)
            self.assertIsNotNone(self.app.pending)
            yield from click(700, 700, 3)
            self.assertIsNone(self.app.pending)
            self.assertFalse(self.app.wireMode)
            self.assertEqual(self.app.circuit.wires, [])
        self.run_script(script)

    def test_mouse_wheel_does_not_flip_switches(self):
        def script():
            yield from self.spawn('SWITCH', (200, 250))
            yield from click(200, 250, 4)
            yield wheel(200, 250, 1)
            self.assertFalse(self.app.circuit.switches[0].on)
        self.run_script(script)

    def line_with_node(self):
        """S0 -> node at (400, 450) -> L0 (the node made with a double click)."""
        yield from self.spawn('SWITCH', (200, 450))
        yield from self.spawn('LIGHT', (600, 450))
        yield from click(*self.button('LINE'))
        yield from click(200, 450)
        yield press(400, 450); yield release(400, 450)
        yield press(400, 450); yield release(400, 450)
        yield from click(600, 450)
        yield from click(700, 700, 3)
        self.assertEqual(len(self.app.circuit.wires), 1)
        self.assertEqual(len(self.app.circuit.nodes), 1)

    def test_right_click_on_a_node_deletes_the_wire(self):
        def script():
            yield from self.line_with_node()
            yield from click(400, 450, 3)
            self.assertEqual((self.app.circuit.wires, self.app.circuit.nodes), ([], []))
        self.run_script(script)

    def test_dragging_a_node_to_the_sidebar_deletes_its_wire(self):
        def script():
            yield from self.line_with_node()
            yield press(400, 450)
            yield move(20, 450, buttons=(1, 0, 0))
            yield release(20, 450)
            yield []
            self.assertEqual((self.app.circuit.wires, self.app.circuit.nodes), ([], []))
        self.run_script(script)

    def test_undo_and_redo(self):
        def script():
            yield from self.spawn('SWITCH', (200, 250))
            yield from self.spawn(0, (400, 300))
            yield from self.wire((200, 250), (360, 285))
            self.assertEqual(len(self.app.circuit.wires), 1)
            yield from click(200, 250)                      # flipping a switch isn't an edit
            self.assertTrue(self.app.circuit.switches[0].on)
            yield key(pygame.K_z, pygame.KMOD_CTRL)
            yield []
            self.assertEqual(self.app.circuit.wires, [])
            self.assertTrue(self.app.circuit.switches[0].on)  # and undo leaves it alone
            yield from click(*self.button('UNDO'))
            self.assertEqual(len(self.app.circuit.parts), 1)
            yield key(pygame.K_y, pygame.KMOD_CTRL)
            yield key(pygame.K_z, pygame.KMOD_CTRL | pygame.KMOD_SHIFT)
            yield []
            self.assertEqual(len(self.app.circuit.wires), 1)
            self.assertFalse(self.app.history.canRedo)
        self.run_script(script)

    def test_truth_table_panel(self):
        def script():
            yield from self.and_circuit()
            yield from click(*self.button('TRUTHTABLE'))
            yield from frames(30)
            panel = self.app.truthPanel
            self.assertTrue(panel.open)
            self.assertIsNone(panel.message)
            self.assertEqual(panel.outputs, ['0', '0', '0', '1'])
            self.assertEqual(panel.highlight, 0)
            self.assertLess(self.app.canvasRight, 1000)
            self.assertGreaterEqual(self.app.gateBar.left, SIDEBAR_WIDTH)
            yield from click(200, 350)                      # S1 on: row 01
            yield from frames(2)
            self.assertEqual(panel.highlight, 1)
            yield from click(600, 300, 3)                   # delete the light: the table follows
            yield from frames(30)
            self.assertIn('at least one switch and one light', panel.message)
            yield from click(*panel.closeRect.center)
            self.assertFalse(panel.open)
            self.assertEqual(self.app.canvasRight, 1000)
        self.run_script(script)

    def test_playing_through_the_truth_table(self):
        def script():
            yield from self.and_circuit()
            yield from click(*self.button('TRUTHTABLE'))
            yield from frames(30)
            panel = self.app.truthPanel
            self.assertEqual(panel.highlight, 0)
            yield from click(*panel.playRect.center)
            self.assertTrue(panel.playing)
            seen = []
            for _ in range(5):              # a row a second, round to the start again
                yield from frames(60)
                seen.append((panel.highlight, self.light()))
            # each row's light matches the table, live
            self.assertEqual(seen, [(1, False), (2, False), (3, True), (0, False), (1, False)])
            yield from click(*panel.playRect.center)    # pause
            self.assertFalse(panel.playing)
            yield from frames(120)
            self.assertEqual(panel.highlight, 1)
            # clicking a row sets the switches to it
            yield from click(*panel.RowRect(3).center)
            yield from frames(5)
            self.assertEqual(panel.highlight, 3)
            self.assertEqual([s.on for s in self.app.circuit.switches], [True, True])
            self.assertIs(self.light(), True)
            self.assertEqual(self.app.cursor, 'HAND')
            # playing stops when the table goes away
            yield from click(*panel.playRect.center)
            yield from click(600, 300, 3)               # delete the light
            yield from frames(30)
            self.assertFalse(panel.playing)
        self.run_script(script)

    def test_truth_table_playing_speed(self):
        def script():
            yield from self.and_circuit()
            yield from click(*self.button('TRUTHTABLE'))
            yield from frames(30)
            panel = self.app.truthPanel
            yield from click(*panel.fasterRect.center)
            yield from click(*panel.fasterRect.center)
            self.assertEqual(panel.SpeedText(), '4x')
            yield from click(*panel.playRect.center)
            yield from frames(16)                       # a quarter second a row
            self.assertEqual(panel.highlight, 1)
            yield from frames(15)
            self.assertEqual(panel.highlight, 2)
            # slowing down while playing: the row showing now gets the new length
            yield wheel(*panel.speedRect.center, -1)
            yield wheel(*panel.speedRect.center, -1)
            self.assertEqual(panel.SpeedText(), '1x')
            yield from frames(50)
            self.assertEqual(panel.highlight, 2)
            yield from frames(20)
            self.assertEqual(panel.highlight, 3)
            for _ in range(5):
                yield from click(*panel.slowerRect.center)
            self.assertEqual(panel.SpeedText(), '0.25x')
            self.assertIn('slowest', self.app.status)
        self.run_script(script)

    def test_timing_panel(self):
        def script():
            yield from self.and_circuit()
            yield from click(*self.button('TIMING'))
            panel = self.app.timingPanel
            self.assertTrue(panel.open)
            yield from click(200, 250)
            yield from click(200, 350)
            yield from frames(5)
            self.assertEqual(panel.labels, ['S0', 'S1', 'L0'])
            self.assertIs(dict(panel.samples[-1][1])['L0'], True)
            yield from click(*panel.pauseRect.center)
            self.assertTrue(panel.paused)
            yield from click(*self.button('TRUTHTABLE'))
            yield from frames(30)
            self.assertLess(self.app.timingPanel.rect.height, 720)   # sharing the side
            self.assertEqual(self.app.truthPanel.rect.top, self.app.timingPanel.rect.bottom)
            for width in (1000, 800):    # the gate bar stays clear of the panels
                yield [pygame.event.Event(pygame.VIDEORESIZE, size=(width, 720), w=width, h=720)]
                yield []
                self.assertLessEqual(self.app.gateBar.right, self.app.canvasRight)
                self.assertGreater(self.app.gateBar.left, SIDEBAR_WIDTH)
                # and the whole truth table fits in its panel
                panel = self.app.truthPanel
                self.assertLessEqual(panel.DesiredWidth(), panel.rect.width)
        self.run_script(script)

    def test_window_never_smaller_than_the_toolbars(self):
        def script():
            yield [pygame.event.Event(pygame.VIDEORESIZE, size=(300, 200), w=300, h=200)]
            yield []
            self.assertEqual(self.app.screen.get_size(), MIN_SIZE)
            rects = list(self.app.buttons.values())
            for i, a in enumerate(rects):
                self.assertLessEqual(a.bottom, MIN_SIZE[1])
                for b in rects[i + 1:]:
                    self.assertFalse(a.colliderect(b))
                self.assertFalse(a.colliderect(self.app.gateBar))
        self.run_script(script)

    def test_pointer_shapes(self):
        def script():
            yield move(*self.button('SAVE'))
            self.assertEqual(self.app.cursor, 'HAND')
            yield move(*self.gate_slot(3))
            self.assertEqual(self.app.cursor, 'HAND')
            yield move(700, 500)
            self.assertEqual(self.app.cursor, 'ARROW')
            yield from self.spawn('SWITCH', (200, 250))
            yield from self.spawn('LIGHT', (600, 250))
            yield from self.spawn(0, (400, 400))
            yield move(200, 250)
            self.assertEqual(self.app.cursor, 'HAND')        # a switch: click it
            yield move(400, 400)
            self.assertEqual(self.app.cursor, 'ARROW')       # a gate: nothing until it moves
            yield press(400, 400)
            self.assertEqual(self.app.cursor, 'ARROW')       # pressed, not moved yet
            yield move(402, 400, buttons=(1, 0, 0))
            self.assertEqual(self.app.cursor, 'ARROW')       # a nudge isn't a drag
            yield move(450, 400, buttons=(1, 0, 0))
            self.assertEqual(self.app.cursor, 'SIZEALL')
            yield move(20, 400, buttons=(1, 0, 0))           # over the sidebar
            self.assertEqual(self.app.cursor, 'NO')
            self.assertTrue(self.app.DropDeletes())
            yield move(450, 400, buttons=(1, 0, 0))
            yield release(450, 400)
            self.assertEqual(len(self.app.circuit.parts), 3)
            yield from self.wire((200, 250), (600, 250))
            yield from click(*self.button('LINE'))
            yield move(700, 500)
            self.assertEqual(self.app.cursor, 'CROSSHAIR')
            yield move(200, 250)
            self.assertEqual(self.app.cursor, 'HAND')        # an output: can start here
            yield move(600, 250)
            self.assertEqual(self.app.cursor, 'NO')          # the light already has its wire
            yield from click(700, 500, 3)
            yield press(700, 500, 2)
            self.assertEqual(self.app.cursor, 'ARROW')       # middle button down, not moved
            yield move(690, 500, buttons=(0, 1, 0), rel=(-10, 0))
            self.assertEqual(self.app.cursor, 'SIZEALL')     # panning
            yield release(690, 500, 2)
            # pressing a sidebar part button puts the new part under the
            # pointer, in the sidebar: no "delete" feedback until it moves
            yield press(*self.button('SWITCH'))
            self.assertEqual(self.app.cursor, 'HAND')
            self.assertFalse(self.app.DropDeletes())
            yield move(300, 500, buttons=(1, 0, 0))
            self.assertEqual(self.app.cursor, 'SIZEALL')
            yield release(300, 500)
        self.run_script(script)

    def test_opening_fits_the_circuit_and_zoom_keeps_the_pointer_still(self):
        def script():
            circuit = saveload.ReadCircuit(os.path.join(SAVED, '4-1Mux.logic'))
            self.app.OpenCircuit(circuit, '4-1Mux.logic')
            yield []
            self.assertLess(self.app.zoom, 1)
            area = self.app.CanvasArea()
            for part in circuit.parts:
                self.assertTrue(area.contains(self.app.ScreenRect(part.rect)), part)
            switch = circuit.switches[1]
            yield from click(*self.app.ToScreen(switch.rect.center))   # clicks land where things show
            self.assertTrue(switch.on)
            where, zoom = self.app.ToScreen(switch.rect.center), self.app.zoom
            pygame.key.set_mods(pygame.KMOD_CTRL)
            try:
                yield wheel(*where, 1)
            finally:
                pygame.key.set_mods(0)
            self.assertGreater(self.app.zoom, zoom)
            self.assertLessEqual(editorModule.Distance(self.app.ToScreen(switch.rect.center), where), 2)
            yield key(pygame.K_0, pygame.KMOD_CTRL)
            yield []
            self.assertEqual(self.app.zoom, 1)
            yield key(pygame.K_HOME)
            yield []
            fitted = self.app.zoom
            self.assertLess(fitted, 1)
            # a fitted view fits again when the window grows...
            yield [pygame.event.Event(pygame.VIDEORESIZE, size=(1100, 900), w=1100, h=900)]
            yield []
            self.assertGreater(self.app.zoom, fitted)
            # ...but not once you've moved it yourself
            corner = self.app.CanvasArea().bottomright
            yield wheel(corner[0] - 5, corner[1] - 5, -1)     # empty canvas: pans
            where = self.app.view
            yield [pygame.event.Event(pygame.VIDEORESIZE, size=(900, 800), w=900, h=800)]
            yield []
            self.assertEqual(self.app.view, where)
        self.run_script(script, size=MIN_SIZE)

    def test_wheel_pans_and_keeps_panning_over_a_gate(self):
        def script():
            yield from self.spawn(0, (400, 300))
            gate = self.app.circuit.parts[0]
            yield wheel(600, 500, -1)                         # empty canvas: pans
            self.assertEqual(self.app.view, (0, -40))
            yield wheel(400, 260, -1)                         # the gate is here now
            self.assertEqual(self.app.view, (0, -80))
            self.assertEqual(gate.inputCount, 2)
        self.run_script(script)

    def test_wide_truth_table_scrolls_sideways(self):
        def script():
            circuit, parts = Build(*(['SWITCH'] * 12 + ['LIGHT']))
            for index, switch in enumerate(parts[:-1]):
                switch.id = 1000 + index          # long names: S1000 ...
            Connect(circuit, parts[0], parts[-1])
            self.app.OpenCircuit(circuit, 'wide')
            yield from click(*self.button('TRUTHTABLE'))
            yield from frames(40)
            panel = self.app.truthPanel
            self.assertIsNone(panel.message)
            self.assertGreater(panel.MaxScrollX(), 0)
            center = panel.View()[0].center
            yield move(*center) + [pygame.event.Event(pygame.MOUSEWHEEL, x=1, y=0, flipped=False,
                                                      precise_x=1.0, precise_y=0.0)]
            self.assertGreater(panel.scrollX, 0)
            yield wheel(*center, -1)
            self.assertGreater(panel.scroll, 0)
            self.assertIn('across', panel.ScrollBars())
        self.run_script(script, size=MIN_SIZE)

    def test_long_status_text_is_shortened(self):
        pygame.font.init()
        font = pygame.font.Font(None, 20)
        text = editorModule.Shorten(font, 'word ' * 100, 200)
        self.assertLessEqual(font.size(text)[0], 200)
        self.assertTrue(text.endswith('...'))
        self.assertEqual(editorModule.Shorten(font, 'short', 200), 'short')

    def test_panning_moves_the_view_not_the_circuit(self):
        def script():
            yield from self.spawn('SWITCH', (200, 250))
            where = self.app.circuit.switches[0].rect.center
            yield press(500, 500, 2)
            yield move(400, 450, rel=(-100, -50), buttons=(0, 1, 0))
            yield release(400, 450, 2)
            yield []
            self.assertEqual(self.app.view, (-100, -50))
            self.assertEqual(self.app.circuit.switches[0].rect.center, where)
            yield from click(100, 200)                      # where the switch now shows
            self.assertTrue(self.app.circuit.switches[0].on)
        self.run_script(script)

    def test_idle_editor_does_not_redraw_every_frame(self):
        def script():
            yield from frames(5)
            before = self.app.draws
            yield from frames(30)
            self.assertLess(self.app.draws - before, 3)
        self.run_script(script)

    def test_browser_save_load_and_restore(self):
        window = FakeWindow()
        window.eval('')
        webio._window = window
        editorModule.WEB, editorModule.webio = True, webio
        try:
            def script():
                yield from self.spawn('SWITCH', (200, 250))
                stored = webio.Stored()
                self.assertIsNotNone(stored)                # kept after every edit
                self.assertEqual(len(saveload.BytesToCircuit(stored).parts), 1)
                yield from click(*self.button('SAVE'))
                self.assertEqual(window.downloads[0][0], 'circuit.logic')
                yield from click(*self.button('LOAD'))
                self.assertEqual(window.pickerOpened, 1)
                with open(os.path.join(SAVED, 'FullAdder.logic'), 'rb') as f:
                    window.UserPicks('FullAdder.logic', f.read())
                yield from frames(2)
                self.assertEqual(len(self.app.circuit.switches), 3)
                self.assertIn('FullAdder.logic', self.app.status)
            self.run_script(script)
            # next visit: the circuit comes back
            def again():
                yield from frames(2)
                self.assertEqual(len(self.app.circuit.switches), 3)
            self.run_script(again)
        finally:
            editorModule.WEB = False
            webio._window = None


if __name__ == '__main__':
    unittest.main()
