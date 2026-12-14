# Interactive Logic

##### Ver: Beta 1.1
##### Created by Flanders Lorton

### Interactive Logic is a python app for creating and modeling simple logic circuits
### The app should be intuitive and simple to use for new and experienced users

## Installing and running
Currently there are no builds for OSX, Win32, or Linux.

### Windows 64 Bit executable now added for version Beta 1.1!

##### Download `InteractiveLogicBeta1_1Winx64exe.zip`, extract, and run!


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

###### Line tool is active when cursor is a diamond. Right click on white space to cancel.  
![Instructions](./Readme_Images/help.png)

### Full Adder
![FullAdder](./Readme_Images/adder.png)

#### Adder Truth Table
![FullAdderTT](./Readme_Images/adderTT.png)

### J K Flip Flop
![FlipFlop](./Readme_Images/flipflop.png)

#### Flip Flop Timing Diagram
![FlipFlopTG](./Readme_Images/flipflopTG.png)

## Known Issues
- On Windows, dragging the main window pauses the simulation while it is held (clocks stop); the timing diagram shows that pause as it happened
- Pausing the timing diagram freezes the view only; recording carries on, and un-pausing jumps back to the present
- Program resolution is not designed for monitors smaller than 1920x1080 

Please send me a message if you find additional bugs :)

`florton@lion.lmu.edu`
