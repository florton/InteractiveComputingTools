"""Side panels docked on the right of the main window: the truth table and
the timing diagram. Plus the work behind truth tables."""
import os
import time
import pygame
from logic import TruthRows, Text

ASSETS = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'gatePics')

WHITE = 255, 255, 255
BLACK = 0, 0, 0
RED = 255, 0, 0
GREEN = 0, 200, 0
GREY = 150, 150, 150
TITLE_BACKGROUND = 225, 225, 225
BUTTON_HOVER = 200, 200, 200
STRIPE = 222, 222, 222
HIGHLIGHT = 255, 230, 120     # the row the switches are set to
PLAYING = 255, 200, 60        # the same while playing through the rows
ROW_HOVER = 205, 205, 205
PLAY_SPEEDS = [0.25, 0.5, 1, 2, 4, 8]   # rows a second when playing through a truth table
TRACK = 220, 220, 220
THUMB = 150, 150, 150
THUMB_HOVER = 95, 95, 95
TITLE_HEIGHT = 32
SCROLLBAR_WIDTH = 14
WHEEL_STEP = 40


def Icon(name):
    """A small button picture for a panel's title bar."""
    return pygame.transform.smoothscale(pygame.image.load(os.path.join(ASSETS, name + '.png')), (24, 23))

def Wrap(font, text, width):
    """Split text into lines that fit in `width` pixels (at word breaks)."""
    lines = []
    for paragraph in text.split('\n'):
        line = ''
        for word in paragraph.split(' '):
            attempt = (line + ' ' + word) if line else word
            if line and font.size(attempt)[0] > width:
                lines.append(line)
                line = word
            else:
                line = attempt
        lines.append(line)
    return lines


class Panel:
    """A panel with a title bar, buttons in it, and content that scrolls
    down and across when it doesn't fit."""
    title = ''

    def __init__(self):
        self.open = False
        self.rect = pygame.Rect(0, 0, 0, 0)
        self.titleFont = pygame.font.Font(os.path.join(ASSETS, 'freesansbold.ttf'), 16)
        self.font = pygame.font.Font(None, 26)
        self.scroll = 0         # how far down
        self.scrollX = 0        # how far across
        self.dragging = None    # (axis, grab offset) while a scroll bar is dragged
        self.mouse = (-1, -1)   # where the pointer was at the last draw

    @property
    def body(self):
        return pygame.Rect(self.rect.left, self.rect.top + TITLE_HEIGHT, self.rect.width, self.rect.height - TITLE_HEIGHT)

    @property
    def closeRect(self):
        return pygame.Rect(self.rect.right - TITLE_HEIGHT, self.rect.top, TITLE_HEIGHT, TITLE_HEIGHT)

    def Buttons(self):
        """The title bar's buttons: name -> rect."""
        return {'close': self.closeRect}

    def DesiredWidth(self):
        return 0   # any width will do

    def ContentHeight(self):
        return 0

    def ContentWidth(self):
        return 0

    def View(self):
        """The part of the body showing content (the rest is scroll bars),
        and whether there are scroll bars down and across."""
        body = self.body
        width, height = body.width, body.height
        across = self.ContentWidth() > width
        if across:
            height -= SCROLLBAR_WIDTH
        down = self.ContentHeight() > height
        if down:
            width -= SCROLLBAR_WIDTH
            if not across and self.ContentWidth() > width:
                across = True
                height -= SCROLLBAR_WIDTH
        return pygame.Rect(body.left, body.top, max(width, 0), max(height, 0)), down, across

    def MaxScroll(self):
        return max(0, self.ContentHeight() - self.View()[0].height)

    def MaxScrollX(self):
        return max(0, self.ContentWidth() - self.View()[0].width)

    def ScrollTo(self, down=None, across=None):
        if down is not None:
            self.scroll = min(max(0, down), self.MaxScroll())
        if across is not None:
            self.scrollX = min(max(0, across), self.MaxScrollX())

    def ScrollBars(self):
        """{'down': (track, thumb), 'across': (track, thumb)} for the bars showing."""
        view, down, across = self.View()
        bars = {}
        if down:
            track = pygame.Rect(view.right, view.top, SCROLLBAR_WIDTH, view.height)
            size = min(track.height, max(24, track.height * view.height // max(1, self.ContentHeight())))
            maxScroll = self.MaxScroll()
            top = track.top + (int(self.scroll * (track.height - size) / maxScroll) if maxScroll else 0)
            bars['down'] = (track, pygame.Rect(track.left, top, SCROLLBAR_WIDTH, size))
        if across:
            track = pygame.Rect(view.left, view.bottom, view.width, SCROLLBAR_WIDTH)
            size = min(track.width, max(24, track.width * view.width // max(1, self.ContentWidth())))
            maxScroll = self.MaxScrollX()
            left = track.left + (int(self.scrollX * (track.width - size) / maxScroll) if maxScroll else 0)
            bars['across'] = (track, pygame.Rect(left, track.top, size, SCROLLBAR_WIDTH))
        return bars

    # ---------- input (positions are window positions) ----------

    def Click(self, pos):
        """Returns the name of the title bar button clicked, if any."""
        for name, rect in self.Buttons().items():
            if rect.collidepoint(pos):
                return name
        for axis, (track, thumb) in self.ScrollBars().items():
            if track.collidepoint(pos):
                if thumb.collidepoint(pos):
                    grab = pos[1] - thumb.top if axis == 'down' else pos[0] - thumb.left
                else:
                    # jump so the thumb is centred on the click
                    grab = thumb.height // 2 if axis == 'down' else thumb.width // 2
                    self.dragging = (axis, grab)
                    self.Drag(pos)
                self.dragging = (axis, grab)
                return None
        return None

    def Drag(self, pos):
        if not self.dragging:
            return
        axis, grab = self.dragging
        bars = self.ScrollBars()
        if axis not in bars:
            return
        track, thumb = bars[axis]
        if axis == 'down':
            room = track.height - thumb.height
            if room > 0:
                self.ScrollTo(down=(pos[1] - grab - track.top) * self.MaxScroll() / room)
        else:
            room = track.width - thumb.width
            if room > 0:
                self.ScrollTo(across=(pos[0] - grab - track.left) * self.MaxScrollX() / room)

    def Release(self):
        self.dragging = None

    def WheelStep(self):
        return WHEEL_STEP

    def Wheel(self, down=0, across=0):
        """Scroll by wheel steps. Content that only scrolls across scrolls
        across with an ordinary (up and down) wheel too."""
        if down and not self.MaxScroll():
            across, down = across + down, 0
        self.ScrollTo(self.scroll + down * self.WheelStep(), self.scrollX + across * WHEEL_STEP)

    def IsClickable(self, pos):
        """Over a button or scroll bar (for the pointer's shape)."""
        return (any(rect.collidepoint(pos) for rect in self.Buttons().values())
                or any(track.collidepoint(pos) for track, thumb in self.ScrollBars().values()))

    # ---------- drawing ----------

    def Draw(self, screen, mouse=(-1, -1)):
        self.mouse = mouse
        self.ScrollTo(self.scroll, self.scrollX)
        screen.fill(WHITE, self.rect)
        titleBar = pygame.Rect(self.rect.left, self.rect.top, self.rect.width, TITLE_HEIGHT)
        pygame.draw.rect(screen, TITLE_BACKGROUND, titleBar)
        buttons = self.Buttons()
        titleRoom = min(rect.left for rect in buttons.values()) - self.rect.left - 12
        title = self.titleFont.render(self.title, True, BLACK)
        screen.blit(title, (self.rect.left + 10, self.rect.top + 8), (0, 0, max(0, titleRoom), TITLE_HEIGHT))
        for name, rect in buttons.items():
            if rect.collidepoint(mouse):
                pygame.draw.rect(screen, BUTTON_HOVER, rect.inflate(-2, -2), border_radius=6)
            self.DrawButton(screen, name, rect)

        view = self.View()[0]
        previousClip = screen.get_clip()
        screen.set_clip(view)
        self.DrawBody(screen, view)
        screen.set_clip(previousClip)
        for axis, (track, thumb) in self.ScrollBars().items():
            pygame.draw.rect(screen, TRACK, track)
            active = thumb.collidepoint(mouse) or (self.dragging and self.dragging[0] == axis)
            pygame.draw.rect(screen, THUMB_HOVER if active else THUMB, thumb, border_radius=5)
        pygame.draw.line(screen, BLACK, self.rect.topleft, self.rect.bottomleft, 2)
        pygame.draw.line(screen, BLACK, (self.rect.left, self.rect.top + TITLE_HEIGHT),
                         (self.rect.right, self.rect.top + TITLE_HEIGHT), 1)

    def DrawButton(self, screen, name, rect):
        if name == 'close':
            for dy in (1, -1):
                pygame.draw.line(screen, BLACK, (rect.centerx - 6, rect.centery - 6 * dy),
                                 (rect.centerx + 6, rect.centery + 6 * dy), 3)

    def DrawBody(self, screen, view):
        pass

    def DrawMessage(self, screen, view, text):
        y = view.top + 14
        for line in Wrap(self.font, text, view.width - 24):
            screen.blit(self.font.render(line, True, (70, 70, 70)), (view.left + 12, y))
            y += 24


# ---------- truth table ----------

# Below this much work (rows x parts) a truth table is worked out here, a
# piece each frame; above it, on every CPU core where that is possible
INLINE_WORK = 200_000
ROWS_PER_STEP = 256

class TruthTableJob:
    """Works out a truth table: split across CPU cores when it is big and
    `getPool` gives a process pool, otherwise a slice per frame."""
    def __init__(self, netlist, getPool=None, inlineWork=INLINE_WORK):
        self.netlist = netlist
        self.rowCount = 2 ** len(netlist['switches'])
        work = self.rowCount * max(1, len(netlist['parts']))
        self.rows = []
        self.futures = []
        if getPool and work > inlineWork:
            pool = getPool()
            cores = os.cpu_count() or 2
            size = -(-self.rowCount // (cores * 4))
            self.futures = [pool.submit(TruthRows, netlist, start, min(start + size, self.rowCount))
                            for start in range(0, self.rowCount, size)]

    @property
    def parallel(self):
        return bool(self.futures)

    def Step(self, seconds=0.01):
        """Do some work. Returns True once the whole table is done."""
        if self.futures:
            return all(future.done() for future in self.futures)
        deadline = time.perf_counter() + seconds
        while len(self.rows) < self.rowCount and time.perf_counter() < deadline:
            start = len(self.rows)
            self.rows += TruthRows(self.netlist, start, min(start + ROWS_PER_STEP, self.rowCount))
        return len(self.rows) == self.rowCount

    def Progress(self):
        if self.futures:
            return sum(future.done() for future in self.futures) / len(self.futures)
        return len(self.rows) / self.rowCount

    def Rows(self):
        """Light values per row, once Step has returned True."""
        if self.futures:
            self.rows = [row for future in self.futures for row in future.result()]
            self.futures = []
        return self.rows

    def Cancel(self):
        for future in self.futures:
            future.cancel()


class TruthTablePanel(Panel):
    title = 'Truth Table'
    ROW_HEIGHT = 26
    HEADER_HEIGHT = 30
    LIGHT_GAP = 16    # between the switch and light columns

    def __init__(self):
        super().__init__()
        self.message = 'Add switches and lights to see a truth table.'
        self.switchLabels = []
        self.lightLabels = []
        self.outputs = []
        self.highlight = None    # the row the switches are set to now
        self.playing = False     # stepping the switches through the rows
        self.speedIndex = PLAY_SPEEDS.index(1)
        self.digits = {text: self.font.render(text, True, BLACK) for text in '01X'}
        self.icons = {name: Icon(name) for name in ('PLAY', 'PAUSE')}
        self.speedFont = pygame.font.Font(os.path.join(ASSETS, 'freesansbold.ttf'), 14)

    def SetMessage(self, text):
        self.message = text
        self.outputs = []
        self.playing = False

    # ---------- playing through the rows ----------

    @property
    def speed(self):
        """How fast playing goes: 1 is a row a second."""
        return PLAY_SPEEDS[self.speedIndex]

    def SpeedText(self):
        return '%gx' % self.speed

    def ChangeSpeed(self, step):
        """Faster (step 1) or slower (-1). Returns False at the end of the range."""
        index = min(max(self.speedIndex + step, 0), len(PLAY_SPEEDS) - 1)
        changed = index != self.speedIndex
        self.speedIndex = index
        return changed

    @property
    def playRect(self):
        return pygame.Rect(self.closeRect.left - 34, self.rect.top + 2, 28, 28)

    @property
    def fasterRect(self):
        return pygame.Rect(self.playRect.left - 28, self.rect.top + 4, 24, 24)

    @property
    def speedRect(self):
        """Where the speed is shown, between slower and faster."""
        return pygame.Rect(self.fasterRect.left - 44, self.rect.top, 44, TITLE_HEIGHT)

    @property
    def slowerRect(self):
        return pygame.Rect(self.speedRect.left - 24, self.rect.top + 4, 24, 24)

    def SpeedArea(self):
        """The speed controls, where the wheel changes the speed."""
        if self.message is not None:
            return pygame.Rect(0, 0, 0, 0)
        return self.slowerRect.union(self.fasterRect)

    def Buttons(self):
        if self.message is not None:
            return {'close': self.closeRect}
        return {'slower': self.slowerRect, 'faster': self.fasterRect, 'play': self.playRect, 'close': self.closeRect}

    def DrawButton(self, screen, name, rect):
        if name == 'play':
            icon = self.icons['PAUSE' if self.playing else 'PLAY']
            screen.blit(icon, icon.get_rect(center=rect.center))
        elif name in ('slower', 'faster'):
            atEnd = self.speedIndex == (0 if name == 'slower' else len(PLAY_SPEEDS) - 1)
            color = GREY if atEnd else BLACK
            pygame.draw.line(screen, color, (rect.centerx - 6, rect.centery), (rect.centerx + 5, rect.centery), 3)
            if name == 'faster':
                pygame.draw.line(screen, color, (rect.centerx, rect.centery - 6), (rect.centerx, rect.centery + 5), 3)
        else:
            super().DrawButton(screen, name, rect)

    def Draw(self, screen, mouse=(-1, -1)):
        super().Draw(screen, mouse)
        if self.message is None:
            text = self.speedFont.render(self.SpeedText(), True, BLACK)
            screen.blit(text, text.get_rect(center=self.speedRect.center))

    def RowAt(self, pos):
        """The row of the table at a window position, or None."""
        if self.message is not None:
            return None
        view = self.View()[0]
        if not view.collidepoint(pos) or pos[1] < view.top + self.HEADER_HEIGHT:
            return None
        row = int((pos[1] - view.top - self.HEADER_HEIGHT + self.scroll) // self.ROW_HEIGHT)
        return row if 0 <= row < len(self.outputs) else None

    def RowRect(self, row):
        """Where a row is in the window (it may be scrolled out of view)."""
        view = self.View()[0]
        y = view.top + self.HEADER_HEIGHT + row * self.ROW_HEIGHT - int(self.scroll)
        return pygame.Rect(view.left, y, view.width, self.ROW_HEIGHT)

    def Click(self, pos):
        """A button's name, ('row', n) for a row, or None."""
        name = super().Click(pos)
        if name or self.dragging:
            return name
        row = self.RowAt(pos)
        return ('row', row) if row is not None else None

    def IsClickable(self, pos):
        return super().IsClickable(pos) or self.RowAt(pos) is not None

    def SetTable(self, switchLabels, lightLabels, rows):
        self.message = None
        self.switchLabels, self.lightLabels = switchLabels, lightLabels
        self.outputs = [''.join(Text(value) for value in row) for row in rows]
        self.headers = [self.font.render(label, True, BLACK) for label in switchLabels + lightLabels]
        self.columnWidths = [max(image.get_width(), 12) + 14 for image in self.headers]

    def ColumnX(self, view, column):
        gap = self.LIGHT_GAP if column >= len(self.switchLabels) else 0
        return view.left + 8 + sum(self.columnWidths[:column]) + gap - int(self.scrollX)

    def ContentWidth(self):
        if self.message is not None:
            return 0
        return 8 + sum(self.columnWidths) + self.LIGHT_GAP + 8

    def DesiredWidth(self):
        if self.message is not None:
            return 300   # room for the messages
        return self.ContentWidth() + SCROLLBAR_WIDTH + 2

    def ContentHeight(self):
        if self.message is not None:
            return 0
        return self.HEADER_HEIGHT + len(self.outputs) * self.ROW_HEIGHT

    def WheelStep(self):
        return self.ROW_HEIGHT * 3

    def DrawBody(self, screen, view):
        if self.message is not None:
            self.DrawMessage(screen, view, self.message)
            return
        switchCount = len(self.switchLabels)
        first = int(self.scroll // self.ROW_HEIGHT)
        last = min(len(self.outputs), first + view.height // self.ROW_HEIGHT + 2)
        hovered = self.RowAt(self.mouse) if not self.dragging else None
        for row in range(first, last):
            y = view.top + self.HEADER_HEIGHT + row * self.ROW_HEIGHT - int(self.scroll)
            if row == self.highlight:
                screen.fill(PLAYING if self.playing else HIGHLIGHT, (view.left, y, view.width, self.ROW_HEIGHT))
            elif row == hovered:
                screen.fill(ROW_HOVER, (view.left, y, view.width, self.ROW_HEIGHT))
            elif row % 2 == 0:
                screen.fill(STRIPE, (view.left, y, view.width, self.ROW_HEIGHT))
            values = (format(row, '0%db' % switchCount) if switchCount else '') + self.outputs[row]
            for column, text in enumerate(values):
                image = self.digits[text]
                screen.blit(image, (self.ColumnX(view, column) + (self.columnWidths[column] - image.get_width()) // 2, y + 5))
        # the header stays put when the rows scroll
        screen.fill(WHITE, (view.left, view.top, view.width, self.HEADER_HEIGHT))
        for column, image in enumerate(self.headers):
            screen.blit(image, (self.ColumnX(view, column) + (self.columnWidths[column] - image.get_width()) // 2, view.top + 7))
        pygame.draw.line(screen, BLACK, (view.left, view.top + self.HEADER_HEIGHT - 1),
                         (view.right, view.top + self.HEADER_HEIGHT - 1), 2)
        if self.lightLabels:
            x = self.ColumnX(view, switchCount) - self.LIGHT_GAP // 2 - 1
            bottom = min(view.bottom, view.top + self.ContentHeight() - int(self.scroll))
            pygame.draw.line(screen, BLACK, (x, view.top), (x, bottom), 2)

    def ScrollToHighlight(self):
        """Bring the highlighted row into view if it isn't."""
        if self.highlight is None or self.message is not None:
            return
        top = self.highlight * self.ROW_HEIGHT
        visible = self.View()[0].height - self.HEADER_HEIGHT
        if top < self.scroll:
            self.ScrollTo(top)
        elif top + self.ROW_HEIGHT > self.scroll + visible:
            self.ScrollTo(top + self.ROW_HEIGHT - visible)


# ---------- timing diagram ----------

class TimingPanel(Panel):
    """Shows samples from the simulator: [time, [(label, value), ...], counts].
    The present is at the left edge and history scrolls right."""
    title = 'Timing Diagram'
    PIXELS_PER_SECOND = 30

    def __init__(self):
        super().__init__()
        self.icons = {name: Icon(name) for name in ('PLAY', 'PAUSE', 'CLEAR')}
        self.labelImages = {}
        self.Clear()

    def Clear(self):
        self.samples = []
        self.labels = None
        # pausing freezes the view; samples keep being recorded underneath
        self.paused = False
        self.frozenAt = None

    @property
    def pauseRect(self):
        return pygame.Rect(self.closeRect.left - 64, self.rect.top + 2, 28, 28)

    @property
    def clearRect(self):
        return pygame.Rect(self.closeRect.left - 34, self.rect.top + 2, 28, 28)

    def Buttons(self):
        return {'pause': self.pauseRect, 'clear': self.clearRect, 'close': self.closeRect}

    def Click(self, pos):
        name = super().Click(pos)
        if name == 'pause':
            self.paused = not self.paused
            self.frozenAt = time.monotonic() if self.paused else None
            return None
        if name == 'clear':
            if self.samples:
                self.samples = [[time.monotonic()] + self.samples[-1][1:]]
            return None
        return name

    def DrawButton(self, screen, name, rect):
        if name == 'pause':
            screen.blit(self.icons['PLAY' if self.paused else 'PAUSE'], self.icons['PAUSE'].get_rect(center=rect.center))
        elif name == 'clear':
            screen.blit(self.icons['CLEAR'], self.icons['CLEAR'].get_rect(center=rect.center))
        else:
            super().DrawButton(screen, name, rect)

    def Add(self, samples):
        for sample in samples:
            labels = [label for label, value in sample[1]]
            if labels != self.labels:
                # parts were added or removed: start over
                self.labels = labels
                self.samples = []
            self.samples.append(sample)

    def RowHeight(self):
        rows = max(len(self.labels or []), 1)
        return max(44, min(80, (self.body.height - 8) // rows))

    def ContentHeight(self):
        return len(self.labels or []) * self.RowHeight() + 8

    def Label(self, text):
        if text not in self.labelImages:
            self.labelImages[text] = self.font.render(text, True, BLACK)
        return self.labelImages[text]

    def DrawBody(self, screen, view):
        if not self.samples:
            self.DrawMessage(screen, view, 'Add switches, lights or clocks to see them change over time.')
            return
        now = self.frozenAt if self.paused else time.monotonic()
        # forget samples that have scrolled off the right edge
        visibleSeconds = view.width / self.PIXELS_PER_SECOND
        while len(self.samples) > 1 and now - self.samples[1][0] > visibleSeconds:
            self.samples.pop(0)
        rowHeight = self.RowHeight()
        counts = self.samples[-1][2]
        visible = [sample for sample in self.samples if sample[0] <= now]
        for row, label in enumerate(self.labels):
            top = view.top + 4 + row * rowHeight - int(self.scroll)
            if row and row in (counts[0], counts[0] + counts[1]):
                # between switches, lights and clocks
                pygame.draw.line(screen, (100, 100, 100), (view.left, top), (view.right, top), 3)
            elif row:
                pygame.draw.line(screen, (225, 225, 225), (view.left, top), (view.right, top), 1)
            self.DrawTrace(screen, view, row, visible, now, top, rowHeight)
            image = self.Label(label)
            screen.fill(WHITE, (view.left + 6, top + 4, image.get_width() + 6, image.get_height() + 2))
            screen.blit(image, (view.left + 9, top + 5))

    def DrawTrace(self, screen, view, row, samples, now, top, rowHeight):
        """One signal: high when on (green), low when off (red), in the middle
        when unknown (grey), with a line at each change."""
        high, low = top + rowHeight * 0.42, top + rowHeight - 8
        def Level(value):
            if value is None:
                return (high + low) / 2, GREY
            return (high, GREEN) if value else (low, RED)

        # merge consecutive samples where this signal didn't change
        runs = []
        for sample in samples:
            value = sample[1][row][1]
            if not runs or runs[-1][1] != value:
                runs.append([sample[0], value])
        previous = None
        for index, (start, value) in enumerate(runs):
            end = runs[index + 1][0] if index + 1 < len(runs) else now
            left = view.left + int((now - end) * self.PIXELS_PER_SECOND)
            right = view.left + int((now - start) * self.PIXELS_PER_SECOND)
            y, color = Level(value)
            pygame.draw.rect(screen, color, (left, int(y) - 4, max(1, right - left), 8))
            if previous is not None and abs(previous - y) > 4:
                pygame.draw.line(screen, color, (right, int(previous)), (right, int(y)), 2)
            previous = y
