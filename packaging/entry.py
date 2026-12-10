# PyInstaller entry point for the standalone executable.
import sys

from brightness_controller_linux.init import main

sys.exit(main())
