"""Offline transport tests; no dependencies, database, credentials, or real mail."""
import http.client
import json
import os
from pathlib import Path
import smtplib
import ssl
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from registration_email import (MailConfiguration, SakooMailConfiguration,
                                load_mail_configuration, send_registration_email)

ORIGIN = "https://registration.example.test"
TOKEN = "x" * 43
RECIPIENT = "recipient@example.test"
SMTP = {
    "IPMCS_PUBLIC_ORIGIN": ORIGIN,
    "IPMCS_SMTP_HOST": "smtp.example.test",
    "IPMCS_SMTP_USERNAME": "synthetic-smtp-user",
    "IPMCS_SMTP_PASSWORD": "synthetic-smtp-password",
    "IPMCS_SMTP_FROM": "noreply@example.test",
}
SAKOO = {
    "IPMCS_PUBLIC_ORIGIN": ORIGIN,
    "IPMCS_EMAIL_TRANSPORT": "sakoo_https",
    "IPMCS_SAKOO_API_KEY": "sakoo_em_synthetic_test_key",
    "IPMCS_SAKOO_FROM": "noreply@notify.example.test",
}


def config(settings):
    with patch.dict(os.environ, settings, clear=True):
        return load_mail_configuration()


class MailTransportTests(unittest.TestCase):
    def test_default_smtp_and_explicit_ssl(self):
        for settings, transport in ((SMTP, "SMTP"),
                                    ({**SMTP, "IPMCS_SMTP_MODE": "ssl"}, "SMTP_SSL")):
            with self.subTest(transport=transport):
                c = config(settings)
                self.assertIsInstance(c, MailConfiguration)
                self.assertNotIn(c.password, repr(c))
                with patch("registration_email.smtplib." + transport) as factory, \
                        patch("registration_email.http.client.HTTPSConnection") as api:
                    smtp = factory.return_value.__enter__.return_value
                    send_registration_email(c, RECIPIENT, TOKEN)
                    api.assert_not_called()
                    self.assertEqual(factory.call_args.args[:2],
                                     ("smtp.example.test", 587 if transport == "SMTP" else 465))
                    calls = [call[0] for call in smtp.method_calls]
                    if transport == "SMTP":
                        self.assertLess(calls.index("starttls"), calls.index("login"))
                    self.assertLess(calls.index("login"), calls.index("send_message"))
                    message = smtp.send_message.call_args.args[0]
                    self.assertIn(ORIGIN + "/register#token=" + TOKEN, message.get_content())

    def test_sakoo_uses_fixed_tls_verified_endpoint_and_single_recipient(self):
        c = config({**SMTP, **SAKOO, "IPMCS_SAKOO_HOST": "untrusted.example.test"})
        self.assertIsInstance(c, SakooMailConfiguration)
        self.assertNotIn(c.api_key, repr(c))
        with patch("registration_email.http.client.HTTPSConnection") as api, \
                patch("registration_email.smtplib.SMTP") as smtp:
            conn = api.return_value
            response = conn.getresponse.return_value
            response.status = 201
            send_registration_email(c, RECIPIENT, TOKEN)
            smtp.assert_not_called()
            api.assert_called_once()
            self.assertEqual(api.call_args.args, ("api.sakoocloud.ir", 443))
            self.assertEqual(api.call_args.kwargs["timeout"], 10)
            context = api.call_args.kwargs["context"]
            self.assertTrue(context.check_hostname)
            self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)
            conn.request.assert_called_once()
            self.assertEqual(conn.request.call_args.args, ("POST", "/v1/email/emails"))
            headers = conn.request.call_args.kwargs["headers"]
            self.assertEqual(headers["Authorization"], "Bearer " + c.api_key)
            self.assertEqual(headers["Content-Type"], "application/json")
            data = json.loads(conn.request.call_args.kwargs["body"])
            self.assertEqual(set(data), {"from", "to", "subject", "text"})
            self.assertEqual(data["from"], c.sender)
            self.assertEqual(data["to"], RECIPIENT)
            self.assertIn(ORIGIN + "/register#token=" + TOKEN, data["text"])
            self.assertIn("تأیید", data["subject"])
            response.read.assert_not_called()
            response.close.assert_called_once()
            conn.close.assert_called_once()

    def test_invalid_configuration_fails_closed_no_fallback(self):
        for settings in (
            {**SMTP, "IPMCS_EMAIL_TRANSPORT": "unknown"},
            {**SMTP, "IPMCS_EMAIL_TRANSPORT": "sakoo_https"},
            {**SAKOO, "IPMCS_SAKOO_API_KEY": ""},
            {**SAKOO, "IPMCS_SAKOO_API_KEY": "sakoo_em_bad\r\nheader"},
            {**SAKOO, "IPMCS_SAKOO_API_KEY": "unrecognized-key"},
            {**SAKOO, "IPMCS_SAKOO_FROM": "invalid"},
            {**SAKOO, "IPMCS_PUBLIC_ORIGIN": "http://registration.example.test"},
            {**SAKOO, "IPMCS_PUBLIC_ORIGIN": ORIGIN + "/unsafe"},
        ):
            with self.subTest(settings=list(settings)):
                with self.assertRaises(ValueError):
                    config(settings)

    def test_http_error_and_redirect_never_log_secrets_or_retry(self):
        c = config(SAKOO)
        for status in (200, 301, 302, 307, 401, 403, 429, 500):
            with self.subTest(status=status), \
                    patch("registration_email.http.client.HTTPSConnection") as api, \
                    patch("registration_email.smtplib.SMTP") as smtp, \
                    self.assertLogs("registration_email", "WARNING") as logs:
                conn = api.return_value
                response = conn.getresponse.return_value
                response.status = status
                response.read.return_value = (c.api_key + TOKEN + RECIPIENT).encode()
                send_registration_email(c, RECIPIENT, TOKEN)
                conn.request.assert_called_once()
                response.read.assert_not_called()
                response.close.assert_called_once()
                conn.close.assert_called_once()
                smtp.assert_not_called()
                self.assertEqual(logs.output,
                                 ["WARNING:registration_email:Registration email delivery failed."])

    def test_network_and_protocol_errors_remain_generic(self):
        c = config(SAKOO)
        for error in (OSError(c.api_key), http.client.HTTPException(TOKEN),
                      ssl.SSLError(RECIPIENT)):
            with self.subTest(error=type(error)), \
                    patch("registration_email.http.client.HTTPSConnection") as api, \
                    self.assertLogs("registration_email", "WARNING") as logs:
                conn = api.return_value
                conn.request.side_effect = error
                send_registration_email(c, RECIPIENT, TOKEN)
                conn.request.assert_called_once()
                conn.close.assert_called_once()
                self.assertEqual(logs.output,
                                 ["WARNING:registration_email:Registration email delivery failed."])

    def test_smtp_error_still_generic(self):
        c = config(SMTP)
        with patch("registration_email.smtplib.SMTP") as factory, \
                self.assertLogs("registration_email", "WARNING") as logs:
            factory.side_effect = smtplib.SMTPException(c.password)
            send_registration_email(c, RECIPIENT, TOKEN)
            self.assertEqual(logs.output,
                             ["WARNING:registration_email:Registration email delivery failed."])


if __name__ == "__main__":
    unittest.main(verbosity=2)
