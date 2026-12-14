"""Pop-out windows (truth table, timing diagram) and the background work
behind truth tables.

Every pop-out window is its own process, so it runs on its own CPU core and
can't slow the editor down. They are always "spawned" (a fresh interpreter),
never "forked": a forked child inherits the parent's open SDL/X11 display
connection, which breaks windows on Linux. Windows can only spawn, so this
makes every OS behave the same way.
"""
import os
os.environ.setdefault('PYGAME_HIDE_SUPPORT_PROMPT', '1')
import time
import multiprocessing
import pygame
from logic import TruthRows, Text

mpContext = multiprocessing.get_context('spawn')
ASSETS = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'gatePics')

white = 255, 255, 255
black = 0, 0, 0
red = 255, 0, 0
green = 0, 255, 0
grey = 150, 150, 150

def StartWindow(target, *args):
    process = mpContext.Process(target=target, args=args, daemon=True)
    process.start()
    return process

# ---------- truth tables ----------

MAX_TRUTH_TABLE_SWITCHES = 16
# Below this much work (rows x parts) a truth table is quicker to work out
# right here than to hand to other processes
INLINE_WORK = 200_000

class TruthTableJob:
    """Works out a truth table, split across CPU cores when it is big.
    `getPool` gives a process pool; it is only called when one is needed."""
    def __init__(self, netlist, getPool, inlineWork=INLINE_WORK):
        self.rowCount = 2 ** len(netlist['switches'])
        work = self.rowCount * max(1, len(netlist['parts']))
        self.futures = []
        self.rows = None
        if work <= inlineWork:
            self.rows = TruthRows(netlist, 0, self.rowCount)
        else:
            pool = getPool()
            chunks = (os.cpu_count() or 2) * 4
            size = -(-self.rowCount // chunks)
            self.futures = [pool.submit(TruthRows, netlist, start, min(start + size, self.rowCount))
                            for start in range(0, self.rowCount, size)]

    @property
    def parallel(self):
        return bool(self.futures)

    def Done(self):
        return self.rows is not None or all(future.done() for future in self.futures)

    def Rows(self):
        """Light values per row (raises if a worker failed)."""
        if self.rows is None:
            self.rows = [row for future in self.futures for row in future.result()]
        return self.rows

def ShowTruthTable(switchLabels, lightLabels, rows):
    outputs = [''.join(Text(value) for value in row) for row in rows]
    return StartWindow(TruthTableWindow, switchLabels, lightLabels, outputs)

def TruthTableWindow(switchLabels, lightLabels, outputs):
    pygame.init()
    pygame.display.set_caption('Truth Table')
    font = pygame.font.Font(None, 30)
    clock = pygame.time.Clock()

    rowHeight, headerHeight, barWidth = 30, 40, 20
    labels = switchLabels + lightLabels
    columnWidths = [max(font.size(label)[0], font.size('0')[0]) + 16 for label in labels]
    columnX = [10 + sum(columnWidths[:i]) + (20 if i >= len(switchLabels) else 0) for i in range(len(labels))]
    dividerX = columnX[len(switchLabels)] - 12 if lightLabels else None
    tableWidth = columnX[-1] + columnWidths[-1] + 10 + barWidth
    rowCount = len(outputs)
    switchCount = len(switchLabels)
    contentHeight = headerHeight + rowCount * rowHeight

    screen = pygame.display.set_mode((max(tableWidth, 200), min(contentHeight, 520)), pygame.RESIZABLE)
    headers = [font.render(label, True, black) for label in labels]
    digits = {text: font.render(text, True, black) for text in '01X'}
    scroll = 0
    dragOffset = None

    while True:
        width, height = screen.get_size()
        maxScroll = max(0, contentHeight - height)
        scroll = min(max(0, scroll), maxScroll)
        barHeight = height if not maxScroll else max(20, height * height // contentHeight)
        barTop = 0 if not maxScroll else int(scroll * (height - barHeight) / maxScroll)
        bar = pygame.Rect(width - barWidth, barTop, barWidth, barHeight)

        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                pygame.quit()
                return
            if event.type == pygame.VIDEORESIZE:
                screen = pygame.display.set_mode(event.size, pygame.RESIZABLE)
            if event.type == pygame.MOUSEWHEEL:
                scroll -= event.y * rowHeight * 3
            if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1 and bar.collidepoint(event.pos):
                dragOffset = event.pos[1] - bar.top
            if event.type == pygame.MOUSEBUTTONUP and event.button == 1:
                dragOffset = None
            if event.type == pygame.MOUSEMOTION and dragOffset is not None and height > barHeight:
                scroll = (event.pos[1] - dragOffset) * maxScroll / (height - barHeight)

        screen.fill(white)
        # only the rows that are on screen
        first = int(scroll // rowHeight)
        last = min(rowCount, first + height // rowHeight + 2)
        for row in range(first, last):
            y = headerHeight + row * rowHeight - int(scroll)
            if row % 2 == 0:
                pygame.draw.rect(screen, (200, 200, 200), (0, y, width, rowHeight))
            values = format(row, '0%db' % switchCount) if switchCount else ''
            values += outputs[row]
            for column, text in enumerate(values):
                image = digits[text]
                screen.blit(image, (columnX[column] + (columnWidths[column] - image.get_width()) // 2, y + 5))

        screen.fill(white, (0, 0, width, headerHeight))
        for column, image in enumerate(headers):
            screen.blit(image, (columnX[column] + (columnWidths[column] - image.get_width()) // 2, 10))
        pygame.draw.line(screen, black, (0, headerHeight), (width, headerHeight), 4)
        if dividerX:
            pygame.draw.line(screen, black, (dividerX, 0), (dividerX, height), 4)
        pygame.draw.rect(screen, (100, 100, 100), (width - barWidth, 0, barWidth, height))
        pygame.draw.rect(screen, (60, 60, 60), bar)

        pygame.display.flip()
        clock.tick(60)

# ---------- timing diagram ----------

def OpenTimingDiagram():
    """Returns the window's process and the pipe to send it samples on."""
    parentEnd, childEnd = mpContext.Pipe()
    process = StartWindow(TimingWindow, childEnd)
    childEnd.close()
    return process, parentEnd

def TimingWindow(mainProgram):
    """Shows samples from the simulator: [time, [(label, value), ...], counts].
    The present is at the left edge and history scrolls right."""
    pygame.init()
    pygame.display.set_caption('Timing Diagram')
    flags = pygame.RESIZABLE
    screen = pygame.display.set_mode((600, 300), flags)
    pixelsPerSecond = 30
    rowHeight = 80
    font = pygame.font.Font(None, 30)
    clock = pygame.time.Clock()

    playButton = pygame.image.load(os.path.join(ASSETS, 'PLAY.png'))
    pauseButton = pygame.image.load(os.path.join(ASSETS, 'PAUSE.png'))
    clearButton = pygame.image.load(os.path.join(ASSETS, 'CLEAR.png'))
    playRect, clearRect = playButton.get_rect(), clearButton.get_rect()

    samples = []
    labels = None
    labelImages = []
    # Pausing freezes the view; samples keep being recorded underneath
    paused = False
    nowTime = time.monotonic()

    while True:
        width, height = screen.get_size()
        playRect.midtop = width // 2 - 15, 0
        clearRect.midtop = width // 2 + 15, 0

        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                mainProgram.close()
                pygame.quit()
                return
            if event.type == pygame.VIDEORESIZE:
                screen = pygame.display.set_mode(event.size, flags)
            if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                if playRect.collidepoint(event.pos):
                    paused = not paused
                if clearRect.collidepoint(event.pos) and samples:
                    samples = [[time.monotonic()] + samples[-1][1:]]

        try:
            while mainProgram.poll():
                for sample in mainProgram.recv():
                    newLabels = [label for label, value in sample[1]]
                    if newLabels != labels:
                        # parts were added or removed: start over, sized to fit
                        labels = newLabels
                        labelImages = [font.render(label, True, black) for label in labels]
                        samples = []
                        screen = pygame.display.set_mode((width, max(len(labels), 1) * rowHeight + 30), flags)
                    samples.append(sample)
        except (EOFError, OSError):
            # the main program has gone away
            pygame.quit()
            return

        if not paused:
            nowTime = time.monotonic()

        # forget samples that have scrolled off the right edge
        width, height = screen.get_size()
        visibleSeconds = width / pixelsPerSecond
        while len(samples) > 1 and nowTime - samples[1][0] > visibleSeconds:
            samples.pop(0)

        screen.fill(white)
        screen.blit(playButton if paused else pauseButton, playRect)
        screen.blit(clearButton, clearRect)

        if samples:
            counts = samples[-1][2]
            for row, image in enumerate(labelImages):
                screen.blit(image, (10, rowHeight * row + 20))
                if row and (row == counts[0] or row == counts[0] + counts[1]):
                    pygame.draw.line(screen, (100, 100, 100), (0, rowHeight * row + 13), (width, rowHeight * row + 13), 4)
            visible = [sample for sample in samples if sample[0] <= nowTime]
            for row in range(len(labels)):
                DrawTrace(screen, row, visible, nowTime, pixelsPerSecond, rowHeight)

        pygame.display.flip()
        clock.tick(60)

def DrawTrace(screen, row, samples, nowTime, pixelsPerSecond, rowHeight):
    """One signal: a bar high up when on, low down when off, in the middle
    (grey) when unknown, with a line at each change."""
    def Level(value):
        if value is None:
            return rowHeight * (row + 1) - 15, grey
        return (rowHeight * (row + 1) - 30, green) if value else (rowHeight * (row + 1), red)

    # merge consecutive samples where this signal didn't change
    runs = []
    for sample in samples:
        value = sample[1][row][1]
        if not runs or runs[-1][1] != value:
            runs.append([sample[0], value])
    previous = None
    for index, (start, value) in enumerate(runs):
        end = runs[index + 1][0] if index + 1 < len(runs) else nowTime
        left = int((nowTime - end) * pixelsPerSecond)
        right = int((nowTime - start) * pixelsPerSecond)
        y, color = Level(value)
        pygame.draw.rect(screen, color, (left + 2, y - 5, max(1, right - left), 10))
        if previous is not None and abs(previous - y) > 10:
            pygame.draw.line(screen, color, (right + 1, previous), (right + 1, y), 2)
        previous = y
