import types
import unittest
from unittest.mock import MagicMock,patch
from portal_shortcuts import PortalShortcuts


class PortalTests(unittest.TestCase):
    def setUp(self):
        self.dbus=types.SimpleNamespace(Interface=lambda *args:self.interface,
            Dictionary=lambda value,**kwargs:value,Array=lambda value,**kwargs:value,
            Struct=lambda value,**kwargs:value,ObjectPath=str)
        self.interface=MagicMock();self.bus=MagicMock();self.bus.get_unique_name.return_value=':1.234'
        self.loop=MagicMock()
        self.patch=patch.dict('sys.modules',{'dbus':self.dbus});self.patch.start();self.addCleanup(self.patch.stop)
        self.portal=PortalShortcuts(self.bus,self.loop)

    def test_request_subscribes_before_call_and_session_binding(self):
        self.portal.start()
        receiver=self.bus.add_signal_receiver.call_args
        self.assertTrue(receiver.kwargs['path'].startswith('/org/freedesktop/portal/desktop/request/1_234/ukijiten_'))
        self.interface.CreateSession.assert_called_once()
        receiver.args[0](0,{'session_handle':'/session/test'})
        call=self.interface.BindShortcuts.call_args
        self.assertEqual(call.args[0],'/session/test')
        self.assertEqual([shortcut[0] for shortcut in call.args[1]],['lookup','focus'])
        self.portal.close()
        self.interface.Close.assert_called_once()

    def test_rejection_and_activation_token(self):
        self.portal.start()
        self.bus.add_signal_receiver.call_args.args[0](1,{})
        self.loop.quit.assert_called_once()
        self.portal.session='/session/test'
        with patch('portal_shortcuts.launch') as launch:
            self.portal.activated('/other','lookup',0,{})
            launch.assert_not_called()
            self.portal.activated('/session/test','lookup',0,{'activation_token':'token'})
            launch.assert_called_once_with('lookup','token')
