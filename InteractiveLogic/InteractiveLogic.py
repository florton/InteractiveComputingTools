"""Interactive Logic: build and simulate logic circuits. Run this file.

    circuit.py    the circuit: parts, wires, nodes, and the save format
    logic.py      gate logic (with unknown values) and truth tables
    simulator.py  real-time, event-driven simulation
    editor.py     the main window
    windows.py    the truth table and timing diagram windows
    saveload.py   .logic files
"""
from editor import Editor

if __name__ == '__main__':
    Editor().Run()
