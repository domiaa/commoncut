"""Entry point for the Windows .exe (PyInstaller)."""
import multiprocessing

from commoncut.gui import main

if __name__ == "__main__":
    multiprocessing.freeze_support()
    main()
