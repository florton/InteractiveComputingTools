# Interactive Logic

##### Ver: Beta 1.1
##### Created by Flanders Lorton

### Interactive Logic is a python app for creating and modeling simple logic circuits
### The app should be intuitive and simple to use for new and experienced users

## Installing and running
There are no ready-made builds; run it from the source code.

### Steps for installation from source code:
The source in the `InteractiveLogic` folder runs on Python 3 with pygame 2 (tested with Python 3.12 and pygame 2.6 on Windows; written to work the same on Linux and macOS).
(The old `...SourceCode.zip` files are the original Python 2.7 versions.)

1. Install Python 3 https://www.python.org/downloads/
2. From the repository folder, create a virtual environment and install pygame:
   ```
   python -m venv .venv
   .venv\Scripts\python -m pip install -r InteractiveLogic\requirements.txt
   ```
   (on Linux/macOS use `.venv/bin/python` and `/` instead of `\`)
3. Run `Interactive_Logic.bat` in the `InteractiveLogic` folder, or `python InteractiveLogic.py` from inside it

To run the tests (headless, no windows appear): `python -m unittest discover tests` from the `InteractiveLogic` folder.

Circuits saved by the old Python 2 version still load.

### Buttons / Layout

![Instructions](./Readme_Images/help.png)

(The picture shows the older layout: the buttons now sit at the top of the sidebar, with Undo and Redo under Save and Load.)

### Controls
- **Add a part:** drag it out of the gate bar or the sidebar. Drop a part back on either one to delete it.
- **Wires:** click the wire button, then an output and an input (either order). Double-click empty space to add a bend point; click a bend point to branch off that wire. Right-click or Esc to stop wiring.
- **Flip a switch:** click it.
- **Delete:** right-click a part, wire or bend point (hold and sweep to delete several).
- **Undo / Redo:** the sidebar buttons, Ctrl+Z, and Ctrl+Y or Ctrl+Shift+Z. Flipping switches isn't undone.
- **Move around the canvas:** drag with the middle mouse button, or the arrow keys. Home goes back to the start.
- **Save / Load:** the sidebar buttons, or Ctrl+S / Ctrl+O.

### How circuits behave
- **Gates take time.** Every gate reacts 10 ms after its inputs change, and clocks flip at exact times, in real time. The results don't depend on how fast your computer draws the screen.
- **Unknown values (X), shown in orange.** A gate is unknown until its inputs settle, which is how a latch that was never set really behaves. Unknowns spread only where they matter: AND with a 0 input is 0 and OR with a 1 input is 1, whatever the other input is.
- **More than one wire into a gate** gives the gate another input, up to 4 (a 3- or 4-input gate, like real chips). If you click an input that is already used, the wire goes to a free input first. Unused extra inputs disappear when their wire is deleted.
- **Short circuits.** A NOT gate, a light, or a gate that already has 4 inputs can't grow. A second wire there shares the input: if the wires disagree, that's a short circuit. The input gets an orange marker and its value is X. A black dot marks an input with several wires that agree.
- **Unconnected inputs read as 0.**
- **XOR with 3 or 4 inputs** is on when exactly one input is on (Logisim's default), not when an odd number are.
- **Truth tables** go up to 16 switches. Big ones are worked out on all your CPU cores while the editor keeps running. A circuit with a feedback loop (a latch or flip-flop) has no truth table; use the timing diagram instead.
- **Old circuits:** the first version treated several wires on one gate input as OR. Loading gives each of those wires an input of its own, so old circuits work the same. A circuit with 3- or 4-input gates won't open correctly in the original version.

### Full Adder
![FullAdder](./Readme_Images/adder.png)

#### Adder Truth Table
![FullAdderTT](./Readme_Images/adderTT.png)

### J K Flip Flop
![FlipFlop](./Readme_Images/flipflop.png)

#### Flip Flop Timing Diagram
![FlipFlopTG](./Readme_Images/flipflopTG.png)

## Known Issues
- On Windows, the main window can't redraw while you drag it around the screen. When you let go, the simulation catches up on what it missed (up to 5 seconds; anything longer counts as a pause)
- Pausing the timing diagram freezes the view only; recording carries on, and un-pausing jumps back to the present
- On Windows with display scaling above 100%, the windows are scaled up by Windows and look slightly blurry
- The window can't be made smaller than the toolbars need (about 800 x 670)

Please send me a message if you find additional bugs :)

`florton@lion.lmu.edu`
