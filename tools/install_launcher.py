"""Install the launcher for this checkout and Python environment for the current user."""
import argparse
import os
from pathlib import Path
import sys


def exec_arg(path):
    # Desktop entry Exec has a second escaping pass after string unescaping.
    value = str(path)
    if any(c in value for c in '\r\n\0'):
        raise ValueError('The launcher path contains a line break or null character.')
    for char in ('\\', '"', '$', '`'):
        value = value.replace(char, '\\' + char)
    return '"' + value.replace('\\', '\\\\').replace('%', '%%') + '"'


def desktop_entry(root, python):
    icon = str(root / 'assets' / 'ukijiten.svg').replace('\\', '\\\\')
    return f"""[Desktop Entry]
Type=Application
Name=Ukijiten
Comment=Japanese dictionary and screen OCR
Exec={exec_arg(python)} {exec_arg(root / 'ukijiten.py')}
Icon={icon}
Categories=Education;Languages;
Terminal=false
StartupWMClass=Ukijiten
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--replace', action='store_true', help='replace an existing Ukijiten launcher')
    args = parser.parse_args()
    data = Path(os.environ.get('XDG_DATA_HOME', ''))
    if not data.is_absolute():
        data = Path.home() / '.local/share'
    target = data / 'applications/ukijiten.desktop'
    # Keep the venv path, even if its interpreter is a symlink to system Python.
    contents = desktop_entry(Path(__file__).resolve().parents[1], sys.executable)
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists() and target.read_text(encoding='utf-8') != contents and not args.replace:
        parser.error(f'{target} already exists. Use --replace to update it.')
    target.write_text(contents, encoding='utf-8')
    print(target)


if __name__ == '__main__':
    main()
