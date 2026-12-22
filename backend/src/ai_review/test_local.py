import os
from unittest.mock import patch

from django.test import SimpleTestCase, override_settings

from ai_review.celery_worker import send_email


class LocalOtpDeliveryTests(SimpleTestCase):
    @override_settings(DEBUG=True)
    @patch.dict(os.environ, {'LOCAL_EMAIL_MODE': 'console'})
    def test_local_otp_is_logged_without_contacting_gmail(self):
        with patch('ai_review.celery_worker.build') as gmail, self.assertLogs(
            'ai_review.celery_worker', level='INFO',
        ) as logs:
            send_email('demo@example.test', '123456', 'log_in_otp')
        gmail.assert_not_called()
        self.assertIn('123456', logs.output[0])

    @override_settings(DEBUG=False)
    @patch.dict(os.environ, {'LOCAL_EMAIL_MODE': 'console'})
    def test_console_delivery_requires_development_mode(self):
        with self.assertRaisesRegex(RuntimeError, 'DEBUG=True'):
            send_email('demo@example.test', '123456', 'log_in_otp')
