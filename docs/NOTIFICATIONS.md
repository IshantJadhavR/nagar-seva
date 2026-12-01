# Notifications, accounts and who receives what

## Who gets which message

The sender is always the **system** (the Gmail address you put in `SMTP_FROM`), never another person.

| Event | Citizen | Officer | Admin |
|---|---|---|---|
| Citizen files a complaint | "Complaint received" | | |
| Complaint assigned to an officer (automatically or by admin) | "Assigned" | "New complaint assigned to you" | |
| Officer starts work / resolves it | "Being worked on" / "Resolved" (with the officer's note) | | |
| Admin rejects it | "Rejected" (with the reason) | | |
| Citizen reopens or confirms | (no message, they did it themselves) | | |
| Complaint not acted on in time (3 days, 1 day if urgent, 7 days in progress) | | Reminder | **Overdue alert** |
| Officer reports "nothing found here" | | | **Possible false complaint** |
| Admin marks a complaint false | Warning (strike 1), under verification (strike 2), blocked (strike 3) | | |
| Admin verifies / unblocks an account | "Verified" / "Re-opened" | | |

Every message is also kept in the in-app **bell** list. Email goes to the account's email address and SMS to the saved phone
number. `@example.com` addresses are never mailed.

## Accounts: what to do

* **Citizen**: registers himself on the website with a real email and (optional) phone number. This is the account that receives complaint updates.
* **Officer**: created by the admin team with a command (see below). Use a real email for officers who should receive mail.
* **Admin**: the demo `admin@example.com` can stay for logging in, but it cannot receive email. Add a **second admin** with your real address.

One email address can belong to only **one** account. Gmail ignores everything after a `+`, so these all arrive in the same inbox
but count as different accounts:

```
yourname@gmail.com          <- your citizen account
yourname+admin@gmail.com    <- admin
yourname+officer@gmail.com  <- officer
```

Create them (in the project folder, virtual environment active):

```powershell
python -m backend.app.create_user --role admin --name "Your Name" --email yourname+admin@gmail.com --password "ChooseAStrongOne@1"
python -m backend.app.create_user --role officer --name "Test Officer" --email yourname+officer@gmail.com --password "ChooseAStrongOne@1" --department "Water Supply Department" --ward Ward-1
```

The demo accounts and passwords stay exactly as they are.

## Email with Gmail (free)

1. Sign in to the Gmail account that will **send** the messages (a separate project account such as `nagarseva.project@gmail.com` is cleaner than your personal one).
2. Turn on **2-Step Verification**: Google Account, Security, 2-Step Verification. App passwords exist only when it is on.
3. Open **https://myaccount.google.com/apppasswords**, type a name (for example `Nagar Seva`), press **Create**.
4. Copy the **16-letter code** (shown once; if you lose it, make a new one). If you change your Google password, the app password stops working and you must create a new one.
5. Open `.env` in the project root with Notepad and add:

```
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
SMTP_USER=nagarseva.project@gmail.com
SMTP_PASSWORD=abcdefghijklmnop
SMTP_FROM=nagarseva.project@gmail.com
```

6. Restart the server and test:

```powershell
python -m backend.app.send_test --email yourname@gmail.com
```

It must print `email: sent`. Check the inbox (and Spam).

## SMS with Twilio

Twilio's free trial is for testing, not for the public. It can send only to phone numbers you verified, and an
account can verify a limited number of recipients. In this project the trial is good for showing SMS working to the guide.

1. Sign up at twilio.com with your own mobile number (it is verified automatically).
2. In the Console get your **Account SID** and **Auth Token**, and press **Get phone number** to get the trial number.
3. Console, Phone Numbers, **Verified Caller IDs**, add the number(s) that should receive SMS (for example your own and a friend's) and enter the code Twilio sends.
4. Add to `.env`:

```
SMS_PROVIDER=twilio
TWILIO_SID=ACxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
TWILIO_TOKEN=your_auth_token
TWILIO_FROM=+1xxxxxxxxxx
```

5. Restart and test with a **verified** number:

```powershell
python -m backend.app.send_test --sms 98xxxxxxxx
```

6. In the website, Profile, save the same phone number on a citizen account, then file a complaint; the SMS should arrive.

Notes: trial messages start with "Sent from a Twilio trial account"; trial accounts expire after about 30 days; Twilio's current trial
rules say custom message text may be restricted during the trial, so if the test prints an error, that is the reason.
For real use a paid Twilio account or an Indian SMS gateway is needed (set `SMS_PROVIDER=webhook`). Email and the in-app bell
work without any of this.
