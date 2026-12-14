"""The main window: drawing, editing and running circuits."""
import os
os.environ.setdefault('PYGAME_HIDE_SUPPORT_PROMPT', '1')
import math
import time
from concurrent.futures import ProcessPoolExecutor
import pygame
from circuit import (Circuit, Switch, Light, Clock, Node, Wire, MakePart, PinOffset, GATE_TYPES, PART_SIZES,
                     ToSaveData, FromSaveData)
from simulator import Simulator
from logic import X, FindLoop
from windows import (mpContext, ASSETS, OpenTimingDiagram, ShowTruthTable, TruthTableJob,
                     MAX_TRUTH_TABLE_SWITCHES)
import saveload

WHITE = 255, 255, 255
BLACK = 0, 0, 0
RED = 255, 0, 0
LIGHT_RED = 255, 180, 180
UNKNOWN = 255, 150, 0      # orange: X, an unknown value or a short circuit
GREY = 150, 150, 150
STATUS_COLOR = 60, 60, 60

SIDEBAR_WIDTH = 60
BUTTON_SIZE = 50
BUTTON_STEP = 58
GROUP_GAP = 15
# None marks a gap between groups of buttons
SIDEBAR = ['SAVE', 'LOAD', None, 'UNDO', 'REDO', None, 'LINE', 'SWITCH', 'CLOCK', 'LIGHT', None, 'TRUTHTABLE', 'TIMING']
BUTTON_IMAGES = {'SAVE': 'SAVEBUTTON', 'LOAD': 'LOADBUTTON', 'LINE': 'LINE', 'SWITCH': 'SWITCHBUTTON',
                 'CLOCK': 'CLOCKBUTTON', 'LIGHT': 'LIGHTBUTTON', 'TRUTHTABLE': 'TRUTHTABLEBUTTON',
                 'TIMING': 'TIMINGBUTTON'}
SPAWN_BUTTONS = {'SWITCH', 'CLOCK', 'LIGHT'}
STATUS_HEIGHT = 30
SIDEBAR_HEIGHT = 10 + BUTTON_STEP * sum(name is not None for name in SIDEBAR) + GROUP_GAP * SIDEBAR.count(None)
GATE_BAR_WIDTH = 694
MIN_SIZE = (SIDEBAR_WIDTH + GATE_BAR_WIDTH + 40, SIDEBAR_HEIGHT + STATUS_HEIGHT)

FPS = 60
DOUBLE_CLICK_SECONDS = 0.3
CLICK_DISTANCE = 10
STATUS_SECONDS = 5
HISTORY_LIMIT = 200
PAN_STEP = 40


def Distance(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])

def Add(a, b):
    return (a[0] + b[0], a[1] + b[1])

def Subtract(a, b):
    return (a[0] - b[0], a[1] - b[1])

def IsInk(image, x, y):
    if not (0 <= x < image.get_width() and 0 <= y < image.get_height()):
        return False
    r, g, b, a = image.get_at((x, y))
    return a > 100 and r + g + b < 300

def WithInputStubs(image, inputCount):
    """A copy of a 2-input gate picture with `inputCount` input stubs.
    The stubs are the lines that start at the picture's left edge: rub them
    out up to the gate's body, then draw new ones."""
    image = image.copy()
    width, height = image.get_size()
    def BodyEdge(y):
        # where the gate's outline is, just above and below row y
        edges = [x for x in range(width // 2) for dy in (-5, 5) if IsInk(image, x, y + dy)]
        return min(edges) if edges else width // 3
    stubRows = [y for y in range(height) if IsInk(image, 0, y)]
    for y in stubRows:
        edge = BodyEdge(y)
        for x in range(edge):
            image.set_at((x, y), (0, 0, 0, 0))
    thickness = max(1, len(stubRows) // 2)
    for pin in range(inputCount):
        y = PinOffset(pin, inputCount, height)
        edge = next((x for x in range(width // 2) if IsInk(image, x, y)), width // 3)
        pygame.draw.line(image, BLACK, (0, y), (edge, y), thickness)
    return image

def SetCursor(cursor):
    # the cursor is only a hint; some displays can't change it
    try:
        pygame.mouse.set_cursor(cursor)
    except pygame.error:
        pass


class History:
    """Undo/redo: a snapshot of the circuit after every edit."""
    def __init__(self, circuit, limit=HISTORY_LIMIT):
        self.limit = limit
        self.entries = [(circuit.StructureKey(), ToSaveData(circuit))]
        self.index = 0

    def Commit(self, circuit):
        """Record the circuit if it changed. Returns True if it did."""
        key = circuit.StructureKey()
        if key == self.entries[self.index][0]:
            return False
        del self.entries[self.index + 1:]
        self.entries.append((key, ToSaveData(circuit)))
        if len(self.entries) > self.limit:
            del self.entries[0]
        self.index = len(self.entries) - 1
        return True

    @property
    def canUndo(self):
        return self.index > 0

    @property
    def canRedo(self):
        return self.index < len(self.entries) - 1

    def Undo(self):
        if not self.canUndo:
            return None
        self.index -= 1
        return self.entries[self.index][1]

    def Redo(self):
        if not self.canRedo:
            return None
        self.index += 1
        return self.entries[self.index][1]


class PendingWire:
    """A wire being drawn. One end is fixed (an output, an input pin, or a
    branch off an existing wire's node); the other follows the mouse."""
    def __init__(self, source=None, sink=None, pin=None, prefix=()):
        self.source = source
        self.sink = sink
        self.pin = pin
        self.prefix = list(prefix)   # nodes it shares with the wire it branches from
        self.nodes = []              # bend points added while drawing, in click order

    def FixedPoints(self):
        if self.source:
            start = [self.source.OutputPos()] + [node.rect.center for node in self.prefix]
        else:
            start = [self.sink.InputPos(self.pin)]
        return start + [node.rect.center for node in self.nodes]


class Editor:
    def __init__(self, now=time.monotonic, size=None):
        self.now = now
        pygame.init()
        pygame.display.set_caption('Interactive Logic')
        self.screen = pygame.display.set_mode(size or self.DefaultSize(), pygame.RESIZABLE)
        self.font = pygame.font.Font(os.path.join(ASSETS, 'freesansbold.ttf'), 20)
        self.statusFont = pygame.font.Font(os.path.join(ASSETS, 'freesansbold.ttf'), 16)
        self.LoadImages()

        self.circuit = Circuit()
        self.sim = Simulator(self.circuit, now())
        self.history = History(self.circuit)
        self.view = (0, 0)            # canvas offset: screen position = canvas position + view

        self.wireMode = False
        self.pending = None           # PendingWire
        self.drag = None              # (part or node, offset from its corner)
        self.press = None             # (screen position, ('button', name) / ('item', item) / None)
        self.panning = False
        self.erasing = False
        self.lastClick = (-math.inf, (0, 0))
        self.mouse = (0, 0)
        self.status = ''
        self.statusUntil = 0

        self.truthWindows = []
        self.timing = None            # (process, pipe)
        self.truthJob = None          # (TruthTableJob, switch labels, light labels)
        self.pool = None
        self.labels = {}
        self.running = True
        self.fps = FPS
        self.draws = 0
        self.dirty = True
        self.lastDraw = 0
        self.lastChanges = None
        self.Layout()

    @staticmethod
    def DefaultSize():
        try:
            width, height = pygame.display.get_desktop_sizes()[0]
        except (pygame.error, IndexError):
            width, height = 1280, 900
        return (max(MIN_SIZE[0], min(1200, width - 80)), max(MIN_SIZE[1], min(850, height - 120)))

    def LoadImages(self):
        def Load(name):
            return pygame.image.load(os.path.join(ASSETS, name + '.png')).convert_alpha()
        self.gateImages = {kind: Load(kind) for kind in GATE_TYPES}
        self.images = {name: Load(name) for name in
                       ['SWITCHON', 'SWITCHOFF', 'LIGHTON', 'LIGHTOFF', 'CLOCK', 'NODE', 'GATES']}
        self.buttonImages = {name: Load(file) for name, file in BUTTON_IMAGES.items()}
        for enabled in (True, False):
            undo = self.ArrowButton(BLACK if enabled else (190, 190, 190))
            self.buttonImages[('UNDO', enabled)] = undo
            self.buttonImages[('REDO', enabled)] = pygame.transform.flip(undo, True, False)

    def GateImage(self, kind, inputCount):
        """The gate picture, redrawn with more input stubs for 3-4 inputs."""
        key = (kind, inputCount)
        if kind == 'NOT' or inputCount == 2:
            return self.gateImages[kind]
        if key not in self.gateImages:
            self.gateImages[key] = WithInputStubs(self.gateImages[kind], inputCount)
        return self.gateImages[key]

    @staticmethod
    def ArrowButton(color):
        """A button with a curved arrow pointing back (undo); flipped for redo."""
        image = pygame.Surface((BUTTON_SIZE, BUTTON_SIZE), pygame.SRCALPHA)
        pygame.draw.rect(image, WHITE, (1, 1, 48, 48), border_radius=8)
        pygame.draw.rect(image, color, (1, 1, 48, 48), 3, border_radius=8)
        pygame.draw.arc(image, color, (12, 13, 26, 26), 0, math.pi, 4)
        pygame.draw.line(image, color, (37, 26), (37, 34), 4)
        pygame.draw.polygon(image, color, [(5, 24), (20, 24), (12.5, 34)])
        return image

    def Layout(self):
        width, height = self.screen.get_size()
        self.gateBar = self.images['GATES'].get_rect(midtop=(SIDEBAR_WIDTH + (width - SIDEBAR_WIDTH) // 2, 0))
        self.buttons = {}
        y = 10
        for name in SIDEBAR:
            if name is None:
                y += GROUP_GAP
            else:
                self.buttons[name] = pygame.Rect(5, y, BUTTON_SIZE, BUTTON_SIZE)
                y += BUTTON_STEP

    # ---------- coordinates ----------

    def ToCanvas(self, pos):
        return Subtract(pos, self.view)

    def ToScreen(self, pos):
        return Add(pos, self.view)

    def ButtonAt(self, pos):
        for name, rect in self.buttons.items():
            if rect.collidepoint(pos):
                return name
        return None

    def InToolbar(self, pos):
        return pos[0] < SIDEBAR_WIDTH or self.gateBar.collidepoint(pos)

    # ---------- main loop ----------

    def Run(self):
        clock = pygame.time.Clock()
        while self.running:
            for event in pygame.event.get():
                self.HandleEvent(event)
            if not self.running:
                break
            self.sim.RunUntil(self.now())
            self.SendSamples()
            self.CheckTruthJob()
            self.ForgetClosedWindows()
            self.DrawIfNeeded()
            clock.tick(self.fps)
        self.Shutdown()

    def Shutdown(self):
        for process in self.truthWindows:
            process.terminate()
        self.CloseTiming()
        if self.pool:
            self.pool.shutdown(wait=False, cancel_futures=True)
        pygame.quit()

    def SetStatus(self, text, seconds=STATUS_SECONDS):
        self.status = text
        self.statusUntil = time.monotonic() + seconds
        self.dirty = True

    # ---------- input ----------

    def HandleEvent(self, event):
        self.dirty = True
        if event.type == pygame.QUIT:
            self.running = False
        elif event.type == pygame.VIDEORESIZE:
            size = (max(event.w, MIN_SIZE[0]), max(event.h, MIN_SIZE[1]))
            if size != self.screen.get_size():
                self.screen = pygame.display.set_mode(size, pygame.RESIZABLE)
            self.Layout()
        elif event.type == pygame.KEYDOWN:
            self.KeyDown(event)
        elif event.type == pygame.MOUSEBUTTONDOWN:
            if event.button == 1:
                self.LeftDown(event.pos)
            elif event.button == 2:
                self.panning = True
            elif event.button == 3:
                self.RightDown(event.pos)
        elif event.type == pygame.MOUSEMOTION:
            self.Motion(event.pos, event.rel, event.buttons)
        elif event.type == pygame.MOUSEBUTTONUP:
            if event.button == 1:
                self.LeftUp(event.pos)
            elif event.button == 2:
                self.panning = False
            elif event.button == 3:
                self.erasing = False
            if event.button in (1, 3):
                self.history.Commit(self.circuit)

    def KeyDown(self, event):
        ctrl = event.mod & pygame.KMOD_CTRL
        shift = event.mod & pygame.KMOD_SHIFT
        if ctrl and event.key == pygame.K_z:
            self.Redo() if shift else self.Undo()
        elif ctrl and event.key == pygame.K_y:
            self.Redo()
        elif ctrl and event.key == pygame.K_s:
            self.Save()
        elif ctrl and event.key == pygame.K_o:
            self.Load()
        elif event.key == pygame.K_ESCAPE:
            self.StopWiring()
        elif event.key == pygame.K_HOME:
            self.view = (0, 0)
        elif event.key in (pygame.K_LEFT, pygame.K_RIGHT, pygame.K_UP, pygame.K_DOWN):
            dx = {pygame.K_LEFT: PAN_STEP, pygame.K_RIGHT: -PAN_STEP}.get(event.key, 0)
            dy = {pygame.K_UP: PAN_STEP, pygame.K_DOWN: -PAN_STEP}.get(event.key, 0)
            self.view = Add(self.view, (dx, dy))

    def LeftDown(self, pos):
        self.press = (pos, None)
        button = self.ButtonAt(pos)
        onToolbar = button or self.gateBar.collidepoint(pos)
        if self.wireMode:
            if not onToolbar:
                self.WireClick(pos)
                return
            self.StopWiring()
            if button == 'LINE':
                return
        if button in SPAWN_BUTTONS:
            self.StartDrag(self.Spawn(button, pos), pos)
        elif button == 'LINE':
            self.StartWiring()
        elif button:
            self.press = (pos, ('button', button))   # acts when released
        elif self.gateBar.collidepoint(pos):
            slot = (pos[0] - self.gateBar.left) * len(GATE_TYPES) // self.gateBar.width
            self.StartDrag(self.Spawn(GATE_TYPES[min(slot, len(GATE_TYPES) - 1)], pos), pos)
        else:
            canvasPos = self.ToCanvas(pos)
            item = self.circuit.NodeAt(canvasPos) or self.circuit.PartAt(canvasPos)
            if item:
                self.StartDrag(item, pos)
                self.press = (pos, ('item', item))

    def LeftUp(self, pos):
        pressPos, pressed = self.press or (pos, None)
        self.press = None
        if self.drag:
            item = self.drag[0]
            self.drag = None
            if self.InToolbar(self.ToScreen(item.rect.center)):
                self.Delete(item)
            elif (isinstance(item, Switch) and pressed == ('item', item)
                  and Distance(pressPos, pos) < CLICK_DISTANCE):
                self.sim.SetSwitch(item, not item.on, self.now())
        elif pressed and pressed[0] == 'button' and self.ButtonAt(pos) == pressed[1]:
            self.Action(pressed[1])
        self.lastClick = (time.monotonic(), pos)

    def RightDown(self, pos):
        if self.wireMode:
            self.StopWiring()
        else:
            self.erasing = True
            self.EraseAt(pos)

    def Motion(self, pos, rel, buttons):
        self.mouse = pos
        if self.drag:
            item, offset = self.drag
            item.rect.topleft = Subtract(self.ToCanvas(pos), offset)
        if self.panning:
            self.view = Add(self.view, rel)
        if self.erasing and buttons[2]:
            self.EraseAt(pos)

    def StartDrag(self, item, pos):
        self.drag = (item, Subtract(self.ToCanvas(pos), item.rect.topleft))

    # ---------- editing ----------

    def Spawn(self, kind, pos):
        part = MakePart(kind, 0, self.ToCanvas(pos))
        part.id = self.circuit.NextId(part)
        return self.circuit.Add(part)

    def Delete(self, item):
        if isinstance(item, Node):
            self.circuit.RemoveNode(item)
        else:
            self.circuit.Remove(item)

    def EraseAt(self, pos):
        """Right click: delete the node, part or wire under the mouse."""
        if self.InToolbar(pos):
            return
        canvasPos = self.ToCanvas(pos)
        item = self.circuit.NodeAt(canvasPos) or self.circuit.PartAt(canvasPos)
        if item:
            self.Delete(item)
            return
        wire = self.circuit.WireAt(canvasPos)
        if wire:
            self.circuit.RemoveWire(wire)

    def StartWiring(self):
        self.wireMode = True
        self.pending = None
        SetCursor(pygame.SYSTEM_CURSOR_CROSSHAIR)
        self.SetStatus('Wiring: click an output, then an input. Double-click to bend. Right-click to stop.', 8)

    def StopWiring(self):
        if self.wireMode:
            self.wireMode = False
            self.pending = None
            SetCursor(pygame.SYSTEM_CURSOR_ARROW)
            self.SetStatus('')

    def WireClick(self, pos):
        circuit = self.circuit
        canvasPos = self.ToCanvas(pos)
        pending = self.pending
        node = circuit.NodeAt(canvasPos)
        part = circuit.PartAt(canvasPos) if not node else None
        pin = part.PinAt(canvasPos) if part else None

        if pending is None:
            if node:
                source, prefix = circuit.BranchFrom(node)
                if source:
                    self.pending = PendingWire(source=source, prefix=prefix)
            elif pin and pin[0] == 'out':
                self.pending = PendingWire(source=part)
            elif pin:
                self.pending = PendingWire(sink=part, pin=pin[1])
            return

        if pending.source and pin and pin[0] == 'in':
            self.FinishWire(pending.source, part, pin[1], pending.prefix + pending.nodes)
        elif pending.sink and pin and pin[0] == 'out':
            self.FinishWire(part, pending.sink, pending.pin, pending.nodes[::-1])
        elif pending.sink and node and node not in pending.nodes:
            source, prefix = circuit.BranchFrom(node)
            if source:
                self.FinishWire(source, pending.sink, pending.pin, prefix + pending.nodes[::-1])
        elif not node and not part:
            lastTime, lastPos = self.lastClick
            if time.monotonic() - lastTime < DOUBLE_CLICK_SECONDS and Distance(lastPos, pos) < CLICK_DISTANCE:
                pending.nodes.append(self.MakeNode(canvasPos))
                self.lastClick = (-math.inf, pos)
        elif pin:
            self.SetStatus('A wire goes from an output to an input')

    def MakeNode(self, center):
        ids = [node.id for node in self.circuit.nodes + (self.pending.nodes if self.pending else [])]
        rect = pygame.Rect((0, 0), PART_SIZES['NODE'])
        rect.center = center
        return Node(max(ids) + 1 if ids else 0, rect)

    def FinishWire(self, source, sink, pin, nodes):
        inputsBefore = sink.inputCount
        pin = self.circuit.ClaimInput(sink, pin)
        wire = self.circuit.AddWire(Wire(self.circuit.NextWireId(), source, sink, pin, nodes))
        self.pending = None
        count = len(self.circuit.WiresInto(sink, pin))
        if sink.inputCount > inputsBefore:
            self.SetStatus('%s %d now has %d inputs' % (sink.kind, sink.id, sink.inputCount))
        elif count > 1:
            self.SetStatus('That input has %d wires: they must agree, or it is a short circuit (orange)' % count)
        return wire

    # ---------- whole-circuit actions ----------

    def Action(self, name):
        {'SAVE': self.Save, 'LOAD': self.Load, 'UNDO': self.Undo, 'REDO': self.Redo,
         'TRUTHTABLE': self.TruthTable, 'TIMING': self.OpenTiming}[name]()

    def SetCircuit(self, circuit):
        self.StopWiring()
        self.drag = None
        self.circuit = circuit
        recording = self.sim.recording
        self.sim = Simulator(circuit, self.now())
        if recording:
            self.sim.StartRecording()

    def Undo(self):
        self.Restore(self.history.Undo())

    def Redo(self):
        self.Restore(self.history.Redo())

    def Restore(self, data):
        if data is None:
            return
        circuit = FromSaveData(data)
        # undo is for edits: switches stay where the user has put them
        switches = {switch.id: switch.on for switch in self.circuit.switches}
        for switch in circuit.switches:
            switch.on = switches.get(switch.id, switch.on)
        self.SetCircuit(circuit)

    def Save(self):
        try:
            filename = saveload.SaveCircuit(self.circuit)
            if filename:
                self.SetStatus('Saved ' + os.path.basename(filename))
        except Exception as error:
            self.SetStatus('Could not save: %s' % error)

    def Load(self):
        try:
            result = saveload.LoadCircuit()
        except Exception as error:
            self.SetStatus('Could not load that file: %s' % error)
            return
        if result:
            circuit, filename = result
            self.SetCircuit(circuit)
            self.view = (0, 0)
            self.history.Commit(circuit)
            self.SetStatus('Loaded ' + os.path.basename(filename))

    def Pool(self):
        if self.pool is None:
            self.pool = ProcessPoolExecutor(max_workers=os.cpu_count(), mp_context=mpContext)
        return self.pool

    def TruthTable(self):
        circuit = self.circuit
        if self.truthJob:
            self.SetStatus('Still working on the last truth table')
        elif not circuit.switches or not circuit.lights:
            self.SetStatus('Add at least one switch and one light for a truth table')
        elif circuit.clocks:
            self.SetStatus("Truth tables can't include a clock")
        elif len(circuit.switches) > MAX_TRUTH_TABLE_SWITCHES:
            self.SetStatus('Truth tables are limited to %d switches' % MAX_TRUTH_TABLE_SWITCHES)
        else:
            netlist = circuit.Netlist()
            if FindLoop(netlist):
                self.SetStatus('A feedback loop feeds a light, so there is no truth table')
                return
            job = TruthTableJob(netlist, self.Pool)
            self.truthJob = (job, [part.label for part in circuit.switches], [part.label for part in circuit.lights])
            if job.parallel:
                self.SetStatus('Working out %d rows on %d cores...' % (job.rowCount, os.cpu_count()), 3600)
            self.CheckTruthJob()

    def CheckTruthJob(self):
        if not self.truthJob or not self.truthJob[0].Done():
            return
        job, switchLabels, lightLabels = self.truthJob
        self.truthJob = None
        try:
            self.truthWindows.append(ShowTruthTable(switchLabels, lightLabels, job.Rows()))
            if job.parallel:
                self.SetStatus('')
        except Exception as error:
            self.SetStatus('Could not make the truth table: %s' % error)

    def OpenTiming(self):
        self.CloseTiming()
        self.timing = OpenTimingDiagram()
        self.sim.StartRecording()
        self.SendSamples()

    def CloseTiming(self):
        if self.timing:
            process, pipe = self.timing
            pipe.close()
            if process.is_alive():
                process.terminate()
            self.timing = None
        self.sim.StopRecording()

    def SendSamples(self):
        if not self.timing:
            return
        samples = self.sim.TakeSamples()
        if samples:
            try:
                self.timing[1].send(samples)
            except (OSError, EOFError):
                self.CloseTiming()   # the window was closed

    def ForgetClosedWindows(self):
        self.truthWindows = [process for process in self.truthWindows if process.is_alive()]
        if self.timing and not self.timing[0].is_alive():
            self.CloseTiming()

    # ---------- drawing ----------

    def DrawIfNeeded(self):
        now = time.monotonic()
        if self.status and now > self.statusUntil:
            self.status = ''
            self.dirty = True
        if self.sim.changes != self.lastChanges:
            self.lastChanges = self.sim.changes
            self.dirty = True
        # redraw when something changed, and now and then regardless
        if self.dirty or now - self.lastDraw > 0.5:
            self.Draw()
            pygame.display.flip()
            self.draws += 1
            self.dirty = False
            self.lastDraw = now

    def Label(self, text):
        if text not in self.labels:
            self.labels[text] = self.font.render(text, True, BLACK)
        return self.labels[text]

    def WireColor(self, value):
        return UNKNOWN if value is X else RED if value else LIGHT_RED

    def Draw(self):
        screen, sim = self.screen, self.sim
        screen.fill(WHITE)
        offset = lambda point: Add(point, self.view)

        for wire in self.circuit.wires:
            pygame.draw.lines(screen, self.WireColor(sim.value.get(wire.source)), False,
                              [offset(point) for point in wire.Points()], 6)
        if self.pending:
            points = [offset(point) for point in self.pending.FixedPoints()] + [self.mouse]
            pygame.draw.lines(screen, GREY, False, points, 4)

        for part in self.circuit.parts:
            rect = part.rect.move(self.view)
            value = sim.value.get(part)
            if isinstance(part, Switch):
                screen.blit(self.images['SWITCHON' if part.on else 'SWITCHOFF'], rect)
            elif isinstance(part, Light):
                screen.blit(self.images['LIGHTON' if value else 'LIGHTOFF'], rect)
                if value is X:
                    pygame.draw.circle(screen, UNKNOWN, rect.center, rect.width // 2 + 3, 3)
            elif isinstance(part, Clock):
                screen.blit(self.images['CLOCK'], rect)
            else:
                screen.blit(self.GateImage(part.kind, part.inputCount), rect)
            if isinstance(part, Clock):
                screen.blit(self.Label(part.label), (rect.x + 5, rect.y + 30))
            elif isinstance(part, (Switch, Light)):
                screen.blit(self.Label(part.label), (rect.x, rect.y + 30))
            # inputs with several wires: a dot, or orange when they disagree
            for pin in range(part.inputCount):
                if sim.WireCount(part, pin) > 1:
                    center = offset(part.InputPos(pin))
                    if sim.IsShorted(part, pin):
                        pygame.draw.circle(screen, UNKNOWN, center, 8)
                        pygame.draw.circle(screen, BLACK, center, 8, 2)
                    else:
                        pygame.draw.circle(screen, BLACK, center, 5)

        nodes = self.circuit.nodes + (self.pending.nodes if self.pending else [])
        for node in nodes:
            screen.blit(self.images['NODE'], node.rect.move(self.view))

        # toolbars last, so the canvas scrolls underneath them
        screen.fill(WHITE, (0, 0, SIDEBAR_WIDTH, screen.get_height()))
        screen.blit(self.images['GATES'], self.gateBar)
        for name, rect in self.buttons.items():
            if name == 'UNDO':
                image = self.buttonImages[('UNDO', self.history.canUndo)]
            elif name == 'REDO':
                image = self.buttonImages[('REDO', self.history.canRedo)]
            else:
                image = self.buttonImages[name]
            screen.blit(image, rect)
        if self.wireMode:
            pygame.draw.rect(screen, UNKNOWN, self.buttons['LINE'].inflate(6, 6), 3, border_radius=10)

        if self.status:
            text = self.statusFont.render(self.status, True, STATUS_COLOR)
            screen.blit(text, (SIDEBAR_WIDTH + 10, screen.get_height() - STATUS_HEIGHT + 7))
