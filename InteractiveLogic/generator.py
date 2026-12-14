import os
os.environ.setdefault('PYGAME_HIDE_SUPPORT_PROMPT', '1')
import sys, time
import multiprocessing
import pygame
from pygame.locals import *
from gates import BuildTree

#Extra code for PyInstaller building
if getattr(sys, 'frozen', False):
    application_path = sys._MEIPASS
else:
    application_path = os.path.dirname(os.path.abspath(__file__))

def AssetPath(name):
    return os.path.join(application_path, "gatePics", name)

# Every pop-out window is its own pygame process. Always "spawn" them (a fresh
# interpreter), never "fork": a forked child inherits the parent's open
# SDL/X11 display connection, which breaks windows on Linux. Windows can only
# spawn, so this makes every OS behave the same way.
mpContext = multiprocessing.get_context('spawn')

white = 255, 255, 255
black = 0,0,0
red = 255,0,0
green = 0,255,0
blue = 0,0,255

# Truth tables bigger than this would take long to build and can't be read
MAX_TRUTH_TABLE_SWITCHES = 12

def StartWindow(target, *args):
    newProcess = mpContext.Process(target=target, args=args, daemon=True)
    newProcess.start()
    return newProcess

def FlipSwitches(order,switches):
    for x in range(len(switches)):
        switches[x][4] = True if order[x] == '1' else False
    return switches

def TruthTableError(error):
    return StartWindow(LoadErrorWindow, error)

def LoadErrorWindow(error):
    pygame.init()
    pygame.display.set_caption("Error")

    font=pygame.font.Font(AssetPath("freesansbold.ttf"), 20)
    errorLine = font.render(error, True, black)
    screen=pygame.display.set_mode((errorLine.get_width()+20, 50))
    clock = pygame.time.Clock()

    while True:
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                pygame.quit()
                return
        screen.fill(white)
        screen.blit(errorLine, (10, 15))
        pygame.display.flip()
        clock.tick(20)

def LoadTruthWindow(inputs, outputs, ids):
    pygame.init()
    pygame.display.set_caption("Truth Table")

    rowHeight = 30
    headerHeight = 40
    halfWidth = len(inputs[0])*28
    width = halfWidth+len(outputs[0])*28 +65
    contentHeight = headerHeight + len(inputs)*rowHeight
    height = min(contentHeight, 520)
    screen=pygame.display.set_mode((width,height))
    font=pygame.font.Font(None,30)
    clock = pygame.time.Clock()

    #Build every row's text once
    rowStrings = []
    for x in range(len(inputs)):
        outputString = "   "
        for y in inputs[x]:
            outputString += y + "   "
        outputString+= "   "
        for z in outputs[x]:
            outputString += str(z) + "   "
        rowStrings.append(outputString)

    firstLine = "  "
    for input in ids[0]:
        firstLine += "S"+str(input)+" "
    firstLine += "   "
    for output in ids[1]:
        firstLine += "L"+str(output)+ " "
    first = font.render(firstLine, True, black)

    #Scrolling
    maxScroll = max(0, contentHeight - height)
    scrollHeight = 0
    barHeight = max(20, height * height // contentHeight)
    dragOffset = None

    def ScrollTo(value):
        return min(max(0, value), maxScroll)

    while True:
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                pygame.quit()
                return
            barTop = 0 if not maxScroll else scrollHeight * (height-barHeight) / maxScroll
            barRect = Rect(width-20, int(barTop), 20, barHeight)
            if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1 and barRect.collidepoint(event.pos):
                dragOffset = event.pos[1] - barRect.top
            if event.type == pygame.MOUSEBUTTONUP and event.button == 1:
                dragOffset = None
            if event.type == pygame.MOUSEMOTION and dragOffset is not None and height > barHeight:
                scrollHeight = ScrollTo((event.pos[1]-dragOffset) * maxScroll / (height-barHeight))
            if event.type == pygame.MOUSEWHEEL:
                scrollHeight = ScrollTo(scrollHeight - event.y*rowHeight)

        screen.fill(white)

        #Draw each visible I/O line
        firstRow = int(scrollHeight // rowHeight)
        lastRow = min(len(inputs), firstRow + height // rowHeight + 2)
        for x in range(firstRow, lastRow):
            currentHeight = rowHeight*x+headerHeight+5 - scrollHeight
            # Alternating background bars
            backgroundColor = (200, 200, 200) if x % 2 == 0 else white
            pygame.draw.rect(screen, backgroundColor, (0,currentHeight-5,width,rowHeight))
            line = font.render(rowStrings[x], True, black)
            screen.blit(line, (0, currentHeight))

        #Draw I/O Labels
        screen.fill(white, Rect(0, 0, width, headerHeight) )
        screen.blit(first, (0, 10))

        #Draw lines & scroll bar
        pygame.draw.line(screen, black, (0, 40), (width,40), 4)
        pygame.draw.line(screen, black, (halfWidth+28, 0) ,(halfWidth+28, height) ,4)

        pygame.draw.rect(screen, (100, 100, 100), Rect(width-20, 0, 20, height))
        barTop = 0 if not maxScroll else scrollHeight * (height-barHeight) / maxScroll
        pygame.draw.rect(screen, (60, 60, 60), Rect(width-20, int(barTop), 20, barHeight))

        pygame.display.flip()
        clock.tick(60)

def GenerateTruthTable(loadedLights,loadedSwitches,loadedLines):
    if len(loadedSwitches) > MAX_TRUTH_TABLE_SWITCHES:
        return TruthTableError("Truth tables are limited to %d switches" % MAX_TRUTH_TABLE_SWITCHES)

    #save current switch states
    oldSwitches = [switch[4] for switch in loadedSwitches]

    inputs = []
    outputs = []
    ids = [[input[5] for input in loadedSwitches],[output[5] for output in loadedLights]]
    switchNum = len(loadedSwitches)

    try:
        #try simulating all switch combinations
        for x in range(2**switchNum):
            outputs.append([])
            y = bin(x)[2:].zfill(switchNum)
            FlipSwitches(y,loadedSwitches)
            inputs.append(list(y))
            for light in loadedLights:
                result = BuildTree(light,loadedLines)
                if result is None:
                    return TruthTableError("Loop detected, cannot generate truth table")
                outputs[x].append(int(result))
    finally:
        #put switches back where they were, even when a loop was found
        for x in range(len(loadedSwitches)):
            loadedSwitches[x][4] = oldSwitches[x]

    #open truth table window in a new process
    return StartWindow(LoadTruthWindow, inputs, outputs, ids)

# What the main program sends to the timing window: plain data only (pygame
# images can't be sent to another process).
# [timestamp, [(label, on/off), ...], [inputCount, outputCount, clockCount]]
# The timestamp is time.monotonic(), which is the same clock in every process.
def TimingSample(loadedSwitches, loadedClocks, loadedLights):
    inputs = [("S"+str(switch[5]),bool(switch[4])) for switch in loadedSwitches]
    clocks = [("C"+str(clock[5]),bool(clock[4])) for clock in loadedClocks]
    outputs = [("L"+str(light[5]),bool(light[4])) for light in loadedLights]
    return [time.monotonic(), inputs+outputs+clocks, [len(inputs),len(outputs),len(clocks)]]

def GenerateTimingDiagram():
    #open timing window in a new process
    parentConnection, childConnection = mpContext.Pipe()
    newProcess = StartWindow(LoadTimingWindow, childConnection)
    childConnection.close()
    return newProcess,parentConnection

def LoadTimingWindow(mainProgram):
    pygame.init()
    pygame.display.set_caption("Timing Diagram")
    width, height = 600,300
    screen=pygame.display.set_mode((width, height),HWSURFACE|DOUBLEBUF|RESIZABLE)
    defaultWidth = 600
    timeOnScreen = 20
    pixelsPerSecond = defaultWidth/timeOnScreen
    font=pygame.font.Font(None,30)
    clock = pygame.time.Clock()

    playButton = pygame.image.load(AssetPath("PLAY.png"))
    pauseButton = pygame.image.load(AssetPath("PAUSE.png"))
    playPauseButtonRect = playButton.get_rect()

    clearButton = pygame.image.load(AssetPath("CLEAR.png"))
    clearButtonRect = clearButton.get_rect()

    #Each datapoint is a sample from the main program (see TimingSample)
    dataPoints = []
    labels = None
    # Pausing freezes the view; samples keep being recorded underneath
    isPaused = False
    nowTime = time.monotonic()

    while True:
        width, height = screen.get_size()
        playPauseButtonRect.midtop = width//2 - 15, 0
        clearButtonRect.midtop = width//2 + 15, 0

        #Handle window close, resize & button clicks
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                mainProgram.close()
                pygame.quit()
                return
            if event.type == pygame.VIDEORESIZE:
                screen=pygame.display.set_mode(event.size,HWSURFACE|DOUBLEBUF|RESIZABLE)
            if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                if playPauseButtonRect.collidepoint(event.pos):
                    isPaused = not isPaused
                if clearButtonRect.collidepoint(event.pos) and dataPoints:
                    dataPoints = [[time.monotonic()] + dataPoints[-1][1:]]

        #Get every sample the main program has sent
        try:
            while mainProgram.poll():
                sample = mainProgram.recv()
                newLabels = [label for label, value in sample[1]]
                if newLabels != labels:
                    #Components were added or removed: start over at the right size
                    labels = newLabels
                    dataPoints = []
                    height = max(len(labels),1)*80+30
                    screen=pygame.display.set_mode((width,height),HWSURFACE|DOUBLEBUF|RESIZABLE)
                dataPoints.append(sample)
        except (EOFError, OSError):
            #main program has gone away
            pygame.quit()
            return

        if not isPaused:
            nowTime = time.monotonic()

        #Forget samples that have scrolled off the right edge
        visibleSeconds = width / pixelsPerSecond
        while len(dataPoints) > 1 and nowTime - dataPoints[1][0] > visibleSeconds:
            dataPoints.pop(0)

        #Draw lines & labels
        screen.fill(white)

        if isPaused:
            screen.blit(playButton,playPauseButtonRect)
        else:
            screen.blit(pauseButton,playPauseButtonRect)

        screen.blit(clearButton, clearButtonRect)

        if not dataPoints:
            pygame.display.flip()
            clock.tick(60)
            continue

        counts = dataPoints[-1][2]
        for x in range(len(dataPoints[-1][1])):
            label = font.render(dataPoints[-1][1][x][0], True, black)
            screen.blit(label, (10, (80*x)+20 ))
            if x == counts[0] or x == counts[0]+counts[1]:
                pygame.draw.line(screen, (100, 100, 100), (0,(80*x)+13), (width,(80*x)+13), 4)

        #Each sample lasts until the next one (the newest lasts until now).
        #The present is at the left edge and history scrolls right.
        endTimes = [dataPoint[0] for dataPoint in dataPoints[1:]] + [nowTime]
        previousRects = {}
        for dataPoint, endTime in zip(dataPoints, endTimes):
            if dataPoint[0] > nowTime:
                #recorded while paused, after the frozen view
                break
            startX = (nowTime-dataPoint[0])*pixelsPerSecond
            endX = (nowTime-endTime)*pixelsPerSecond
            #For each input, output or clock
            for i, (name, value) in enumerate(dataPoint[1]):
                color = green if value else red
                linePos = 80*(i+1) if not value else 80*(i+1)-30

                #Draw Green/Red Bars
                lineThickness = 10
                top = linePos-(lineThickness//2)
                lineRect = Rect(int(endX)+2, top, max(1, int(startX)-int(endX)), lineThickness)
                pygame.draw.rect(screen, color, lineRect)

                #Draw Red/Green Transition Lines
                if i in previousRects:
                    previous = previousRects[i]
                    if abs(previous.top - lineRect.top) > 15:
                        lineColor = red if value else green
                        lineX = lineRect.right - 1
                        pygame.draw.line(screen, lineColor, (lineX, previous.centery), (lineX, lineRect.centery), 2)

                previousRects[i] = lineRect

        pygame.display.flip()
        clock.tick(60)
