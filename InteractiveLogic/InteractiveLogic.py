"""Interactive Logic: build and simulate logic circuits. Run this file.
(main.py is the same thing for the browser version, built with pygbag.)

    circuit.py    the circuit: parts, wires, nodes, and the save format
    logic.py      gate logic (with unknown values) and truth tables
    simulator.py  real-time, event-driven simulation
    editor.py     the main window
    panels.py     the truth table and timing diagram panels
    saveload.py   .logic files
    webio.py      files and storage in the browser
"""
from editor import Editor

if __name__ == '__main__':
    Editor().Run()
