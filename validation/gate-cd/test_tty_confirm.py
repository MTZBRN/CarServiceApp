"""Exercise the candidate's real /dev/tty confirmation on Linux."""
import importlib.util
import os
from pathlib import Path
import pty
import select
import signal
import time
import unittest


CANDIDATE = Path(__file__).resolve().parents[1] / 'carservice-gate-c' / 'gate-c.py'
SPEC = importlib.util.spec_from_file_location('candidate_tty', CANDIDATE)
gate = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(gate)
TOKEN = b'APPROVE-FICTIONAL-TEST'


class ConfirmationTTYTests(unittest.TestCase):
    def run_confirmation(self, reply):
        pid, master = pty.fork()
        if pid == 0:
            try:
                gate.confirm('Fictional confirmation test', TOKEN.decode())
            except RuntimeError as error:
                os._exit(10 if str(error) == 'operator-refused' else 11)
            except BaseException:
                os._exit(12)
            os._exit(0)
        deadline = time.monotonic() + 10
        reaped = False
        try:
            output = bytearray()
            expected = b'Type exactly: ' + TOKEN + b'\r\n> '
            while expected not in output:
                self.assertGreater(deadline - time.monotonic(), 0, bytes(output))
                if select.select([master], [], [], 0.1)[0]:
                    output.extend(os.read(master, 4096))
            self.assertIn(b'Fictional confirmation test', output)
            os.write(master, reply + b'\n')
            while time.monotonic() < deadline:
                child, status = os.waitpid(pid, os.WNOHANG)
                if child:
                    reaped = True
                    return os.waitstatus_to_exitcode(status)
                time.sleep(0.02)
            self.fail('confirmation child did not exit')
        finally:
            if not reaped:
                os.kill(pid, signal.SIGKILL)
                os.waitpid(pid, 0)
            os.close(master)

    def test_exact_token_is_accepted(self):
        self.assertEqual(self.run_confirmation(TOKEN), 0)

    def test_wrong_token_is_refused(self):
        self.assertEqual(self.run_confirmation(b'APPROVE-WRONG-TOKEN'), 10)


if __name__ == '__main__':
    unittest.main()
