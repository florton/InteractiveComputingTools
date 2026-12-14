"""Saving and loading circuits (.logic files)."""
import io
import pickle
from circuit import ToSaveData, FromSaveData

FILE_TYPES = [('Interactive Logic circuit', '*.logic'), ('All files', '*.*')]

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

def CircuitToBytes(circuit):
    # protocol 2 keeps files loadable by the original Python 2 version
    return pickle.dumps(ToSaveData(circuit), protocol=2)

def BytesToCircuit(data):
    # latin1 lets Python 3 read files saved by the Python 2 version
    return FromSaveData(CircuitUnpickler(io.BytesIO(data), encoding='latin1').load())

def WriteCircuit(circuit, filename):
    with open(filename, 'wb') as f:
        f.write(CircuitToBytes(circuit))

def ReadCircuit(filename):
    with open(filename, 'rb') as f:
        return BytesToCircuit(f.read())

# ---------- desktop file dialogs ----------

def AskFilename(save):
    """Ask for a file name with a Tk dialog, then tear Tk down again."""
    import tkinter
    from tkinter import filedialog
    root = tkinter.Tk()
    root.withdraw()
    root.attributes('-topmost', True)
    try:
        if save:
            return filedialog.asksaveasfilename(parent=root, defaultextension='.logic', filetypes=FILE_TYPES)
        return filedialog.askopenfilename(parent=root, defaultextension='.logic', filetypes=FILE_TYPES)
    finally:
        root.destroy()

def SaveCircuit(circuit):
    """Ask where to save. Returns the file name, or None if cancelled."""
    filename = AskFilename(save=True)
    if not filename:
        return None
    WriteCircuit(circuit, filename)
    return filename

def LoadCircuit():
    """Ask which file to open. Returns (circuit, file name), or None if cancelled."""
    filename = AskFilename(save=False)
    if not filename:
        return None
    return ReadCircuit(filename), filename
