# Interactive Logic

##### Ver: Beta 1.1
##### Created by Flanders Lorton

### Interactive Logic is a python app for creating and modeling simple logic circuits
### The app should be intuitive and simple to use for new and experienced users

## Installing and running
There are no ready-made builds; run it from the source code.

### Steps for installation from source code:
The source in the `InteractiveLogic` folder runs on Python 3 with pygame-ce, the community edition of pygame (tested with Python 3.12 and pygame-ce 2.5 on Windows; written to work the same on Linux and macOS). The same code runs in a web browser; see below.
(The old `...SourceCode.zip` files are the original Python 2.7 versions.)

1. Install Python 3 https://www.python.org/downloads/
2. From the repository folder, create a virtual environment and install pygame-ce (if plain `pygame` is installed in it, uninstall that first: the two can't share an environment):
   ```
   python -m venv .venv
   .venv\Scripts\python -m pip install -r InteractiveLogic\requirements.txt
   ```
   (on Linux/macOS use `.venv/bin/python` and `/` instead of `\`)
3. Run `Interactive_Logic.bat` in the `InteractiveLogic` folder, or `python InteractiveLogic.py` from inside it

To run the tests (headless, no windows appear): `python -m unittest discover tests` from the `InteractiveLogic` folder.

Circuits saved by the old Python 2 version still load.

### In a web browser
[pygbag](https://pypi.org/project/pygbag/) packs the app to run in a browser (it runs Python itself in WebAssembly). Install it with `.venv\Scripts\python -m pip install pygbag`, then from the repository folder:
- `.venv\Scripts\python -m pygbag --ume_block 0 InteractiveLogic` builds it and serves it at http://localhost:8000
- `.venv\Scripts\python -m pygbag --build InteractiveLogic` only builds it, into `InteractiveLogic/build/web`. Put those files on any static web host (itch.io, GitHub Pages) to share it.

In the browser, Save downloads `circuit.logic`, Load opens the browser's file picker, and your circuit is kept in the browser between visits. Truth tables are worked out on one core there (a big one takes a few seconds, with progress shown).

### Buttons / Layout

![Instructions](./Readme_Images/help.png)

(The picture shows the older layout: the buttons now sit at the top of the sidebar, with Undo and Redo under Save and Load.)

### Controls
- **Add a part:** drag it out of the gate bar or the sidebar. Drop a part back on either one to delete it.
- **Wires:** click the wire button, then an output and an input (either order). Double-click empty space to add a bend point; click a bend point to branch off that wire. Right-click or Esc to stop wiring.
- **Flip a switch:** click it.
- **Number of gate inputs:** scroll over a gate, or point at it and press + / −, for 2, 3 or 4 inputs. Each input takes one wire. Inputs can only be taken away while they have no wire.
- **Clock speed:** scroll over a clock, or point at it and press + / −: 0.1 to 10 Hz, shown next to its name.
- **Truth table and timing diagram:** the two buttons at the bottom of the sidebar open them in a panel on the right (both can be open at once). The truth table follows your edits and highlights the row the switches are set to now. Close a panel with its ×, or the same button. A table too wide for its panel scrolls sideways (Shift+scroll, or its scroll bar).
- **Play through the truth table:** the ▶ button in the truth table's title bar sets the switches to each row in turn, looping at the end. The − and + beside it (or scrolling over them) set the speed, from 0.25x to 8x; 1x is a row a second. The circuit runs live, so you can watch every case light up (and the timing diagram records it). Click any row to set the switches to just that row.
- **Delete:** right-click a part, wire or bend point (hold and sweep to delete several).
- **Undo / Redo:** the sidebar buttons, Ctrl+Z, and Ctrl+Y or Ctrl+Shift+Z. Flipping switches isn't undone.
- **Move around the canvas:** scroll on empty canvas (Shift+scroll goes sideways), drag with the middle mouse button, or use the arrow keys.
- **Zoom:** Ctrl+scroll, or Ctrl + / Ctrl −; Ctrl+0 is full size. Home fits the whole circuit in view, and so does opening one (it fits again if the window changes size, until you move or edit something).
- **Pointer:** a hand where a click does something, a four-way arrow once you are dragging a part or panning, a crosshair while wiring. While wiring, an input or output under the pointer gets a green ring if a click there connects, or a red ring (and a no-entry pointer) if it can't. A part dragged where letting go deletes it is outlined in red.
- **Save / Load:** the sidebar buttons, or Ctrl+S / Ctrl+O.

### How circuits behave
- **Gates take time.** Every gate reacts 10 ms after its inputs change, and clocks flip at exact times, in real time. The results don't depend on how fast your computer draws the screen.
- **Unknown values (X), shown in orange.** A gate is unknown until its inputs settle, which is how a latch that was never set really behaves. Unknowns spread only where they matter: AND with a 0 input is 0 and OR with a 1 input is 1, whatever the other input is.
- **One wire per input**, as on a real chip. For more inputs, give the gate 3 or 4 (above). If you wire into an input that is already used, the wire goes to the nearest free input; if there is none, the wire isn't made and the status line says why. An output can feed any number of inputs.
- **Unconnected inputs read as 0.**
- **XOR with 3 or 4 inputs** is on when exactly one input is on (Logisim's default), not when an odd number are.
- **Truth tables** go up to 16 switches. Big ones are worked out on all your CPU cores while the editor keeps running. A circuit with a feedback loop (a latch or flip-flop) has no truth table; use the timing diagram instead.
- **Old circuits:** the first version treated several wires on one gate input as OR. Loading gives each of those wires an input of its own, so old circuits work the same. Two wires into one light can still come from old files: if they disagree, that's a short circuit, shown with an orange marker and the value X. A circuit with 3- or 4-input gates won't open correctly in the original version.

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
- On Windows with display scaling above 100%, the window is scaled up by Windows and looks slightly blurry
- In a browser window smaller than about 800 x 670, the whole page is shrunk to fit, toolbars included
- In the browser the first visit downloads Python itself, so it takes a few seconds to start
- The window can't be made smaller than the toolbars need (about 800 x 670)

Please send me a message if you find additional bugs :)

`florton@lion.lmu.edu`
