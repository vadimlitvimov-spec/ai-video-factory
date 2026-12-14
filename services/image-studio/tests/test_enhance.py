"""Removal regression: old clients cannot run the removed CPU enhancer."""
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from app import main
from app.store import Store


class RemovedEnhancerTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.directory.name))
        self.store.put('gpu', {'state': 'off', 'pod_id': None})
        self.patches = [patch.object(main, 'store', self.store), patch.object(main, 'engine', None)]
        for item in self.patches:
            item.start()
        # No lifespan: tests never start the worker or connect to RunPod.
        self.client = TestClient(main.app)

    def tearDown(self):
        self.client.close()
        for item in reversed(self.patches):
            item.stop()
        self.directory.cleanup()

    def test_config_disables_enhancer_and_preserves_manual_gpu_mode(self):
        response = self.client.get('/api/images/config')
        self.assertEqual(response.status_code, 200)
        config = response.json()
        self.assertFalse(config['enhancer_configured'])
        self.assertIsNone(config['enhancer'])
        self.assertEqual(config['enhancer_status'], 'removed')
        self.assertEqual(config['gpu_control'], 'manual')
        self.assertFalse(config['auto_start'])
        self.assertFalse(config['auto_stop_idle'])

    def test_old_client_gets_gone_without_process_gpu_or_history_changes(self):
        with patch('asyncio.create_subprocess_exec') as process, patch('subprocess.Popen') as popen:
            response = self.client.post('/api/images/enhance', json={'prompt': 'A ceramic coffee cup'})
        self.assertEqual(response.status_code, 410)
        self.assertEqual(response.json(), {
            'code': 'enhance_disabled',
            'detail': 'Улучшатель промта удалён с сервера. Используйте собственный промт.'})
        process.assert_not_called()
        popen.assert_not_called()
        self.assertEqual(self.store.get('gpu'), {'state': 'off', 'pod_id': None})
        self.assertFalse(self.store.get('start_requested', False))
        self.assertEqual(self.store.jobs(), [])


if __name__ == '__main__':
    unittest.main()
