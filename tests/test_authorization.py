import unittest
from unittest.mock import patch
import safety

class AuthorizationTests(unittest.TestCase):
    def test_execution_gate_can_be_revoked(self):
        safety.require_menu_validation_allowed()
        safety.require_execution_allowed()
        with patch.object(safety,'EXECUTION_ALLOWED',False):
            with self.assertRaises(RuntimeError): safety.require_execution_allowed()

    def test_menu_gate_can_be_revoked(self):
        with patch.object(safety,'MENU_VALIDATION_ALLOWED',False):
            with self.assertRaises(RuntimeError): safety.require_menu_validation_allowed()
