# Deploying Nagar Seva for free (step by step)

Goal: citizens open **one web link on their phone**, take a photo with the phone camera, and the complaint reaches the system.

The backend now serves the website too, so you deploy **one thing** and get **one address** (no separate frontend host,
no CORS problems). Phones need **HTTPS** for the camera and the location pin; every option below gives you HTTPS.

## 0. Which path should I use?

| | **A. Laptop + free tunnel** | **B. Oracle Cloud free VM** | **C. Render + Neon** |
|---|---|---|---|
| Cost | Free, no account | Free (Always Free resources) | Free |
| Always on? | Only while your laptop is on | Yes, 24 hours | Sleeps after 15 min idle (first visit takes about a minute) |
| MuRIL + photo AI models | **Yes** | **Yes** (4 CPU, 24 GB RAM) | **No** (only 512 MB RAM: TF-IDF text model, photos stored but not analysed) |
| Photos kept safely | Yes (your disk) | Yes (VM disk) | **No**: lost on every restart (see C.6) |
| Setup time | 10 minutes | 1 to 2 hours | 30 minutes |
| Best for | Viva, demo day, college testing | Real long-running pilot | Quick public link, light demo |

**My recommendation:** use **A** for the viva and demos (best models, zero risk). Use **B** if you want a link that stays
alive after submission. Use **C** only for a quick link and accept its limits.

---

## 1. One-time preparation (all paths)

### 1.1 Make a secret key and passwords

```powershell
python -c "import secrets; print(secrets.token_hex(32))"
```

Put the output in `.env` as `SECRET_KEY=...`. Never use the default key on a public link.

### 1.2 Settings for a public deployment (`.env` in the project root)

```
SECRET_KEY=<the long random text>
ADMIN_EMAIL=your.real.email@gmail.com
ADMIN_PASSWORD=<a strong password>
OFFICER_PASSWORD=<a strong password for the demo officers>
SEED_DEMO_CITIZEN=0
```

These are used **only the first time the database is created**. If you already started the app once, delete
`backend/complaints.db` first (or change the passwords from the Profile page).

Real officers: create them with a command instead of using the demo ones:

```powershell
python -m backend.app.create_user --role officer --name "A. Patil" --email a.patil@gmail.com --password "Strong@123" --department "Water Supply Department" --ward Ward-1
```

### 1.3 Build the website once

A production build calls the API on the **same address** as the website (nothing to configure; set `VITE_API_URL` only to override).

```powershell
cd frontend
npm install
npm run build
cd ..
```

This creates `frontend/dist`. When that folder exists, the backend serves the website at `/` automatically
(`SERVE_FRONTEND=1`). For normal development (`npm run dev` on port 5173) simply do not build, or delete `frontend/dist`.

---

## 2. Path A: laptop + Cloudflare Quick Tunnel (free, no account)

1. **Start the backend** (the folder with `backend/` and `frontend/`):

   ```powershell
   .\.venv\Scripts\activate
   uvicorn backend.app.main:app --host 0.0.0.0 --port 8000
   ```

   Open http://localhost:8000 on the laptop. You should see the website, not the API docs.

2. **Install the tunnel program** (once), in a second PowerShell window:

   ```powershell
   winget install --id Cloudflare.cloudflared
   ```

   Close and reopen PowerShell after installing.

3. **Start the tunnel:**

   ```powershell
   cloudflared tunnel --url http://localhost:8000
   ```

   After a few seconds it prints a link like `https://random-words.trycloudflare.com`.

4. **Open that link on the phone.** Log in or register, tap **Add photo**; the phone camera opens. Use the location button.
   On Android Chrome you can use the menu, **Add to Home screen**, to get an app icon.

5. **Share the link** with classmates, guide and examiners (WhatsApp is fine).

Things to know:

* The link **changes every time** you restart the tunnel, and the tunnel has no uptime guarantee (free Quick Tunnels are for testing).
* The laptop must stay **on, awake and connected** (Windows: Settings, System, Power, set sleep to Never while presenting).
* Keep both windows open. Close them to take the site offline.
* Everything stays on your laptop: the database file `backend/complaints.db` and photos in `backend/uploads/`.

---

## 3. Path B: Oracle Cloud Always Free VM (always on, all AI models)

Oracle's Always Free tenancy gives up to 4 Arm CPUs, 24 GB RAM and 200 GB of disk, which is enough for MuRIL and the photo model.
Sign-up asks for a payment card for identity verification; stay inside "Always Free" resources and you are not charged.
Free Arm machines are sometimes "out of capacity": try again later or another availability domain.

### B.1 Create the VM

1. Create an account at cloud.oracle.com/free and choose a **home region** close to India (for example Mumbai or Hyderabad).
2. **Compute, Instances, Create instance.** Image: **Ubuntu 22.04**. Shape: **VM.Standard.A1.Flex**, 4 OCPU, 24 GB.
3. Add your SSH key (let Oracle generate one and **download the private key**). Create.
4. Note the **public IP address**.

### B.2 Connect and install

```bash
ssh -i path/to/private.key ubuntu@<PUBLIC_IP>
sudo apt update && sudo apt install -y python3-venv python3-pip git
git clone https://github.com/IshantJadhavR/nagar-seva.git
cd nagar-seva
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements-deploy.txt
pip install torch torchvision transformers      # AI models (CPU)
```

Node is only needed to build the website. Easiest: **build it on your Windows laptop** (step 1.3) and copy the folder:

```powershell
scp -i path\to\private.key -r frontend\dist ubuntu@<PUBLIC_IP>:~/nagar-seva/frontend/
```

### B.3 Copy the big model

The MuRIL folder (about 916 MB) is not on GitHub. From your laptop:

```powershell
scp -i path\to\private.key -r ml\models\muril ubuntu@<PUBLIC_IP>:~/nagar-seva/ml/models/
```

### B.4 Settings and first start

```bash
nano .env        # paste the settings from section 1.2, plus: TEXT_MODEL=auto  (and the email settings from section 5)
python -m uvicorn backend.app.main:app --host 0.0.0.0 --port 8000     # test: press Ctrl+C after it starts
```

### B.5 Keep it running (systemd)

```bash
sudo tee /etc/systemd/system/nagarseva.service >/dev/null <<'EOF'
[Unit]
Description=Nagar Seva
After=network.target
[Service]
User=ubuntu
WorkingDirectory=/home/ubuntu/nagar-seva
ExecStart=/home/ubuntu/nagar-seva/.venv/bin/python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
Restart=always
[Install]
WantedBy=multi-user.target
EOF
sudo systemctl daemon-reload && sudo systemctl enable --now nagarseva
sudo systemctl status nagarseva
```

### B.6 Give it an HTTPS address (free)

**Easiest (a changing address, no domain, no open ports):** install `cloudflared` on the VM and run it as a service:

```bash
curl -L -o cloudflared.deb https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-arm64.deb
sudo dpkg -i cloudflared.deb
cloudflared tunnel --url http://localhost:8000
```

**Stable address (recommended):** get a free name at duckdns.org (for example `nagarseva-kopargaon.duckdns.org`) pointing to the VM's public IP, then:

```bash
sudo apt install -y caddy
echo 'nagarseva-kopargaon.duckdns.org { reverse_proxy 127.0.0.1:8000 }' | sudo tee /etc/caddy/Caddyfile
sudo systemctl restart caddy
```

Open ports **80 and 443** in the Oracle console (VCN, Security List, add Ingress rules from `0.0.0.0/0`) and on the VM:

```bash
sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 80 -j ACCEPT
sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 443 -j ACCEPT
sudo netfilter-persistent save
```

Caddy gets the HTTPS certificate by itself. Share `https://nagarseva-kopargaon.duckdns.org`.

### B.7 Update later

```bash
cd ~/nagar-seva && git pull && sudo systemctl restart nagarseva
```

---

## 4. Path C: Render (website + API) + Neon (database)

Free Render web services have **512 MB RAM**, **sleep after 15 minutes** without traffic, and their **disk is erased** on
every restart or deploy. So:

* use an outside database (Neon, below), never the SQLite file;
* the light setup is used: TF-IDF text model, photos are accepted but **not analysed**;
* **photos disappear** on restart. For a demo this is acceptable; for real use choose path B.

### C.1 Free database on Neon

1. Sign up at neon.com (free plan). Create a **project** (name `nagar-seva`, region closest to India, e.g. Singapore).
2. Copy the **connection string** (`postgresql://user:password@ep-xxxx.neon.tech/neondb?sslmode=require`).
3. Change the beginning so SQLAlchemy uses the installed driver:
   `postgresql+psycopg2://user:password@ep-xxxx.neon.tech/neondb?sslmode=require`

Neon scales to zero when idle, so the first request after a pause is a little slower. The free plan gives 1 GB per project.

### C.2 Put the code on GitHub

Push the project (you do this yourself). `render.yaml`, `Dockerfile` and `requirements-deploy.txt` are already in the repository.
Make sure `.env` is **not** pushed.

### C.3 Create the service on Render

1. Sign up at render.com with GitHub.
2. **New, Blueprint**, pick the `nagar-seva` repository. Render reads `render.yaml`. (Or **New, Web Service**, runtime **Docker**, instance type **Free**.)
3. Fill the variables it asks for: `DATABASE_URL` (from C.1), `ADMIN_EMAIL`, `ADMIN_PASSWORD`, `OFFICER_PASSWORD`;
   `SECRET_KEY` is generated automatically. Optional: `SMTP_USER`, `SMTP_PASSWORD`, `PUBLIC_URL` (section 5).
4. **Apply**. The first build takes 5 to 10 minutes. Your link is `https://nagar-seva-xxxx.onrender.com`.

### C.4 Open it on the phone

Visit the link and log in as the admin with the password you set. The first visit after sleeping takes about a minute.

### C.5 Optional: keep it awake

A free uptime monitor (for example UptimeRobot) that opens `https://<your-link>/health` every 5 minutes keeps the service awake.
One always-awake service uses about 720 of the 750 free hours per month.

### C.6 What you lose on this path

Photos (disk is erased), the photo AI and MuRIL, and speed after idle. Everything else (accounts, complaints, history,
notifications, strikes) lives in Neon and survives.

---

## 5. Notifications: email and phone number

The in-app bell works with **no setup**. Email and SMS need settings; until you add them, messages are only written to the
server log and shown as `logged` in **Admin, Deadlines and accounts, Sent messages**.

### 5.1 Free email with Gmail

1. Use a Google account, turn on **2-Step Verification**.
2. Open myaccount.google.com/apppasswords, create an **App password** (16 letters).
3. Add to `.env` (or Render variables):

```
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
SMTP_USER=yourproject@gmail.com
SMTP_PASSWORD=<the 16 letter app password>
SMTP_FROM=yourproject@gmail.com
PUBLIC_URL=https://your-link
```

Restart. Demo addresses ending in `example.com` are never mailed.

### 5.2 SMS to a phone number

SMS to Indian numbers is **not reliably free**. The code supports two ways; both are optional:

* `SMS_PROVIDER=twilio` with `TWILIO_SID`, `TWILIO_TOKEN`, `TWILIO_FROM`. A free trial account can usually message only numbers you have verified, which is fine for a viva demo.
* `SMS_PROVIDER=webhook` with `SMS_WEBHOOK_URL` (and `SMS_WEBHOOK_TOKEN`): the server POSTs `{"to": "...", "message": "..."}` to any gateway or a small script of your own.

With no provider the SMS is logged only. For the project report, say: email and in-app messages are live; SMS is built in and works as soon as a gateway is connected.

---

## 6. Deadlines and fake-complaint settings

All optional, in `.env`:

| Variable | Default | Meaning |
|---|---|---|
| `ACT_DAYS` | `3` | Days before an untouched complaint is reported to the admin |
| `ACT_DAYS_HIGH` | `1` | Same for urgent or high priority complaints |
| `WORK_DAYS` | `7` | Days a complaint may stay "in progress" |
| `ESCALATION_CHECK_MINUTES` | `60` | How often the overdue scan runs (`0` = off) |
| `FAKE_STRIKES_VERIFY` | `2` | Strike that puts the account under verification |
| `FAKE_STRIKES_BLOCK` | `3` | Strike that blocks the account |
| `BACKGROUND_JOBS` | `1` | `0` turns off the hourly scan and the email sender |

On a host that sleeps (path C) the hourly scan only runs while the service is awake. Admins can press **Alert now** on the
**Deadlines and accounts** page at any time.

---

## 7. Security checklist before sharing the link

* [ ] `SECRET_KEY` is a long random value (the server prints a warning if it is the default).
* [ ] `ADMIN_PASSWORD` and `OFFICER_PASSWORD` are strong; `SEED_DEMO_CITIZEN=0`; no `Admin@123` anywhere.
* [ ] `.env` is not in GitHub (`git status` must not list it).
* [ ] The link is **https**.
* [ ] `CORS_ORIGINS` is only needed if the website is hosted on a different address than the API (not in these paths).
* [ ] You tested one complaint end to end from a real phone.
* [ ] Photos are public by random file name; do not tell citizens to photograph faces or private property.

## 8. Backups

* SQLite (paths A, B): copy `backend/complaints.db` and `backend/uploads/` to a pen drive or Google Drive regularly.
* Neon (path C): data is in Neon; export with `pg_dump` before the viva if you want a copy.

## 9. Troubleshooting

| Problem | Fix |
|---|---|
| `/` shows the API docs, not the website | `frontend/dist` does not exist. Run `npm run build` in `frontend`. |
| Website loads but every action says "Cannot reach the server" | The site was built with `VITE_API_URL` set to another address (check `frontend/.env`). Remove it and run `npm run build` again. |
| Phone camera does not open | The address must be **https**. Use the tunnel or Caddy link, not `http://192.168...`. |
| Admin or officer login fails after changing `.env` passwords | They apply only when the database is first created. Delete the SQLite file or use the Profile page. |
| Emails stay `logged` | `SMTP_HOST` is empty. Fill the Gmail settings and restart. |
| Emails `failed` | Wrong app password, or 2-Step Verification is off. The reason is in the Sent messages list. |
| Render build is killed (out of memory) | Keep `WITH_AI` off (default). |
| Oracle "Out of capacity" | Try again later or another availability domain. |
