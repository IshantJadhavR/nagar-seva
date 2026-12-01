"""Check that email / SMS really work, without filing a complaint.

    python -m backend.app.send_test --email you@gmail.com
    python -m backend.app.send_test --sms 9876543210
It prints "sent" or the exact error (wrong app password, wrong number, trial limit ...).
"""
import argparse
from . import config
from .services import notify


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--email")
    ap.add_argument("--sms")
    a = ap.parse_args()
    if not (a.email or a.sms):
        raise SystemExit("Give --email and/or --sms")
    if a.email:
        print("SMTP_HOST =", config.SMTP_HOST or "(empty: nothing will really be sent)")
        try:
            print("email:", notify._send_email(a.email, "Test message", "If you can read this, email notifications work."))
        except Exception as e:
            print("email FAILED:", e)
    if a.sms:
        print("SMS_PROVIDER =", config.SMS_PROVIDER or "(empty: nothing will really be sent)")
        try:
            print("sms:", notify._send_sms(a.sms, "Nagar Seva test message. SMS notifications work."))
        except Exception as e:
            print("sms FAILED:", e)


if __name__ == "__main__":
    main()
