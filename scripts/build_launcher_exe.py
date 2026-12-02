#!/usr/bin/env python3
"""
Build d187_launcher_v2.py into a standalone Windows .exe via PyInstaller.
Run from the project root:
    python scripts/build_launcher_exe.py

Output: dist/CPMStrikeLauncher.exe  (single-file, no console window)
"""
import os
import subprocess
import sys

SCRIPT_DIR  = os.path.dirname(os.path.abspath(__file__))
PROJECT_DIR = os.path.dirname(SCRIPT_DIR)
SRC         = os.path.join(SCRIPT_DIR, "d187_launcher_v2.py")
DIST        = os.path.join(PROJECT_DIR, "dist")
WORK        = os.path.join(PROJECT_DIR, "build_tmp")

# Optional icon — place a .ico at assets/icon.ico to embed it
ICON_PATH = os.path.join(PROJECT_DIR, "targets", "district-187", "assets", "launcher_icon.ico")

def main():
    args = [
        sys.executable, "-m", "PyInstaller",
        "--onefile",
        "--windowed",
        "--name", "CPMStrikeLauncher",
        "--distpath", DIST,
        "--workpath", WORK,
        "--specpath", WORK,
        "--clean",
        # Hidden imports needed by customtkinter
        "--hidden-import", "customtkinter",
        "--hidden-import", "PIL",
        "--hidden-import", "PIL._tkinter_finder",
        # Collect all customtkinter data files (themes, images)
        "--collect-all", "customtkinter",
    ]

    if os.path.exists(ICON_PATH):
        args += ["--icon", ICON_PATH]
        print(f"[+] Embedding icon: {ICON_PATH}")
    else:
        print(f"[!] No icon found at {ICON_PATH} — building without icon")
        print("    Place a .ico file there to brand the executable.")

    args.append(SRC)

    print(f"[*] Building {SRC} -> {DIST}/CPMStrikeLauncher.exe")
    result = subprocess.run(args, cwd=PROJECT_DIR)
    if result.returncode == 0:
        exe = os.path.join(DIST, "CPMStrikeLauncher.exe")
        size_mb = os.path.getsize(exe) / 1024 / 1024
        print(f"\n[+] Build successful!")
        print(f"    {exe}  ({size_mb:.1f} MB)")
        print("\nDistribute CPMStrikeLauncher.exe alongside the client-rebirth folder.")
        print("The launcher auto-detects the client path relative to its own location.")
    else:
        print(f"\n[!] Build failed (exit {result.returncode})")
        sys.exit(result.returncode)

if __name__ == "__main__":
    main()
