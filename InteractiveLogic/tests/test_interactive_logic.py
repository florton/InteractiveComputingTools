"""Tests for Interactive Logic. Run from the InteractiveLogic folder:

    python -m unittest discover tests

They run headless (no windows appear), including the pop-out window processes.
"""
import os
import sys
import time
import pickle
import tempfile
import unittest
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
import windows
import editor as editorModule
from logic import X
from circuit import Circuit, Gate, Switch, Light, Clock, Node, Wire, MakePart, ToSaveData, FromSaveData, MAX_GATE_INPUTS
from simulator import Simulator, GATE_DELAY, MAX_CATCH_UP
from editor import Editor, MIN_SIZE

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

    def test_unknown_values(self):
        self.assertIs(logic.GateOutput('AND', [False, X]), False)   # a 0 settles an AND
        self.assertIs(logic.GateOutput('AND', [True, X]), X)
        self.assertIs(logic.GateOutput('OR', [True, X]), True)      # a 1 settles an OR
        self.assertIs(logic.GateOutput('OR', [False, X]), X)
        self.assertIs(logic.GateOutput('NOT', [X]), X)
        self.assertIs(logic.GateOutput('XOR', [True, X]), X)

    def test_wires_on_one_pin(self):
        self.assertIs(logic.Resolve([]), False)              # unconnected reads as 0
        self.assertIs(logic.Resolve([True, True]), True)     # agreeing wires are fine
        self.assertIs(logic.Resolve([True, False]), X)       # short circuit
        self.assertTrue(logic.IsConflict([True, False]))
        self.assertFalse(logic.IsConflict([True, True]))

    def test_loop_with_fanout_is_detected(self):
        # the original loop detector recursed forever on this circuit
        circuit, (s, g0, g1, g2, light) = Build('SWITCH', 'NOT', 'OR', 'OR', 'LIGHT')
        Connect(circuit, s, g0)
        Connect(circuit, g0, g1, 0)
        Connect(circuit, g0, g1, 1)
        Connect(circuit, g2, g1, 1)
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
    def test_gates_grow_inputs_up_to_the_limit(self):
        circuit, (a, b, c, d, e, gate) = Build('SWITCH', 'SWITCH', 'SWITCH', 'SWITCH', 'SWITCH', 'AND')
        for source in (a, b, c, d):
            Connect(circuit, source, gate, 0)
        self.assertEqual(gate.inputCount, MAX_GATE_INPUTS)
        self.assertEqual(sorted(w.pin for w in circuit.wires), [0, 1, 2, 3])
        Connect(circuit, e, gate, 0)            # no room left: shares a pin
        self.assertEqual(gate.inputCount, MAX_GATE_INPUTS)
        self.assertEqual(len(circuit.WiresInto(gate, 0)), 2)

    def test_not_gates_and_lights_never_grow(self):
        circuit, (a, b, g, light) = Build('SWITCH', 'SWITCH', 'NOT', 'LIGHT')
        Connect(circuit, a, g)
        Connect(circuit, b, g)
        Connect(circuit, a, light)
        Connect(circuit, b, light)
        self.assertEqual((g.inputCount, light.inputCount), (1, 1))
        self.assertEqual(len(circuit.WiresInto(light, 0)), 2)

    def test_removing_a_wire_shrinks_the_gate(self):
        circuit, (a, b, c, gate) = Build('SWITCH', 'SWITCH', 'SWITCH', 'OR')
        wires = [Connect(circuit, source, gate) for source in (a, b, c)]
        self.assertEqual(gate.inputCount, 3)
        circuit.RemoveWire(wires[1])
        self.assertEqual(gate.inputCount, 2)
        self.assertEqual(sorted(w.pin for w in circuit.wires), [0, 1])
        circuit.Remove(a)
        self.assertEqual(gate.inputCount, 2)    # never below its normal two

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

    def test_round_trip_keeps_everything(self):
        circuit = saveload.ReadCircuit(os.path.join(SAVED, '4-1Mux.logic'))
        circuit.switches[0].on = True
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'copy.logic')
            saveload.WriteCircuit(circuit, path)
            again = saveload.ReadCircuit(path)
        self.assertEqual(again.StructureKey(), circuit.StructureKey())
        self.assertTrue(again.switches[0].on)

    def test_malicious_save_file_is_refused(self):
        class Evil:
            def __reduce__(self):
                return (os.system, ('echo hacked',))
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'evil.logic')
            with open(path, 'wb') as f:
                pickle.dump([[], [], [Evil()], [], [], []], f)
            with self.assertRaises(pickle.UnpicklingError):
                saveload.ReadCircuit(path)


# ---------- simulation ----------

def RunFrames(sim, start, end, fps):
    t = start
    while t < end:
        t = min(end, t + 1 / fps)
        sim.RunUntil(t)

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
        self.assertIs(sim.value[light], True)
        lightChanges = [t for t, values, _ in sim.TakeSamples() if dict(values)['L0'] is True]
        self.assertAlmostEqual(lightChanges[0], 2.0 + 2 * GATE_DELAY)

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
        self.assertEqual(Trace(60), fast)
        self.assertEqual(Trace(7), fast)
        self.assertEqual(Trace(0.5), fast)
        clock = [(t, dict(values)['C0']) for t, values in fast]
        rises = [t for (t, on), (_, before) in zip(clock[1:], clock) if on and not before]
        self.assertEqual(rises[:3], [100.25, 100.75, 101.25])
        light = [(t, dict(values)['L0']) for t, values in fast]
        lightRises = [t for (t, on), (_, before) in zip(light[1:], light) if on and not before]
        self.assertEqual(lightRises[:3], [round(t + GATE_DELAY, 9) for t in rises[:3]])

    def test_short_circuit_is_unknown(self):
        circuit, (a, b, light) = Build('SWITCH', 'SWITCH', 'LIGHT')
        Connect(circuit, a, light)
        Connect(circuit, b, light)
        sim = Simulator(circuit, 0.0)
        sim.RunUntil(0.1)
        self.assertIs(sim.value[light], False)      # both off: they agree
        sim.SetSwitch(a, True, 0.2)
        sim.RunUntil(0.3)
        self.assertIs(sim.value[light], X)
        self.assertTrue(sim.IsShorted(light, 0))
        sim.SetSwitch(b, True, 0.4)
        sim.RunUntil(0.5)
        self.assertIs(sim.value[light], True)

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


# ---------- truth tables on several cores ----------

class TruthTables(unittest.TestCase):
    def test_parallel_matches_inline(self):
        circuit, parts = Build(*(['SWITCH'] * 10 + ['XOR'] * 5 + ['LIGHT']))
        switches, xors, light = parts[:10], parts[10:15], parts[15]
        for index, gate in enumerate(xors):
            Connect(circuit, switches[2 * index], gate, 0)
            Connect(circuit, switches[2 * index + 1], gate, 1)
        final = MakePart('OR', 99, (0, 0))
        circuit.Add(final)
        for gate in xors:
            Connect(circuit, gate, final)
        Connect(circuit, final, light)
        netlist = circuit.Netlist()
        inline = windows.TruthTableJob(netlist, None)
        self.assertFalse(inline.parallel)
        with ProcessPoolExecutor(max_workers=2, mp_context=windows.mpContext) as pool:
            parallel = windows.TruthTableJob(netlist, lambda: pool, inlineWork=0)
            self.assertTrue(parallel.parallel)
            self.assertEqual(parallel.Rows(), inline.Rows())


# ---------- the real editor, driven by scripted events ----------

M, D, U = pygame.MOUSEMOTION, pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP

def move(x, y, buttons=(0, 0, 0), rel=(0, 0)):
    return [pygame.event.Event(M, pos=(x, y), rel=rel, buttons=buttons)]

def press(x, y, button=1):
    return [pygame.event.Event(M, pos=(x, y), rel=(0, 0), buttons=(0, 0, 0)),
            pygame.event.Event(D, pos=(x, y), button=button)]

def release(x, y, button=1):
    return [pygame.event.Event(U, pos=(x, y), button=button)]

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

    def test_third_wire_adds_an_input(self):
        def script():
            yield from self.and_circuit()
            yield from self.spawn('SWITCH', (200, 450))
            yield from self.wire((200, 450), (360, 285))
            gate = self.app.circuit.OfKind('AND')[0]
            self.assertEqual(gate.inputCount, 3)
            for switch in self.app.circuit.switches[:2]:
                yield from click(*switch.rect.center)
            yield from frames(5)
            self.assertIs(self.light(), False)       # third input still off
            yield from click(200, 450)
            yield from frames(5)
            self.assertIs(self.light(), True)
        self.run_script(script)

    def test_two_wires_into_a_light_short_circuit(self):
        def script():
            yield from self.spawn('SWITCH', (200, 250))
            yield from self.spawn('SWITCH', (200, 350))
            yield from self.spawn('LIGHT', (600, 300))
            yield from self.wire((200, 250), (600, 300))
            yield from self.wire((200, 350), (600, 300))
            yield from click(200, 250)
            yield from frames(3)
            self.assertIs(self.light(), X)
            self.assertTrue(self.app.sim.IsShorted(self.app.circuit.lights[0], 0))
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
            yield from frames(3)
            self.assertIs(self.app.sim.value[self.app.circuit.OfKind('AND')[0]], False)
            self.assertFalse(self.app.history.canRedo)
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
            self.assertFalse(self.app.history.canRedo)
        self.run_script(script)

    def test_idle_editor_does_not_redraw_every_frame(self):
        def script():
            yield from frames(5)
            before = self.app.draws
            yield from frames(30)
            self.assertLess(self.app.draws - before, 3)
        self.run_script(script)

    def test_pop_out_windows_start_and_survive(self):
        def wait_alive(process):
            for _ in range(100):
                yield []
                time.sleep(0.05)
                if not process.is_alive():
                    return

        def script():
            yield from self.and_circuit()
            yield from click(*self.button('TIMING'))
            process = self.app.timing[0]
            yield from wait_alive(process)
            yield from click(200, 250)
            for _ in range(20):
                yield []
                time.sleep(0.05)
            self.assertTrue(process.is_alive(), 'timing window exited with %s' % process.exitcode)

            yield from click(*self.button('TRUTHTABLE'))
            truth = self.app.truthWindows[-1]
            yield from wait_alive(truth)
            self.assertTrue(truth.is_alive(), 'truth table window exited with %s' % truth.exitcode)
        self.run_script(script)


if __name__ == '__main__':
    unittest.main()
