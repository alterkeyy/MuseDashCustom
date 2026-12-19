"""Run from the source tree or as the PyInstaller entry point."""

from musedashcustom.__main__ import cli

if __name__ == "__main__":
    raise SystemExit(cli())
