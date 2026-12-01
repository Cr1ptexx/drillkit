import subprocess
import unittest

from drillkit.ai_processing import _cli_error_message, _strict_output_schema
from drillkit.models import DesignTheme, GeneratedPackage


class CLIContractTests(unittest.TestCase):
    def test_every_output_property_is_required_including_motif(self):
        for model in (DesignTheme, GeneratedPackage):
            original = model.model_json_schema()
            result = _strict_output_schema(original)
            self.assertEqual(original, model.model_json_schema())

            def inspect(node):
                if isinstance(node, dict):
                    self.assertNotIn('default', node)
                    if node.get('type') == 'object':
                        self.assertEqual(set(node['required']), set(node.get('properties', {})))
                        self.assertFalse(node['additionalProperties'])
                    for child in node.values():
                        inspect(child)
                elif isinstance(node, list):
                    for child in node:
                        inspect(child)
            inspect(result)
        self.assertIn('motif', _strict_output_schema(DesignTheme.model_json_schema())['required'])

    def test_errors_are_specific_without_echoing_sensitive_logs(self):
        for log, category in (
            ("Invalid schema for response_format: Missing 'motif'.", 'schema'),
            ('usage_limit_reached', 'quota'),
            ('429 Too many requests', 'rate-limit'),
            ('401 Unauthorized', 'authentication'),
            ("unexpected argument '--ignore-user-config'", 'cli-arguments'),
            ('model_not_found', 'model'),
            ('error sending request: connection failed', 'connection'),
            ('Some uncategorized failure', 'unknown'),
        ):
            with self.subTest(category=category):
                result = subprocess.CompletedProcess([], 1, stdout='PRIVATE_PROMPT',
                    stderr=log + '\nPRIVATE_CREDENTIAL')
                message = _cli_error_message(result)
                self.assertIn('[' + category + ']', message)
                self.assertNotIn('PRIVATE_', message)
