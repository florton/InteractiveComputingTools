import datetime
import pickle
import time
import tkinter
from tkinter import filedialog
import pygame

FILE_TYPES = [('Interactive Logic circuit', '*.logic'), ('All files', '*.*')]

# Ask for a file name with a Tk dialog, then tear Tk down again so a hidden
# root window isn't leaked on every save/load
def AskFilename(save):
    root = tkinter.Tk()
    root.withdraw()
    root.attributes('-topmost', True)
    try:
        if save:
            return filedialog.asksaveasfilename(parent=root, defaultextension='.logic', filetypes=FILE_TYPES)
        return filedialog.askopenfilename(parent=root, defaultextension='.logic', filetypes=FILE_TYPES)
    finally:
        root.destroy()

# Save files are pickles. A pickle can run code when it is loaded, so only the
# few types a circuit actually contains are allowed: a shared .logic file
# can't run anything on the machine that opens it.
ALLOWED_GLOBALS = {
    ('pygame', '__rect_constructor'),
    ('pygame.rect', 'Rect'),
    ('pygame', 'Rect'),
    ('datetime', 'datetime'),
}

class CircuitUnpickler(pickle.Unpickler):
    def find_class(self, module, name):
        if (module, name) in ALLOWED_GLOBALS:
            return super().find_class(module, name)
        raise pickle.UnpicklingError("Not a circuit file (contains %s.%s)" % (module, name))

def SaveGame(loadedGates,loadedLines,loadedSwitches,loadedLights,loadedClocks,loadedNodes):
    #gateData =  [None, rect, gate_name_string, [(input_connection_name, id),...], on/off, id]
    gatesData = []
    for gate in loadedGates:
        gatesData.append( [None,gate[1],gate[2],[],gate[4],gate[5]])

    #lineData = [[start_target_anchor, (start_target_name, id) , start_coords],
    #[end_target_anchor, (end_target_name, id), end_coords],"LINE",id,on/off,[nodes]]
    linesData = []
    for line in loadedLines:
        #skip a line that is still being drawn
        if line[0][1] is None or line[1][1] is None:
            continue
        nodes = [node[5] for node in line[5]]
        linesData.append([[],[],line[2],line[3],line[4], nodes])
        linesData[-1][0] = [line[0][0],(line[0][1][2],line[0][1][5]),line[0][2]]
        linesData[-1][1] = [line[1][0],(line[1][1][2],line[1][1][5]),line[1][2]]

    #switchData =  [None, rect, "SWITCH" , [dummy_array],on/off, id]
    switchData = [[None]+switch[1:] for switch in loadedSwitches]

    #lightsData = [None, rect, "LIGHT", [(input_connection_name, id),...],on/off, id]
    lightsData = []
    for light in loadedLights:
        lightsData.append([None,light[1],light[2],[],light[4],light[5]])

    #clocksData = [None, rect, "CLOCK", [dummy_array], on/off, id, freq, timestamp]
    #(the timestamp is only meaningful while running, so it is not kept)
    clocksData = [[None]+clock[1:7]+[None] for clock in loadedClocks]

    nodesData = [[None]+node[1:] for node in loadedNodes]

    saveData = [gatesData,linesData,switchData,lightsData,clocksData,nodesData]

    filename = AskFilename(save=True)
    if filename:
        with open(filename, "wb") as f:
            # protocol 2 keeps files loadable by the old Python 2 version
            pickle.dump(saveData, f, protocol=2)

def lookupComponent(name, componentId,switchData,clocksData,gatesData,lightsData):
    if name == 'SWITCH':
        candidates = switchData
    elif name == 'LIGHT':
        candidates = lightsData
    elif name == 'CLOCK':
        candidates = clocksData
    else:
        candidates = [gate for gate in gatesData if gate[2] == name]
    for component in candidates:
        if component[5] == componentId:
            return component
    raise ValueError("Line connects to missing %s %s" % (name, componentId))

def LoadGame(switchOn,switchOff,lightOn,lightOff,clockComponent,gatePics,nodePic):
    gateNames = ['AND','OR','NOT','NOR','NAND','XOR','XNOR']

    filename = AskFilename(save=False)
    if not filename:
        return None

    with open(filename, "rb") as f:
        # latin1 lets Python 3 read files saved by the Python 2 version
        loadData = CircuitUnpickler(f, encoding='latin1').load()

    #switches
    switchData = [[switchOn if switch[4] else switchOff]+switch[1:] for switch in loadData[2]]
    #clocks (restart their timers now)
    clocksData = [[clockComponent]+clock[1:7]+[time.monotonic()] for clock in loadData[4]]
    #gates
    gatesData = [[gatePics[gateNames.index(gate[2])]] +gate[1:] for gate in loadData[0]]
    #lights
    lightsData = [[lightOn if light[4] else lightOff]+light[1:] for light in loadData[3]]
    #nodes
    nodesData = [[nodePic]+node[1:] for node in loadData[5]]
    #lines
    linesData = []
    for line in loadData[1]:
        #startTarget
        name1, id1 = line[0][1]
        startComponent = lookupComponent(name1,id1,switchData,clocksData,gatesData,lightsData)
        #endTarget
        name2, id2 = line[1][1]
        endComponent = lookupComponent(name2,id2,switchData,clocksData,gatesData,lightsData)
        line[0][1] = startComponent
        line[1][1] = endComponent

        line[5] = [next(node for node in nodesData if node[5] == nodeID) for nodeID in line[5]]

        linesData.append(line)
        endComponent[3].append(linesData[-1])

    return [gatesData,linesData,switchData,lightsData,clocksData,nodesData]
