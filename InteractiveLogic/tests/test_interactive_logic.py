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

os.environ['SDL_VIDEODRIVER'] = 'dummy'
os.environ['SDL_AUDIODRIVER'] = 'dummy'
os.environ['PYGAME_HIDE_SUPPORT_PROMPT'] = '1'
HERE = os.path.dirname(os.path.abspath(__file__))
APP = os.path.dirname(HERE)
sys.path.insert(0, APP)

import pygame
import gates
import generator
import saveload
import InteractiveLogic as app

SAVED = os.path.join(APP, 'Saved Circuits')


# ---------- tiny circuit builder for logic tests (no pygame needed) ----------

def comp(name, cid, value=False):
    return [None, None, name, [], value, cid]

def wire(src, dst, lid=0):
    line = [[1, src, None], [2, dst, None], 'LINE', lid, False, []]
    dst[3].append(line)
    return line


class GateLogic(unittest.TestCase):
    def truth(self, name, *values):
        g = comp(name, 0)
        for i, v in enumerate(values):
            wire(comp('SWITCH', i, v), g, i)
        return gates.BuildTree(g)

    def test_two_input_gates(self):
        table = {
            'AND':  [0, 0, 0, 1],
            'OR':   [0, 1, 1, 1],
            'NAND': [1, 1, 1, 0],
            'NOR':  [1, 0, 0, 0],
            'XOR':  [0, 1, 1, 0],
            'XNOR': [1, 0, 0, 1],
        }
        for name, expected in table.items():
            got = [int(self.truth(name, a, b)) for a in (0, 1) for b in (0, 1)]
            self.assertEqual(got, expected, name)

    def test_not_gate(self):
        self.assertTrue(self.truth('NOT', False))
        self.assertFalse(self.truth('NOT', True))

    def test_unconnected_inputs_read_as_off(self):
        self.assertFalse(self.truth('AND', True))   # second input missing
        self.assertTrue(self.truth('NOT'))

    def test_live_step_matches_settled_value(self):
        # one Evaluate per level must reach the same answer as BuildTree
        s = comp('SWITCH', 0, True)
        n1, n2, light = comp('NOT', 0), comp('NOT', 1), comp('LIGHT', 0)
        lines = [wire(s, n1, 0), wire(n1, n2, 1), wire(n2, light, 2)]
        everything = [n1, n2] + lines + [s, light]
        for _ in range(4):
            for c in everything:
                c[4] = gates.Evaluate(c)
        self.assertEqual(light[4], gates.BuildTree(light))
        self.assertTrue(light[4])

    def test_loop_with_fanout_is_detected_not_infinite(self):
        # The original detector recursed forever on this circuit
        s, g0, g1, g2, light = comp('SWITCH', 0), comp('NOT', 0), comp('OR', 1), comp('OR', 2), comp('LIGHT', 0)
        wire(s, g0, 0); wire(g0, g1, 1); wire(g0, g1, 2)
        wire(g2, g1, 3); wire(g1, g2, 4); wire(g1, light, 5)
        self.assertIsNone(gates.BuildTree(light))

    def test_fanout_without_loop_is_not_a_loop(self):
        s, g0, g1, light = comp('SWITCH', 0, True), comp('NOT', 0), comp('XOR', 1), comp('LIGHT', 0)
        wire(s, g0, 0); wire(g0, g1, 1); wire(g0, g1, 2); wire(g1, light, 3)
        self.assertEqual(gates.BuildTree(light), False)

    def test_self_loop_is_detected(self):
        g, light = comp('OR', 0), comp('LIGHT', 0)
        wire(g, g, 0); wire(g, light, 1)
        self.assertIsNone(gates.BuildTree(light))


class TruthTables(unittest.TestCase):
    def setUp(self):
        self.started = []
        self.real_start = generator.StartWindow
        generator.StartWindow = lambda target, *args: self.started.append((target.__name__, args)) or 'process'

    def tearDown(self):
        generator.StartWindow = self.real_start

    def test_switches_restored_after_loop(self):
        s, g, light = comp('SWITCH', 0, True), comp('OR', 0), comp('LIGHT', 0)
        wire(s, g, 0); wire(g, g, 1); wire(g, light, 2)
        generator.GenerateTruthTable([light], [s], [])
        self.assertEqual(self.started[0][0], 'LoadErrorWindow')
        self.assertTrue(s[4], 'switch should be put back the way it was')

    def test_full_adder_from_saved_file(self):
        data = load_saved('FullAdder.logic')
        gatesData, linesData, switches, lights = data[0], data[1], data[2], data[3]
        generator.GenerateTruthTable(lights, switches, linesData)
        name, (inputs, outputs, ids) = self.started[0]
        self.assertEqual(name, 'LoadTruthWindow')
        columns = list(zip(*outputs))
        sums = [sum(map(int, row)) for row in inputs]
        parity = tuple(n % 2 for n in sums)
        majority = tuple(int(n >= 2) for n in sums)
        self.assertEqual(sorted(columns), sorted([parity, majority]))

    def test_too_many_switches(self):
        switches = [comp('SWITCH', i) for i in range(generator.MAX_TRUTH_TABLE_SWITCHES + 1)]
        generator.GenerateTruthTable([comp('LIGHT', 0)], switches, [])
        self.assertEqual(self.started[0][0], 'LoadErrorWindow')


# ---------- save files ----------

def load_saved(filename, path=None):
    pygame.init()
    pics = [pygame.Surface((100, 50)) for _ in range(7)]
    s = pygame.Surface((10, 10))
    real = saveload.AskFilename
    saveload.AskFilename = lambda save: path or os.path.join(SAVED, filename)
    try:
        return saveload.LoadGame(s, s, s, s, s, pics, s)
    finally:
        saveload.AskFilename = real


class SaveFiles(unittest.TestCase):
    def test_old_python2_saves_load(self):
        for name in os.listdir(SAVED):
            data = load_saved(name)
            gatesData, linesData = data[0], data[1]
            for line in linesData:
                self.assertIsNotNone(line[0][1], name)
                self.assertIn(line, line[1][1][3], name)

    def test_save_then_load_round_trip(self):
        data = load_saved('4-1Mux.logic')
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'copy.logic')
            real = saveload.AskFilename
            saveload.AskFilename = lambda save: path
            try:
                saveload.SaveGame(*data)
            finally:
                saveload.AskFilename = real
            again = load_saved(None, path)
        self.assertEqual([len(x) for x in again], [len(x) for x in data])

    def test_malicious_save_file_is_refused(self):
        class Evil:
            def __reduce__(self):
                return (os.system, ('echo hacked',))
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'evil.logic')
            with open(path, 'wb') as f:
                pickle.dump([[], [], [Evil()], [], [], []], f)
            with self.assertRaises(pickle.UnpicklingError):
                load_saved(None, path)


# ---------- the real main loop, driven by scripted mouse events ----------

M, D, U = pygame.MOUSEMOTION, pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP

def move(x, y, held=False):
    return [pygame.event.Event(M, pos=(x, y), rel=(0, 0), buttons=(1, 0, 0) if held else (0, 0, 0))]

def press(x, y, button=1):
    return [pygame.event.Event(M, pos=(x, y), rel=(0, 0), buttons=(0, 0, 0)),
            pygame.event.Event(D, pos=(x, y), button=button)]

def release(x, y, button=1):
    return [pygame.event.Event(U, pos=(x, y), button=button)]

# Positions with the default 1000x800 window
SWITCH_BUTTON, LIGHT_BUTTON, LINE_BUTTON = (25, 340), (25, 460), (25, 280)
TIMING_BUTTON, TRUTH_BUTTON = (25, 600), (25, 540)
def gate_slot(i):
    return (153 + 99 * i + 50, 40)


class Driver:
    """Feeds the main loop one list of events per frame from a script."""
    def __init__(self, script):
        self.script = script()

    def get(self, *args, **kwargs):
        try:
            return next(self.script) or []
        except StopIteration:
            return [pygame.event.Event(pygame.QUIT)]


def run_app(script):
    real_get, real_wait = pygame.event.get, pygame.time.wait
    pygame.event.get = Driver(script).get
    pygame.time.wait = lambda ms: None
    try:
        app.Main()
    except SystemExit:
        pass
    finally:
        pygame.event.get, pygame.time.wait = real_get, real_wait


def frames(n):
    for _ in range(n):
        yield []

def click(x, y):
    yield press(x, y)
    yield release(x, y)
    yield []

def spawn_and_drag(button, to):
    yield press(*button)
    yield []
    yield []
    yield move(*to, held=True)
    yield release(*to)
    yield []

def draw_line(points):
    """Click the line tool, then each anchor in turn (a node in between
    needs a quick double click on empty space)."""
    yield from click(*LINE_BUTTON)
    for p in points:
        yield press(*p)
        yield []
        yield release(*p)
        yield []


class MainWindow(unittest.TestCase):
    def build_and_circuit(self):
        """S0 -> AND top, S1 -> AND bottom, AND -> L0. AND centred at (400, 300)."""
        yield from spawn_and_drag(SWITCH_BUTTON, (200, 250))
        yield from spawn_and_drag(SWITCH_BUTTON, (200, 350))
        yield from spawn_and_drag(LIGHT_BUTTON, (600, 300))
        yield press(*gate_slot(0)); yield []
        yield move(400, 300, held=True); yield release(400, 300); yield []
        yield from draw_line([(200, 250), (360, 285)])
        yield from draw_line([(200, 350), (360, 315)])
        yield from draw_line([(440, 300), (600, 300)])
        yield press(700, 700, 3); yield release(700, 700, 3); yield []   # leave line mode

    def test_and_gate_lights_up(self):
        def script():
            yield from self.build_and_circuit()
            self.assertEqual(len(app.loadedLines), 3)
            yield from frames(5)
            self.assertFalse(app.loadedLights[0][4])
            yield from click(200, 250)
            yield from click(200, 350)
            yield from frames(5)
            self.assertTrue(app.loadedSwitches[0][4] and app.loadedSwitches[1][4])
            self.assertTrue(app.loadedLights[0][4])
            yield from click(200, 350)
            yield from frames(5)
            self.assertFalse(app.loadedLights[0][4])
            self.done = True
        self.done = False
        run_app(script)
        self.assertTrue(self.done)

    def test_cancelled_line_leaves_nothing_behind(self):
        def script():
            yield from spawn_and_drag(SWITCH_BUTTON, (200, 250))
            yield from draw_line([(200, 250)])
            self.assertEqual(len(app.loadedLines), 1)
            yield press(700, 700, 3); yield release(700, 700, 3); yield []
            self.assertEqual(app.loadedLines, [])
            self.assertFalse(app.drawingLine)
            self.done = True
        self.done = False
        run_app(script)
        self.assertTrue(self.done)

    def test_mouse_wheel_does_not_flip_switches(self):
        def script():
            yield from spawn_and_drag(SWITCH_BUTTON, (200, 250))
            yield press(200, 250, 4); yield release(200, 250, 4); yield []
            self.assertFalse(app.loadedSwitches[0][4])
            self.done = True
        self.done = False
        run_app(script)
        self.assertTrue(self.done)

    def line_with_node(self):
        """S0 -> node at (400, 450) -> L0."""
        yield from spawn_and_drag(SWITCH_BUTTON, (200, 450))
        yield from spawn_and_drag(LIGHT_BUTTON, (600, 450))
        yield from click(*LINE_BUTTON)
        yield press(200, 450); yield []; yield release(200, 450); yield []
        yield press(400, 450); yield release(400, 450)                 # double click
        yield press(400, 450); yield []; yield release(400, 450); yield []
        yield press(600, 450); yield []; yield release(600, 450); yield []
        yield press(700, 700, 3); yield release(700, 700, 3); yield []
        self.assertEqual(len(app.loadedLines), 1)
        self.assertEqual(len(app.loadedNodes), 1)
        self.assertIsNotNone(app.loadedLines[0][1][1])

    def test_right_click_on_a_node_deletes_the_line_once(self):
        def script():
            yield from self.line_with_node()
            yield press(400, 450, 3); yield []; yield release(400, 450, 3); yield []
            self.assertEqual(app.loadedLines, [])
            self.assertEqual(app.loadedNodes, [])
            self.assertEqual(app.loadedLights[0][3], [])
            self.done = True
        self.done = False
        run_app(script)
        self.assertTrue(self.done)

    def test_dragging_a_node_to_the_sidebar_deletes_its_line(self):
        def script():
            yield from self.line_with_node()
            yield press(400, 450); yield []
            yield move(20, 450, held=True); yield release(20, 450); yield []
            self.assertEqual(app.loadedLines, [])
            self.assertEqual(app.loadedNodes, [])
            self.done = True
        self.done = False
        run_app(script)
        self.assertTrue(self.done)

    def test_pop_out_windows_start_and_survive(self):
        def wait_alive(process):
            # a spawned pygame process takes a moment to start
            for _ in range(100):
                yield []
                time.sleep(0.05)
                if not process.is_alive():
                    return

        def script():
            yield from self.build_and_circuit()
            yield from click(*TIMING_BUTTON)
            process = app.timingProcess
            self.assertIsNotNone(process)
            yield from wait_alive(process)
            yield from click(200, 250)
            yield from click(200, 350)
            for _ in range(20):
                yield []
                time.sleep(0.05)
            self.assertTrue(process.is_alive(), 'timing window exited with %s' % process.exitcode)

            yield from click(*TRUTH_BUTTON)
            self.assertIsNone(app.timingProcess)
            truth = app.childProcesses[-1]
            yield from wait_alive(truth)
            self.assertTrue(truth.is_alive(), 'truth table window exited with %s' % truth.exitcode)
            truth.terminate()
            truth.join(5)
            self.done = True
        self.done = False
        run_app(script)
        self.assertTrue(self.done)


if __name__ == '__main__':
    unittest.main()
