"""Only processes of the account that runs Duo may use its local engine."""
import os
import socket
import sys
import unittest
from types import SimpleNamespace

from engine import peer


def connected_pair():
    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    server.listen(1)
    client = socket.create_connection(server.getsockname())
    accepted, address = server.accept()
    return server, client, accepted, address


class PeerTests(unittest.TestCase):
    def test_a_connection_from_this_account_is_allowed(self):
        server, client, accepted, address = connected_pair()
        try:
            self.assertTrue(peer.same_user(address[1], server.getsockname()[1]))
        finally:
            for s in (client, accepted, server):
                s.close()

    def test_an_unknown_client_port_is_refused(self):
        server, client, accepted, address = connected_pair()
        try:
            unused = socket.socket()
            unused.bind(("127.0.0.1", 0))
            port = unused.getsockname()[1]
            unused.close()
            self.assertFalse(peer.same_user(port, server.getsockname()[1]))
        finally:
            for s in (client, accepted, server):
                s.close()

    def test_lsof_reply_from_another_account_is_refused(self):
        other = os.getuid() + 1
        reply = "p100\nu%d\nf5\nn127.0.0.1:50000->127.0.0.1:8787\n" % other
        run = lambda *a, **k: SimpleNamespace(returncode=0, stdout=reply)
        self.assertFalse(peer._lsof_owner_matches(50000, 8787, run=run))

    def test_lsof_reply_matches_only_the_client_end(self):
        me = os.getuid()
        # Only the engine's own end is visible: the client belongs to an account lsof cannot inspect.
        reply = "p200\nu%d\nf4\nn127.0.0.1:8787->127.0.0.1:50000\n" % me
        run = lambda *a, **k: SimpleNamespace(returncode=0, stdout=reply)
        self.assertFalse(peer._lsof_owner_matches(50000, 8787, run=run))
        reply += "p300\nu%d\nf6\nn127.0.0.1:50000->127.0.0.1:8787\n" % me
        self.assertTrue(peer._lsof_owner_matches(50000, 8787, run=run))

    def test_proc_net_tcp_row_uid_decides(self):
        header = "  sl  local_address rem_address   st tx_queue rx_queue tr tm->when retrnsmt   uid  timeout inode\n"
        row = "   0: 0100007F:C350 0100007F:224B 01 00000000:00000000 00:00000000 00000000  %d        0 1\n"
        self.assertTrue(peer._proc_owner_matches(50000, 8779, text=header + row % os.getuid()))
        self.assertFalse(peer._proc_owner_matches(50000, 8779, text=header + row % (os.getuid() + 1)))
        self.assertFalse(peer._proc_owner_matches(50001, 8779, text=header + row % os.getuid()))


if __name__ == "__main__":
    unittest.main()
