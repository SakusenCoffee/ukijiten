#!/usr/bin/env python3
"""Reveal Ukijiten, using KWin activation when available."""
import subprocess
import sys
from pathlib import Path


def main():
    # Qt's local socket works on every supported desktop; the running instance
    # reveals its search pane and asks the compositor for activation.
    process=subprocess.Popen([sys.executable,str(Path(__file__).with_name('ukijiten.py')),'--focus'])
    try:process.wait(timeout=2)
    except subprocess.TimeoutExpired:return
    try:
        import dbus
        import uuid
        bus=dbus.SessionBus()
        if not bus.name_has_owner('org.kde.KWin'):return
        scripting=dbus.Interface(bus.get_object('org.kde.KWin','/Scripting'),'org.kde.kwin.Scripting')
        name='focus-ukijiten-'+uuid.uuid4().hex
        identifier=scripting.loadScript(str(Path(__file__).with_suffix('.js')),name,signature='ss')
        if identifier<0:return
        try:dbus.Interface(bus.get_object('org.kde.KWin',f'/Scripting/Script{identifier}'),'org.kde.kwin.Script').run()
        finally:scripting.unloadScript(name)
    except (ImportError, RuntimeError):
        pass
    except Exception as error:
        # Activation may be denied by a compositor; the IPC reveal already worked.
        print('Desktop activation unavailable:',str(error),file=sys.stderr)


if __name__=='__main__':main()
