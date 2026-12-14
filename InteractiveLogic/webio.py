"""Files in the browser (pygbag): download a circuit, pick one to open, and
keep the circuit in the browser's storage between visits.

Under pygbag, `platform.window` is the page's JavaScript `window`. The small
script below adds two helpers to the page; Python calls them and passes data
as base64 text, which crosses between Python and JavaScript safely.
"""
import base64
import json
import sys

WEB = sys.platform == 'emscripten'
STORAGE_KEY = 'interactive-logic-circuit'

HELPERS = r"""
window.interactiveLogicUploaded = '';
window.interactiveLogicPickFile = function () {
    const input = document.createElement('input');
    input.type = 'file';
    input.accept = '.logic';
    input.onchange = async function () {
        const file = input.files[0];
        if (!file) return;
        const bytes = new Uint8Array(await file.arrayBuffer());
        let text = '';
        for (let i = 0; i < bytes.length; i++) text += String.fromCharCode(bytes[i]);
        window.interactiveLogicUploaded = JSON.stringify({name: file.name, data: btoa(text)});
    };
    input.click();
};
window.interactiveLogicDownload = function (name, data) {
    const bytes = Uint8Array.from(atob(data), function (c) { return c.charCodeAt(0); });
    const url = URL.createObjectURL(new Blob([bytes], {type: 'application/octet-stream'}));
    const link = document.createElement('a');
    link.href = url;
    link.download = name;
    document.body.appendChild(link);
    link.click();
    link.remove();
    setTimeout(function () { URL.revokeObjectURL(url); }, 2000);
};
"""

_window = None

def Window():
    """The page's JavaScript window, with the helpers installed."""
    global _window
    if _window is None:
        _window = __import__('platform').window
        _window.eval(HELPERS)
    return _window

def WindowSize():
    """The size of the browser window (in CSS pixels)."""
    window = Window()
    return int(window.innerWidth), int(window.innerHeight)

def RefitCanvas():
    """Have pygbag's page fit the canvas to the window again (after the
    canvas changed size, so it keeps the right shape)."""
    Window().window_resize()

def Download(name, data):
    Window().interactiveLogicDownload(name, base64.b64encode(data).decode('ascii'))

def PickFile():
    """Open the browser's file picker. The file arrives later: see TakePickedFile."""
    Window().interactiveLogicPickFile()

def TakePickedFile():
    """(file name, bytes) once the user has picked a file, else None."""
    window = Window()
    text = str(window.interactiveLogicUploaded or '')
    if not text:
        return None
    window.interactiveLogicUploaded = ''
    picked = json.loads(text)
    return picked['name'], base64.b64decode(picked['data'])

def Store(data):
    Window().localStorage.setItem(STORAGE_KEY, base64.b64encode(data).decode('ascii'))

def Stored():
    text = Window().localStorage.getItem(STORAGE_KEY)
    if not text or str(text) in ('null', 'undefined'):
        return None
    return base64.b64decode(str(text))
