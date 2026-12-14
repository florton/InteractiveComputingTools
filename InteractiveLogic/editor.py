"""The main window: drawing, editing and running circuits.

Runs on the desktop and in the browser (pygbag). The main loop is async so
the browser gets control back every frame; see main.py and InteractiveLogic.py.
"""
import os
os.environ.setdefault('PYGAME_HIDE_SUPPORT_PROMPT', '1')
import asyncio
import math
import sys
import time
import pygame
from circuit import (Circuit, Gate, Switch, Light, Clock, Node, Wire, MakePart, PinOffset, GATE_TYPES, PART_SIZES,
                     MAX_GATE_INPUTS, ToSaveData, FromSaveData)
from simulator import Simulator
from logic import X, FindLoop, SwitchValues
from panels import ASSETS, TruthTablePanel, TimingPanel, TruthTableJob
import saveload

WEB = sys.platform == 'emscripten'
if WEB:
    import webio

WHITE = 255, 255, 255
BLACK = 0, 0, 0
RED = 255, 0, 0
LIGHT_RED = 255, 180, 180
UNKNOWN = 255, 150, 0      # orange: X, an unknown value or a short circuit
GREY = 150, 150, 150
STATUS_COLOR = 60, 60, 60
HINT_COLOR = 120, 120, 120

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
WEB_SIZE = (1280, 800)
PANEL_MIN_WIDTH = 300
PANEL_MAX_SHARE = 0.55
PANEL_NARROWEST = 240

FPS = 60
DOUBLE_CLICK_SECONDS = 0.3
CLICK_DISTANCE = 10
STATUS_SECONDS = 5
HISTORY_LIMIT = 200
PAN_STEP = 40
DRAG_START_DISTANCE = 4   # pixels the mouse moves before a press counts as dragging
WHEEL_PAN = 40
# a wheel turn soon after another keeps doing the same thing (so panning
# with the wheel doesn't start changing a gate that passes under the pointer)
WHEEL_LATCH_SECONDS = 0.4
ZOOM_LEVELS = [0.25, 0.33, 0.5, 0.67, 0.8, 1, 1.25, 1.5, 2]
MAX_TRUTH_TABLE_SWITCHES = 16

# hover and drag feedback
# (quiet greys: the pointer's shape does most of the telling)
HOVER_FILL = 232, 232, 232           # behind a sidebar button or gate under the pointer
PRESSED_FILL = 205, 205, 205         # a button being pressed, or a panel that is open
WIRE_HOVER = 205, 205, 205           # under a wire that right-click would delete
GOOD_TARGET = 0, 170, 0              # wiring: a click here connects
BAD_TARGET = 220, 0, 0               # wiring: a click here can't connect
DELETE_RED = 220, 0, 0
# wait this long after the last edit before working out the truth table again
TRUTH_TABLE_DELAY = 0.25
PLAY_SECONDS = 1.0         # how long each row shows when playing through the truth table
MAX_PLAY_CATCH_UP = 2.0

WIRING_HELP = 'Wiring: click an output, then an input. Double-click to bend. Right-click to stop.'
# (not every pygame build has every key name, so look them up)
BUTTON_HINTS = {
    'SAVE': 'Save the circuit (Ctrl+S)', 'LOAD': 'Open a circuit (Ctrl+O)',
    'UNDO': 'Undo (Ctrl+Z)', 'REDO': 'Redo (Ctrl+Y)',
    'LINE': 'Draw wires', 'SWITCH': 'Drag out a switch', 'CLOCK': 'Drag out a clock',
    'LIGHT': 'Drag out a light', 'TRUTHTABLE': 'Show the truth table', 'TIMING': 'Show the timing diagram',
}
PLUS_KEYS ={getattr(pygame, name) for name in ('K_PLUS', 'K_EQUALS', 'K_KP_PLUS') if hasattr(pygame, name)}
MINUS_KEYS = {getattr(pygame, name) for name in ('K_MINUS', 'K_KP_MINUS') if hasattr(pygame, name)}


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

def SetCursor(name):
    """Change the pointer's shape: 'ARROW', 'HAND', 'SIZEALL' (move),
    'CROSSHAIR' or 'NO'. It's only a hint; some displays can't change it."""
    try:
        pygame.mouse.set_cursor(getattr(pygame, 'SYSTEM_CURSOR_' + name, pygame.SYSTEM_CURSOR_ARROW))
    except Exception:
        pass

def Shorten(font, text, width):
    """The text, cut short with '...' if it is wider than `width` pixels."""
    if font.size(text)[0] <= width:
        return text
    while text and font.size(text + '...')[0] > width:
        text = text[:-1]
    return text.rstrip() + '...'

def Name(part):
    return '%s %d' % (part.kind, part.id) if isinstance(part, Gate) else part.label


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
        self.view = (0, 0)            # screen position = canvas position * zoom + view
        self.zoom = 1.0
        self.autoFit = False          # True while showing a fitted view, so it refits on resize
        self.fitArea = None
        self.wheelLatch = (None, -math.inf)   # what the last wheel turn did, and when
        self.cursor = None
        self.scaledImages = {}
        self.fonts = {}

        self.wireMode = False
        self.pending = None           # PendingWire
        self.drag = None              # (part or node, offset from its corner)
        self.press = None             # (screen position, ('button', name) / ('item', item) / None)
        self.panelDrag = None         # panel whose scroll bar is being dragged
        self.panning = False
        self.panMoved = False         # the pan pointer waits until the mouse moves
        self.dragStart = (0, 0)
        self.dragMoved = False
        self.erasing = False
        self.lastClick = (-math.inf, (0, 0))
        self.mouse = (0, 0)
        self.status = ''
        self.statusUntil = 0

        self.truthPanel = TruthTablePanel()
        self.timingPanel = TimingPanel()
        self.truthJob = None          # (TruthTableJob, switch labels, light labels)
        self.truthKey = None          # which circuit (and version) the truth table shows
        self.seenKey = None
        self.lastEdit = 0
        self.pool = None

        self.labels = {}
        self.running = True
        self.fps = FPS
        self.draws = 0
        self.dirty = True
        self.lastDraw = 0
        self.lastChanges = None
        self.lastSizeCheck = 0
        self.playNext = 0             # when playing the truth table: when the next row starts
        self.Layout()

    @staticmethod
    def DefaultSize():
        if WEB:
            try:
                width, height = webio.WindowSize()
                return (max(MIN_SIZE[0], width), max(MIN_SIZE[1], height))
            except Exception:
                return WEB_SIZE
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

    # ---------- layout ----------

    def OpenPanels(self):
        return [panel for panel in (self.timingPanel, self.truthPanel) if panel.open]

    def Layout(self):
        width, height = self.screen.get_size()
        panels = self.OpenPanels()
        self.canvasRight = width
        if panels:
            # wide enough for what they show; past that, narrower if it keeps
            # the gate bar full size (otherwise the gate bar shrinks)
            roomForGates = width - SIDEBAR_WIDTH - GATE_BAR_WIDTH - 20
            narrowest = max(PANEL_NARROWEST, min(PANEL_MIN_WIDTH, roomForGates))
            panelWidth = max([narrowest] + [panel.DesiredWidth() for panel in panels])
            panelWidth = min(panelWidth, int(width * PANEL_MAX_SHARE))
            self.canvasRight = width - panelWidth
            if len(panels) == 2:
                split = int(height * 0.45)
                self.timingPanel.rect = pygame.Rect(self.canvasRight, 0, panelWidth, split)
                self.truthPanel.rect = pygame.Rect(self.canvasRight, split, panelWidth, height - split)
            else:
                panels[0].rect = pygame.Rect(self.canvasRight, 0, panelWidth, height)
        # the gate bar sits in the middle of the canvas, shrunk if it doesn't fit
        canvasWidth = self.canvasRight - SIDEBAR_WIDTH
        self.gateBarImage = self.GateBarImage(min(GATE_BAR_WIDTH, canvasWidth - 20))
        self.gateBar = self.gateBarImage.get_rect(midtop=(SIDEBAR_WIDTH + canvasWidth // 2, 0))
        self.buttons = {}
        y = 10
        for name in SIDEBAR:
            if name is None:
                y += GROUP_GAP
            else:
                self.buttons[name] = pygame.Rect(5, y, BUTTON_SIZE, BUTTON_SIZE)
                y += BUTTON_STEP
        # still showing a fitted view (nothing moved or edited since)? Fit
        # again when the room for the circuit changes
        if self.autoFit and self.CanvasArea() != self.fitArea:
            self.FitView()

    def GateBarImage(self, width):
        image = self.images['GATES']
        if width >= image.get_width():
            return image
        key = ('GATES', width)
        if key not in self.images:
            height = image.get_height() * width // image.get_width()
            self.images[key] = pygame.transform.smoothscale(image, (width, height))
        return self.images[key]

    def MakeRoomForPanels(self):
        """On the desktop, widen the window when a panel opens, if it would
        squeeze the canvas and the screen has room."""
        if WEB:
            return
        width, height = self.screen.get_size()
        wanted = MIN_SIZE[0] + PANEL_MIN_WIDTH
        if width >= wanted:
            return
        try:
            screenWidth = pygame.display.get_desktop_sizes()[0][0]
        except (pygame.error, IndexError):
            return
        newWidth = min(wanted, screenWidth - 40)
        if newWidth > width:
            self.screen = pygame.display.set_mode((newWidth, height), pygame.RESIZABLE)

    # ---------- coordinates ----------

    def ToCanvas(self, pos):
        return (round((pos[0] - self.view[0]) / self.zoom), round((pos[1] - self.view[1]) / self.zoom))

    def ToScreen(self, pos):
        return (round(pos[0] * self.zoom + self.view[0]), round(pos[1] * self.zoom + self.view[1]))

    def ScreenRect(self, rect):
        return pygame.Rect(self.ToScreen(rect.topleft), (round(rect.width * self.zoom), round(rect.height * self.zoom)))

    # ---------- zoom ----------

    def CanvasArea(self):
        """The part of the window where the circuit shows, clear of the toolbars."""
        top = self.gateBar.bottom + 10
        return pygame.Rect(SIDEBAR_WIDTH + 20, top, self.canvasRight - SIDEBAR_WIDTH - 40,
                           self.screen.get_height() - STATUS_HEIGHT - 10 - top)

    def ZoomTo(self, zoom, around=None):
        """Zoom, keeping the canvas point under `around` (a window position) still."""
        zoom = min(max(zoom, ZOOM_LEVELS[0]), ZOOM_LEVELS[-1])
        if around is None:
            around = self.CanvasArea().center
        x = (around[0] - self.view[0]) / self.zoom
        y = (around[1] - self.view[1]) / self.zoom
        self.zoom = zoom
        self.view = (round(around[0] - x * zoom), round(around[1] - y * zoom))
        self.autoFit = False
        self.SetStatus('Zoom %d%%' % round(zoom * 100), 2)

    def Pan(self, dx, dy):
        self.view = Add(self.view, (dx, dy))
        self.autoFit = False

    def ZoomStep(self, step, around=None):
        if step > 0:
            zoom = next((level for level in ZOOM_LEVELS if level > self.zoom + 0.001), ZOOM_LEVELS[-1])
        else:
            zoom = next((level for level in reversed(ZOOM_LEVELS) if level < self.zoom - 0.001), ZOOM_LEVELS[0])
        self.ZoomTo(zoom, around)

    def FitView(self):
        """Show the whole circuit, as big as it fits up to full size."""
        self.autoFit = True
        self.fitArea = self.CanvasArea()
        rects = [part.rect for part in self.circuit.parts] + [node.rect for node in self.circuit.nodes]
        if not rects:
            self.zoom, self.view = 1.0, (0, 0)
            return
        box = rects[0].unionall(rects[1:])
        box.width += 90     # labels: a clock's speed goes past its right edge,
        box.height += 30    # and names sit under parts
        area = self.CanvasArea()
        zoom = min(1.0, area.width / box.width, area.height / box.height)
        self.zoom = max(ZOOM_LEVELS[0], zoom)
        self.view = (round(area.centerx - box.centerx * self.zoom), round(area.centery - box.centery * self.zoom))

    def ButtonAt(self, pos):
        for name, rect in self.buttons.items():
            if rect.collidepoint(pos):
                return name
        return None

    def PanelAt(self, pos):
        for panel in self.OpenPanels():
            if panel.rect.collidepoint(pos):
                return panel
        return None

    def GateSlot(self, pos):
        """Which gate of the gate bar is at this position."""
        slot = (pos[0] - self.gateBar.left) * len(GATE_TYPES) // self.gateBar.width
        return min(max(slot, 0), len(GATE_TYPES) - 1)

    def SlotRect(self, slot):
        width = self.gateBar.width / len(GATE_TYPES)
        return pygame.Rect(round(self.gateBar.left + slot * width), self.gateBar.top, round(width), self.gateBar.height)

    def InToolbar(self, pos):
        return pos[0] < SIDEBAR_WIDTH or self.gateBar.collidepoint(pos)

    def OnCanvas(self, pos):
        return not self.InToolbar(pos) and not self.PanelAt(pos)

    def HoveredPart(self):
        if not self.OnCanvas(self.mouse):
            return None
        return self.circuit.PartAt(self.ToCanvas(self.mouse))

    # ---------- main loop ----------

    def Run(self):
        asyncio.run(self.RunAsync())

    async def RunAsync(self):
        if WEB:
            self.FollowBrowserWindow()   # the real size first, so the circuit fits it
            self.RestoreStored()
        clock = pygame.time.Clock()
        while self.running:
            self.Frame()
            clock.tick(self.fps)
            # lets the browser have control back (and costs nothing on the desktop)
            await asyncio.sleep(0)
        self.Shutdown()

    def Frame(self):
        for event in pygame.event.get():
            self.HandleEvent(event)
        if not self.running:
            return
        self.StepPlayback()
        self.sim.RunUntil(self.now())
        if WEB:
            self.CheckPickedFile()
            self.FollowBrowserWindow()
        if self.timingPanel.open:
            self.timingPanel.Add(self.sim.TakeSamples())
        self.UpdateTruthTable()
        self.Layout()
        self.UpdateCursor()
        self.DrawIfNeeded()

    def Shutdown(self):
        if self.truthJob:
            self.truthJob[0].Cancel()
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
        elif event.type == pygame.VIDEORESIZE and not WEB:   # (the browser's size is followed instead)
            size = (max(event.w, MIN_SIZE[0]), max(event.h, MIN_SIZE[1]))
            if size != self.screen.get_size():
                self.screen = pygame.display.set_mode(size, pygame.RESIZABLE)
            self.Layout()
        elif event.type == pygame.KEYDOWN:
            self.KeyDown(event)
        elif event.type == pygame.MOUSEWHEEL:
            self.Wheel(event)
        elif event.type == pygame.MOUSEBUTTONDOWN:
            if event.button == 1:
                self.LeftDown(event.pos)
            elif event.button == 2:
                self.panning = True
                self.panMoved = False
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
                self.Commit()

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
        elif ctrl and (event.key in PLUS_KEYS or getattr(event, 'unicode', '') == '+'):
            self.ZoomStep(1, self.mouse if self.OnCanvas(self.mouse) else None)
        elif ctrl and (event.key in MINUS_KEYS or getattr(event, 'unicode', '') == '-'):
            self.ZoomStep(-1, self.mouse if self.OnCanvas(self.mouse) else None)
        elif ctrl and event.key == pygame.K_0:
            self.ZoomTo(1.0, self.mouse if self.OnCanvas(self.mouse) else None)
        elif event.key == pygame.K_ESCAPE:
            self.StopWiring()
        elif event.key == pygame.K_HOME:
            self.FitView()
        elif event.key in PLUS_KEYS or event.key in MINUS_KEYS or getattr(event, 'unicode', '') in ('+', '-'):
            part = self.HoveredPart()
            if part:
                self.Adjust(part, -1 if event.key in MINUS_KEYS or event.unicode == '-' else 1)
        elif event.key in (pygame.K_LEFT, pygame.K_RIGHT, pygame.K_UP, pygame.K_DOWN):
            dx = {pygame.K_LEFT: PAN_STEP, pygame.K_RIGHT: -PAN_STEP}.get(event.key, 0)
            dy = {pygame.K_UP: PAN_STEP, pygame.K_DOWN: -PAN_STEP}.get(event.key, 0)
            self.Pan(dx, dy)

    def Wheel(self, event):
        """Over a panel: scroll it. With Ctrl: zoom. Over a gate or clock:
        change it. Anywhere else on the canvas: pan."""
        up, right = event.y, event.x
        if not (up or right):
            return
        shift = pygame.key.get_mods() & pygame.KMOD_SHIFT
        ctrl = pygame.key.get_mods() & pygame.KMOD_CTRL
        if shift and not right:
            up, right = 0, -up
        panel = self.PanelAt(self.mouse)
        if panel is self.truthPanel and panel.SpeedArea().collidepoint(self.mouse):
            if up:
                self.SetPlaySpeed(1 if up > 0 else -1)
            return
        if panel:
            panel.Wheel(down=-up, across=right)
            return
        if not self.OnCanvas(self.mouse):
            return
        latched, when = self.wheelLatch
        if time.monotonic() - when > WHEEL_LATCH_SECONDS:
            latched = None
        if ctrl:
            action = 'zoom'
        elif latched == 'pan':
            action = 'pan'
        else:
            part = self.HoveredPart()
            action = 'adjust' if isinstance(part, (Gate, Clock)) and up and not right else 'pan'
        self.wheelLatch = (action, time.monotonic())
        if action == 'zoom':
            if up:
                self.ZoomStep(1 if up > 0 else -1, self.mouse)
        elif action == 'adjust':
            part = self.HoveredPart()
            if part:
                self.Adjust(part, 1 if up > 0 else -1)
        else:
            self.Pan(-right * WHEEL_PAN, up * WHEEL_PAN)

    def Adjust(self, part, step):
        """Scroll or +/- over a part: a gate's number of inputs, a clock's speed."""
        if isinstance(part, Clock):
            self.sim.SetClockSpeed(part, part.NextSpeed(step), self.now())
            self.SetStatus('%s runs at %s' % (part.label, part.SpeedText()))
        elif isinstance(part, Gate) and part.maxInputs > 1:
            count = part.inputCount + step
            if self.circuit.SetInputCount(part, count):
                self.SetStatus('%s has %d inputs' % (Name(part), count))
            elif part.baseInputs <= count <= part.maxInputs:
                self.SetStatus('Every input of %s has a wire: delete one first' % Name(part))
            else:
                self.SetStatus('Gates have %d to %d inputs' % (part.baseInputs, part.maxInputs))
        else:
            return
        self.Commit()

    def LeftDown(self, pos):
        self.press = (pos, None)
        panel = self.PanelAt(pos)
        if panel:
            clicked = panel.Click(pos)
            if clicked == 'close':
                self.ClosePanel(panel)
            elif clicked == 'play':
                self.TogglePlay()
            elif clicked in ('slower', 'faster'):
                self.SetPlaySpeed(1 if clicked == 'faster' else -1)
            elif isinstance(clicked, tuple) and clicked[0] == 'row':
                self.SetRow(clicked[1])
                if self.truthPanel.playing:   # carry on playing from there
                    self.playNext = self.now() + self.RowSeconds()
            elif panel.dragging:
                self.panelDrag = panel
            return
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
            self.StartDrag(self.Spawn(GATE_TYPES[self.GateSlot(pos)], pos), pos)
        else:
            canvasPos = self.ToCanvas(pos)
            item = self.circuit.NodeAt(canvasPos) or self.circuit.PartAt(canvasPos)
            if item:
                self.StartDrag(item, pos)
                self.press = (pos, ('item', item))

    def LeftUp(self, pos):
        pressPos, pressed = self.press or (pos, None)
        self.press = None
        if self.panelDrag:
            self.panelDrag.Release()
            self.panelDrag = None
        elif self.drag:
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
        elif not self.PanelAt(pos):
            self.erasing = True
            self.EraseAt(pos)

    def Motion(self, pos, rel, buttons):
        self.mouse = pos
        if self.panelDrag:
            self.panelDrag.Drag(pos)
        if self.drag:
            item, offset = self.drag
            item.rect.topleft = Subtract(self.ToCanvas(pos), offset)
            if Distance(pos, self.dragStart) >= DRAG_START_DISTANCE:
                self.dragMoved = True
        if self.panning:
            self.Pan(*rel)
            if rel != (0, 0):
                self.panMoved = True
        if self.erasing and buttons[2]:
            self.EraseAt(pos)

    def StartDrag(self, item, pos):
        self.drag = (item, Subtract(self.ToCanvas(pos), item.rect.topleft))
        self.dragStart = pos
        self.dragMoved = False   # the drag pointer and feedback wait until the mouse moves

    # ---------- editing ----------

    def Commit(self):
        """Record an undo step if the circuit changed (and keep it in the browser)."""
        if self.history.Commit(self.circuit):
            self.autoFit = False
            self.Store()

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
        if not self.OnCanvas(pos):
            return
        canvasPos = self.ToCanvas(pos)
        item = self.circuit.NodeAt(canvasPos) or self.circuit.PartAt(canvasPos)
        if item:
            self.Delete(item)
            return
        wire = self.WireAt(canvasPos)
        if wire:
            self.circuit.RemoveWire(wire)

    def WireAt(self, canvasPos):
        # about 6 pixels on screen, whatever the zoom
        return self.circuit.WireAt(canvasPos, tolerance=6 / self.zoom)

    def StartWiring(self):
        self.wireMode = True
        self.pending = None
        self.SetStatus(WIRING_HELP, 8)

    def StopWiring(self):
        if self.wireMode:
            self.wireMode = False
            self.pending = None
            if self.status == WIRING_HELP:
                self.SetStatus('')

    def FullMessage(self, part):
        if isinstance(part, Gate) and part.inputCount < part.maxInputs:
            return 'Every input of %s has a wire. Scroll over it (or press +) to add an input.' % Name(part)
        if isinstance(part, Gate) and part.maxInputs > 1:
            return 'Every input of %s has a wire (%d is the most)' % (Name(part), part.maxInputs)
        return '%s already has a wire. Delete it first to connect another.' % Name(part)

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
                free = circuit.ClaimInput(part, pin[1])
                if free is None:
                    self.SetStatus(self.FullMessage(part))
                else:
                    self.pending = PendingWire(sink=part, pin=free)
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
        """Connect, if the sink has a free input. Otherwise the wire stays
        unfinished so another input can be picked."""
        pin = self.circuit.ClaimInput(sink, pin)
        if pin is None:
            self.SetStatus(self.FullMessage(sink))
            return None
        wire = self.circuit.AddWire(Wire(self.circuit.NextWireId(), source, sink, pin, nodes))
        self.pending = None
        return wire

    # ---------- what the pointer is over ----------

    def WireTarget(self, pos):
        """While wiring: what a click at `pos` would connect to, as
        (can connect, canvas position of the pin or node), or None for
        empty space."""
        if not self.OnCanvas(pos):
            return None
        circuit, pending = self.circuit, self.pending
        canvasPos = self.ToCanvas(pos)
        node = circuit.NodeAt(canvasPos)
        part = circuit.PartAt(canvasPos) if not node else None
        pin = part.PinAt(canvasPos) if part else None
        if node:
            if pending and pending.nodes and node in pending.nodes:
                return None
            ok = bool(circuit.BranchFrom(node)[0]) and (pending is None or bool(pending.sink))
            return ok, node.rect.center
        if not pin:
            return None
        if pin[0] == 'out':
            return (pending is None or bool(pending.sink)), part.OutputPos()
        free = circuit.ClaimInput(part, pin[1])
        if pending and pending.sink:
            return False, part.InputPos(pin[1])
        if free is None:
            return False, part.InputPos(pin[1])
        return True, part.InputPos(free)

    def Hover(self):
        """What the pointer is over: ('panel', panel), ('button', name),
        ('gate', slot), ('item', part or node), ('wire', wire), or None."""
        pos = self.mouse
        panel = self.PanelAt(pos)
        if panel:
            return ('panel', panel)
        button = self.ButtonAt(pos)
        if button:
            return ('button', button)
        if self.gateBar.collidepoint(pos):
            return ('gate', self.GateSlot(pos))
        if pos[0] < SIDEBAR_WIDTH:
            return None
        canvasPos = self.ToCanvas(pos)
        item = self.circuit.NodeAt(canvasPos) or self.circuit.PartAt(canvasPos)
        if item:
            return ('item', item)
        wire = self.WireAt(canvasPos)
        if wire:
            return ('wire', wire)
        return None

    def DropDeletes(self):
        """While dragging (once it has moved): letting go here would delete what is dragged."""
        return bool(self.drag) and self.dragMoved and self.InToolbar(self.ToScreen(self.drag[0].rect.center))

    def CursorName(self):
        # the move pointer only once something is actually moving
        if self.panning and self.panMoved:
            return 'SIZEALL'
        if self.drag and self.dragMoved:
            return 'NO' if self.DropDeletes() else 'SIZEALL'
        if self.panelDrag:
            return 'HAND'
        hover = self.Hover()
        kind = hover[0] if hover else None
        if kind == 'panel':
            return 'HAND' if hover[1].IsClickable(self.mouse) else 'ARROW'
        if kind in ('button', 'gate'):
            return 'HAND'
        if self.wireMode:
            target = self.WireTarget(self.mouse)
            if target is None:
                return 'CROSSHAIR'
            return 'HAND' if target[0] else 'NO'
        if kind == 'item' and isinstance(hover[1], Switch):
            return 'HAND'   # click to flip it
        return 'ARROW'

    def UpdateCursor(self):
        name = self.CursorName()
        if name != self.cursor:
            self.cursor = name
            SetCursor(name)

    # ---------- whole-circuit actions ----------

    def Action(self, name):
        {'SAVE': self.Save, 'LOAD': self.Load, 'UNDO': self.Undo, 'REDO': self.Redo,
         'TRUTHTABLE': lambda: self.TogglePanel(self.truthPanel),
         'TIMING': lambda: self.TogglePanel(self.timingPanel)}[name]()

    def SetCircuit(self, circuit):
        self.StopWiring()
        self.drag = None
        self.circuit = circuit
        self.sim = Simulator(circuit, self.now())
        if self.timingPanel.open:
            self.sim.StartRecording()

    def OpenCircuit(self, circuit, name):
        self.SetCircuit(circuit)
        self.Commit()
        self.Layout()
        self.FitView()
        self.SetStatus('Opened ' + name)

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
        self.Store()

    def Save(self):
        try:
            if WEB:
                webio.Download('circuit.logic', saveload.CircuitToBytes(self.circuit))
                self.SetStatus('Downloaded circuit.logic')
                return
            filename = saveload.SaveCircuit(self.circuit)
            if filename:
                self.SetStatus('Saved ' + os.path.basename(filename))
        except Exception as error:
            self.SetStatus('Could not save: %s' % error)

    def Load(self):
        try:
            if WEB:
                webio.PickFile()
                return
            result = saveload.LoadCircuit()
        except Exception as error:
            self.SetStatus('Could not open that file: %s' % error)
            return
        if result:
            circuit, filename = result
            self.OpenCircuit(circuit, os.path.basename(filename))

    # ---------- the browser ----------

    def CheckPickedFile(self):
        try:
            picked = webio.TakePickedFile()
            if picked:
                name, data = picked
                self.OpenCircuit(saveload.BytesToCircuit(data), name)
        except Exception as error:
            self.SetStatus('Could not open that file: %s' % error)

    def FollowBrowserWindow(self):
        """Keep the canvas the size of the browser window (checked twice a second)."""
        now = time.monotonic()
        if self.lastSizeCheck and now - self.lastSizeCheck < 0.5:
            return
        self.lastSizeCheck = now
        try:
            size = self.DefaultSize()
        except Exception:
            return
        if size != self.screen.get_size():
            self.screen = pygame.display.set_mode(size, pygame.RESIZABLE)
            try:
                webio.RefitCanvas()
            except Exception:
                pass
            self.Layout()
            self.dirty = True

    def Store(self):
        """In the browser, keep the circuit for next visit."""
        if not WEB:
            return
        try:
            webio.Store(saveload.CircuitToBytes(self.circuit))
        except Exception as error:
            self.SetStatus('Could not keep the circuit in this browser: %s' % error)

    def RestoreStored(self):
        try:
            data = webio.Stored()
            if data:
                self.OpenCircuit(saveload.BytesToCircuit(data), 'your circuit from last time')
        except Exception as error:
            self.SetStatus('Could not restore your last circuit: %s' % error)

    # ---------- panels ----------

    def TogglePanel(self, panel):
        if panel.open:
            self.ClosePanel(panel)
            return
        panel.open = True
        panel.scroll = 0
        self.MakeRoomForPanels()
        if panel is self.timingPanel:
            panel.Clear()
            self.sim.StartRecording()
            panel.Add(self.sim.TakeSamples())
        else:
            self.truthKey = None   # work it out now
        self.Layout()

    def ClosePanel(self, panel):
        panel.open = False
        if panel is self.timingPanel:
            self.sim.StopRecording()
        else:
            panel.playing = False
            if self.truthJob:
                self.truthJob[0].Cancel()
                self.truthJob = None
        self.Layout()

    # ---------- playing through the truth table ----------

    def TogglePlay(self):
        panel = self.truthPanel
        panel.playing = not panel.playing and panel.message is None
        if panel.playing:
            # the row the switches are on now shows first, then the next...
            self.playNext = self.now() + self.RowSeconds()
            self.SetStatus('Playing through the truth table, %s' % self.RowsPerSecondText(), 3)

    def RowSeconds(self):
        return PLAY_SECONDS / self.truthPanel.speed

    def RowsPerSecondText(self, speed=None):
        rows = PLAY_SECONDS * (speed or self.truthPanel.speed)
        return '%g row%s a second' % (rows, '' if rows == 1 else 's')

    def SetPlaySpeed(self, step):
        panel = self.truthPanel
        rowStarted = self.playNext - self.RowSeconds()
        if not panel.ChangeSpeed(step):
            self.SetStatus('That is the %s speed' % ('fastest' if step > 0 else 'slowest'), 2)
            return
        if panel.playing:
            # the row showing now gets the new length, from when it started
            self.playNext = max(rowStarted + self.RowSeconds(), self.now())
        self.SetStatus('Playing speed %s: %s' % (panel.SpeedText(), self.RowsPerSecondText()), 2)

    def SetRow(self, row, time=None):
        """Set the switches to a row of the truth table (the first switch is
        the row number's most significant bit)."""
        switches = self.circuit.switches
        when = max(self.now() if time is None else time, self.sim.now)
        for switch, on in zip(switches, SwitchValues(row, len(switches))):
            if switch.on != on:
                self.sim.SetSwitch(switch, on, when)
        self.dirty = True

    def StepPlayback(self):
        """While playing, move to the next row each PLAY_SECONDS, at exactly
        that moment of simulated time (so it doesn't depend on the frame rate)."""
        panel = self.truthPanel
        if not panel.playing:
            return
        if not panel.open or panel.message is not None or not panel.outputs:
            panel.playing = False
            return
        now = self.now()
        if now - self.playNext > MAX_PLAY_CATCH_UP:   # the computer stalled: don't race through rows
            self.playNext = now
        while self.playNext <= now:
            row = self.CurrentRow()
            self.SetRow((row + 1) % len(panel.outputs), self.playNext)
            self.playNext += self.RowSeconds()

    def CurrentRow(self):
        row = 0
        for switch in self.circuit.switches:
            row = row * 2 + int(switch.on)
        return row

    def Pool(self):
        """Processes for big truth tables, one per CPU core (desktop only).
        "spawn" starts each from scratch; "fork" would copy this process's
        open window into them, which breaks on Linux."""
        if self.pool is None:
            import multiprocessing
            from concurrent.futures import ProcessPoolExecutor
            self.pool = ProcessPoolExecutor(max_workers=os.cpu_count(),
                                            mp_context=multiprocessing.get_context('spawn'))
        return self.pool

    def UpdateTruthTable(self):
        """Keep the truth table panel up to date with the circuit."""
        panel = self.truthPanel
        if not panel.open:
            return
        key = (id(self.circuit), self.circuit.version)
        if key != self.seenKey:
            self.seenKey = key
            self.lastEdit = self.now()
        if self.truthJob:
            job, switchLabels, lightLabels = self.truthJob
            self.dirty = True
            if job.Step():
                self.truthJob = None
                try:
                    panel.SetTable(switchLabels, lightLabels, job.Rows())
                except Exception as error:
                    panel.SetMessage('Could not work out the truth table:\n%s' % error)
            else:
                cores = ' on %d cores' % os.cpu_count() if job.parallel else ''
                panel.SetMessage('Working out %d rows%s... %d%%' % (job.rowCount, cores, job.Progress() * 100))
        elif key != self.truthKey and not self.drag and self.now() - self.lastEdit >= TRUTH_TABLE_DELAY:
            self.truthKey = key
            self.StartTruthTable()
        self.HighlightRow()

    def StartTruthTable(self):
        circuit, panel = self.circuit, self.truthPanel
        if self.truthJob:
            self.truthJob[0].Cancel()
            self.truthJob = None
        if not circuit.switches or not circuit.lights:
            panel.SetMessage('Add at least one switch and one light.')
        elif circuit.clocks:
            panel.SetMessage("Truth tables can't include a clock.\nUse the timing diagram instead.")
        elif len(circuit.switches) > MAX_TRUTH_TABLE_SWITCHES:
            panel.SetMessage('Truth tables go up to %d switches.' % MAX_TRUTH_TABLE_SWITCHES)
        else:
            netlist = circuit.Netlist()
            if FindLoop(netlist):
                panel.SetMessage('A feedback loop (a latch or flip-flop)\nfeeds a light, so there is no truth table.'
                                 '\nUse the timing diagram instead.')
                return
            job = TruthTableJob(netlist, None if WEB else self.Pool)
            self.truthJob = (job, [part.label for part in circuit.switches], [part.label for part in circuit.lights])

    def HighlightRow(self):
        """Mark the row the switches are set to now."""
        panel = self.truthPanel
        switches = self.circuit.switches
        if panel.message is not None or panel.switchLabels != [switch.label for switch in switches]:
            panel.highlight = None
            return
        row = self.CurrentRow()
        if row != panel.highlight:
            panel.highlight = row
            panel.ScrollToHighlight()

    # ---------- drawing ----------

    def DrawIfNeeded(self):
        now = time.monotonic()
        if self.status and now > self.statusUntil:
            self.status = ''
            self.dirty = True
        if self.sim.changes != self.lastChanges:
            self.lastChanges = self.sim.changes
            self.dirty = True
        if self.timingPanel.open and not self.timingPanel.paused:
            self.dirty = True   # it scrolls
        # redraw when something changed, and now and then regardless
        if self.dirty or now - self.lastDraw > 0.5:
            self.Draw()
            pygame.display.flip()
            self.draws += 1
            self.dirty = False
            self.lastDraw = now

    def Label(self, text):
        """A part's name, sized for the zoom."""
        size = max(8, round(20 * self.zoom))
        key = (text, size)
        if key not in self.labels:
            if size not in self.fonts:
                self.fonts[size] = pygame.font.Font(os.path.join(ASSETS, 'freesansbold.ttf'), size)
            self.labels[key] = self.fonts[size].render(text, True, BLACK)
        return self.labels[key]

    def Scaled(self, image, size):
        """The image at `size` (for the zoom), made once and kept."""
        if image.get_size() == size:
            return image
        key = (id(image), size)
        if key not in self.scaledImages:
            if len(self.scaledImages) > 500:
                self.scaledImages.clear()
            self.scaledImages[key] = pygame.transform.smoothscale(image, size)
        return self.scaledImages[key]

    def WireColor(self, value):
        return UNKNOWN if value is X else RED if value else LIGHT_RED

    def PanelHint(self, panel):
        for name, rect in panel.Buttons().items():
            if rect.collidepoint(self.mouse):
                if name == 'play':
                    return 'Pause' if panel.playing else 'Play through every row, %s' % self.RowsPerSecondText()
                if name in ('slower', 'faster'):
                    return '%s (or scroll here). Now %s' % (name.capitalize(), self.RowsPerSecondText())
                if name == 'pause':
                    return 'Carry on' if panel.paused else 'Pause the diagram (recording carries on)'
                return {'clear': 'Clear the diagram', 'close': 'Close'}.get(name, '')
        if panel is self.truthPanel and panel.SpeedArea().collidepoint(self.mouse):
            return 'Playing speed: %s. Scroll here, or use - and +, to change it.' % self.RowsPerSecondText()
        if panel is self.truthPanel and panel.RowAt(self.mouse) is not None:
            return 'Click a row to set the switches to it'
        return ''

    def HoverHint(self, hover):
        if self.drag and self.dragMoved:
            return 'Let go here to delete it' if self.DropDeletes() else ''
        if not hover:
            return ''
        kind, thing = hover
        if kind == 'button':
            return BUTTON_HINTS.get(thing, '')
        if kind == 'gate':
            return 'Drag out a%s %s gate' % ('n' if GATE_TYPES[thing][0] in 'AEIOUX' else '', GATE_TYPES[thing])
        if self.wireMode:
            return ''
        if kind == 'wire':
            return 'Right-click to delete this wire'
        if kind == 'panel':
            return self.PanelHint(thing)
        if kind != 'item':
            return ''
        if isinstance(thing, Clock):
            return '%s runs at %s. Scroll over it, or press + / -, to change its speed.' % (thing.label, thing.SpeedText())
        if isinstance(thing, Gate) and thing.maxInputs > 1:
            return '%s has %d inputs. Scroll over it, or press + / -, for %d to %d.' % (
                Name(thing), thing.inputCount, thing.baseInputs, thing.maxInputs)
        if isinstance(thing, Switch):
            return 'Click to flip %s. Drag to move it, right-click to delete it.' % thing.label
        return 'Drag to move it, right-click to delete it.'

    def Px(self, size, least=1):
        """A size in canvas pixels, on screen at this zoom."""
        return max(least, round(size * self.zoom))

    def DrawPart(self, screen, part):
        rect = self.ScreenRect(part.rect)
        value = self.sim.value.get(part)
        if isinstance(part, Switch):
            image = self.images['SWITCHON' if part.on else 'SWITCHOFF']
        elif isinstance(part, Light):
            image = self.images['LIGHTON' if value else 'LIGHTOFF']
        elif isinstance(part, Clock):
            image = self.images['CLOCK']
        else:
            image = self.GateImage(part.kind, part.inputCount)
        screen.blit(self.Scaled(image, rect.size), rect)
        labelY = rect.y + self.Px(30)
        if isinstance(part, Light) and value is X:
            pygame.draw.circle(screen, UNKNOWN, rect.center, rect.width // 2 + self.Px(3, 2), self.Px(3, 2))
        if isinstance(part, (Switch, Light)):
            screen.blit(self.Label(part.label), (rect.x, labelY))
        elif isinstance(part, Clock):
            screen.blit(self.Label('%s  %s' % (part.label, part.SpeedText())), (rect.x + self.Px(5, 0), labelY))
        # several wires on one input (only from old files): a dot, or orange when they disagree
        for pin in range(part.inputCount):
            if self.sim.WireCount(part, pin) > 1:
                center = self.ToScreen(part.InputPos(pin))
                if self.sim.IsShorted(part, pin):
                    pygame.draw.circle(screen, UNKNOWN, center, self.Px(8, 3))
                    pygame.draw.circle(screen, BLACK, center, self.Px(8, 3), 2)
                else:
                    pygame.draw.circle(screen, BLACK, center, self.Px(5, 2))

    def DrawNode(self, screen, node):
        rect = self.ScreenRect(node.rect)
        screen.blit(self.Scaled(self.images['NODE'], rect.size), rect)

    def Draw(self):
        screen, sim = self.screen, self.sim
        screen.fill(WHITE)
        moving = (self.drag and self.dragMoved) or (self.panning and self.panMoved)
        hover = None if moving else self.Hover()
        hovered = hover[1] if hover else None
        target = self.WireTarget(self.mouse) if self.wireMode else None
        dragged = self.drag[0] if self.drag else None

        # wires; the one under the pointer gets a halo (right-click deletes it)
        wireWidth = self.Px(6, 2)
        for wire in self.circuit.wires:
            points = [self.ToScreen(point) for point in wire.Points()]
            if hovered is wire and not self.wireMode:
                pygame.draw.lines(screen, WIRE_HOVER, False, points, wireWidth + 6)
            pygame.draw.lines(screen, self.WireColor(sim.value.get(wire.source)), False, points, wireWidth)
        if self.pending:
            # the loose end snaps to a pin it can connect to
            end = self.ToScreen(target[1]) if target and target[0] else self.mouse
            points = [self.ToScreen(point) for point in self.pending.FixedPoints()] + [end]
            pygame.draw.lines(screen, GREY, False, points, self.Px(4, 2))

        for part in self.circuit.parts:
            if part is not dragged:
                self.DrawPart(screen, part)
        for node in self.circuit.nodes + (self.pending.nodes if self.pending else []):
            if node is not dragged:
                self.DrawNode(screen, node)

        # what the pointer is over
        if self.wireMode:
            if target:
                pygame.draw.circle(screen, GOOD_TARGET if target[0] else BAD_TARGET,
                                   self.ToScreen(target[1]), self.Px(11, 7), 3)

        # toolbars, status line and panels last, so the canvas scrolls underneath them
        screen.fill(WHITE, (0, 0, SIDEBAR_WIDTH, screen.get_height()))
        screen.blit(self.gateBarImage, self.gateBar)
        if hover and hover[0] == 'gate':
            # the gate bar picture is opaque, so darken it a little instead
            slot = self.SlotRect(hover[1]).inflate(-2, -2)
            tint = pygame.Surface(slot.size, pygame.SRCALPHA)
            tint.fill((0, 0, 0, 18))
            screen.blit(tint, slot)
        pressed = self.press[1][1] if self.press and self.press[1] and self.press[1][0] == 'button' else None
        openPanels = {name for name, panel in (('TRUTHTABLE', self.truthPanel), ('TIMING', self.timingPanel))
                      if panel.open}
        for name, rect in self.buttons.items():
            if (name == pressed and rect.collidepoint(self.mouse)) or name in openPanels:
                pygame.draw.rect(screen, PRESSED_FILL, rect.inflate(8, 8), border_radius=12)
            elif hover == ('button', name):
                pygame.draw.rect(screen, HOVER_FILL, rect.inflate(8, 8), border_radius=12)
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
            text, color = self.status, STATUS_COLOR
        else:
            text = self.HoverHint(hover)
            color = DELETE_RED if self.DropDeletes() else HINT_COLOR
        if text:
            # cut short rather than run under the panels
            text = Shorten(self.statusFont, text, self.canvasRight - SIDEBAR_WIDTH - 25)
            image = self.statusFont.render(text, True, color)
            y = screen.get_height() - STATUS_HEIGHT + 7
            screen.fill(WHITE, (SIDEBAR_WIDTH + 5, y - 3, image.get_width() + 10, image.get_height() + 6))
            screen.blit(image, (SIDEBAR_WIDTH + 10, y))

        for panel in self.OpenPanels():
            panel.Draw(screen, self.mouse)

        # what is being dragged goes on top of everything, outlined in red
        # where letting go deletes it
        if dragged:
            if isinstance(dragged, Node):
                self.DrawNode(screen, dragged)
            else:
                self.DrawPart(screen, dragged)
            if self.DropDeletes():
                pygame.draw.rect(screen, DELETE_RED, self.ScreenRect(dragged.rect).inflate(10, 10), 2, border_radius=6)
