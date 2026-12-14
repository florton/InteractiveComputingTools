"""Entry point for the browser version (pygbag needs this file to be main.py).
On the desktop, run InteractiveLogic.py instead (this works too)."""
import asyncio
# pygbag loads the packages it sees imported here, so name pygame even
# though only editor.py uses it
import pygame
from editor import Editor


async def main():
    await Editor().RunAsync()


asyncio.run(main())
