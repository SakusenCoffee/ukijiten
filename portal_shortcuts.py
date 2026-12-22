"""GlobalShortcuts portal session for desktops without KGlobalAccel."""
import os
import subprocess
import sys
import uuid
from pathlib import Path

SERVICE='org.freedesktop.portal.Desktop'
PATH='/org/freedesktop/portal/desktop'
INTERFACE='org.freedesktop.portal.GlobalShortcuts'


def launch(action, token=''):
    environment=os.environ.copy()
    if token:environment['XDG_ACTIVATION_TOKEN']=str(token)
    root=Path(__file__).resolve().parent
    target=root/('focus_dictionary.py' if action=='focus' else 'ukijiten.py')
    args=[] if action=='focus' else ['--popup']
    subprocess.Popen([sys.executable,str(target),*args],env=environment,start_new_session=True,
                     stdin=subprocess.DEVNULL)


class PortalShortcuts:
    def __init__(self,bus,loop):
        import dbus
        self.dbus,self.bus,self.loop=dbus,bus,loop
        self.session=None
        self.matches=[]
        self.portal=dbus.Interface(bus.get_object(SERVICE,PATH),INTERFACE)
        self.matches.append(bus.add_signal_receiver(self.activated,signal_name='Activated',dbus_interface=INTERFACE,path=PATH))

    def request(self,method,args,options,completed):
        token='ukijiten_'+uuid.uuid4().hex
        sender=self.bus.get_unique_name().lstrip(':').replace('.','_')
        path='/org/freedesktop/portal/desktop/request/'+sender+'/'+token
        def response(code,results):
            match.remove()
            if int(code)!=0:
                print('Global shortcut request was declined or unavailable.',file=sys.stderr)
                self.loop.quit();return
            completed(results)
        match=self.bus.add_signal_receiver(response,signal_name='Response',dbus_interface='org.freedesktop.portal.Request',path=path)
        self.matches.append(match)
        options=self.dbus.Dictionary({**options,'handle_token':token},signature='sv')
        method(*args,options,reply_handler=lambda handle:None,error_handler=self.failed)

    def failed(self,error):
        print('Global shortcuts unavailable:',str(error),file=sys.stderr)
        self.loop.quit()

    def start(self):
        self.request(self.portal.CreateSession,[],{'session_handle_token':'ukijiten_'+uuid.uuid4().hex},self.created)

    def created(self,result):
        self.session=self.dbus.ObjectPath(result['session_handle'])
        shortcuts=self.dbus.Array([
            self.dbus.Struct(('lookup',self.dbus.Dictionary({'description':'Look up a word','preferred_trigger':'CTRL+ALT+z'},signature='sv')),signature='sa{sv}'),
            self.dbus.Struct(('focus',self.dbus.Dictionary({'description':'Focus dictionary search','preferred_trigger':'LOGO+ALT+SHIFT+n'},signature='sv')),signature='sa{sv}')],signature='(sa{sv})')
        self.request(self.portal.BindShortcuts,[self.session,shortcuts,''],{},self.bound)

    def bound(self,result):
        if not result.get('shortcuts'):
            print('No global shortcuts were assigned. Use desktop shortcut settings.',file=sys.stderr)
            self.loop.quit()

    def activated(self,session,action,timestamp,options):
        if str(session)==str(self.session) and str(action) in ('lookup','focus'):
            launch(str(action),options.get('activation_token',''))

    def close(self):
        if self.session:
            self.dbus.Interface(self.bus.get_object(SERVICE,self.session),'org.freedesktop.portal.Session').Close()
        for match in self.matches:match.remove()
