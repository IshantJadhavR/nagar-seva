# Nagar Seva — Multilingual Civic Complaint Triage and Auto-Routing

> Report a civic problem with a **photo** and/or a few words in **English, Hindi or Marathi**.
> AI reads the text and the photo, finds the problem, sends it to the right municipal department, and keeps a
> **human in control** whenever the AI is not sure.

*B.Tech final-year project, Department of Computer Engineering, Sanjivani College of Engineering, Kopargaon (Group 21).*

---

## Table of contents

1. [What is Nagar Seva?](#1-what-is-nagar-seva)
2. [Main features](#2-main-features)
3. [How it works (simple explanation)](#3-how-it-works-simple-explanation)
4. [The AI models](#4-the-ai-models)
5. [Technology used](#5-technology-used)
6. [Project folder structure](#6-project-folder-structure)
7. [**Run it on your own laptop (step by step)**](#7-run-it-on-your-own-laptop-step-by-step)
8. [Demo accounts and a quick tour](#8-demo-accounts-and-a-quick-tour)
9. [Settings (`.env`)](#9-settings-env)
10. [Optional: PostgreSQL instead of SQLite](#10-optional-postgresql-instead-of-sqlite)
11. [Run the tests](#11-run-the-tests)
12. [Retrain the models (optional)](#12-retrain-the-models-optional)
13. [API overview](#13-api-overview)
14. [Privacy and safety](#14-privacy-and-safety)
15. [Troubleshooting](#15-troubleshooting)
16. [Honest limitations and future work](#16-honest-limitations-and-future-work)
17. [Glossary](#17-glossary)
18. [Team, credits and licence](#18-team-credits-and-licence)

---

## 1. What is Nagar Seva?

In many towns, complaints about potholes, garbage, blocked drains or broken streetlights arrive in large numbers.
Staff read each one, decide which department should handle it, and forward it by hand. Dangerous cases wait in the same
queue as minor ones, and citizens rarely know who is working on their complaint.

**Nagar Seva** automates the boring part and keeps people for the judgement part:

* A citizen takes a photo, marks the place on a map and (optionally) types a few words.
* The system works out the problem (Roads, Garbage, Water Supply, Drainage, Streetlight, Public Health,
  Encroachment or Other) and picks the department and an officer.
* If the AI is **unsure**, the text and photo **disagree**, or the case is an **emergency**, a person (the admin) decides.
* The citizen follows every step until the problem is fixed and then confirms or reopens the complaint.

## 2. Main features

| For | What you can do |
|---|---|
| **Citizen** | Register and log in. Report with a photo and a map pin (words are optional). Use the app in **English, Hindi or Marathi**. See where the complaint was sent, follow its history, confirm or reopen it. |
| **Officer** | See complaints assigned to your department and ward. Mark **Start work** and **Resolved** with a note. Report a **wrong location** or ask the admin for help. |
| **Admin** | Review the queue of uncertain or urgent complaints and choose the correct category. Fix wrong locations. Reply to officer help requests. Reject fake or duplicate complaints with a reason. See analytics. Change which department handles each category. |

Other highlights:

* **Photo-first form.** A clear photo is often enough. The photo's own GPS location can place the map pin.
* **Location-based priority.** Complaints near a school, hospital, bus/railway station or market are marked **High priority**.
* **Safe by design.** Citizens never see priority or model confidence. The admin always has the last word.
* **Deadlines and escalation.** A complaint nobody acts on within 3 days (1 day if urgent, 7 days for work in progress) is reported to every admin, and the officer gets a reminder. The admin sees an **Overdue** list.
* **Messages when the status changes.** The citizen is told in the app (bell icon), by **email** and by **SMS** (if a phone number is saved), in the language of the complaint. Each person can switch email/SMS off.
* **Fake-complaint control.** The admin can reject a complaint as **false**. Strike 1 is a warning, strike 2 puts the account **under verification** (every new complaint is checked by the admin first), strike 3 **blocks** the account. The admin can verify, block or unblock. Officers can only raise a "nothing found here" suspicion.
* **Free to run and deploy.** Only free tools and free map services (OpenStreetMap) are used. See [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) for a step-by-step free deployment guide.

## 3. How it works (simple explanation)

### 3.1 What the citizen sees (outside)

```
Take a photo  ->  Tap the map to mark the spot  ->  (optional) type a few words  ->  Submit
                                      |
        "Sent to Public Works Department"   or   "Our team will check it first"
                                      |
          Track status  ->  Officer fixes it  ->  Citizen confirms or reopens
```

### 3.2 What the system does (inside)

```
 Citizen: photo + map pin + optional text
            |
  +---------+----------+
  |                    |
 TEXT                 PHOTO
 MuRIL reads it       MobileNetV3 looks at it
 (8 categories)       (Roads / Garbage / Drainage / Streetlight / Unclear)
  |                    |
  +---------+----------+
            |
   FUSION RULES  (plain if/else, easy to explain)
            |
   CONFIDENCE GATE  -> sure enough?  --- yes --> assign department + officer automatically
            |
            no / photo disagrees / emergency phrase
            v
   ADMIN REVIEW QUEUE (a person chooses the category)

 Separately: PRIORITY = is the pin within 200 m of a school, hospital, station or market?
```

### 3.3 What "confidence" means

The text model gives every complaint a percentage for each category, for example
`Roads 89%, Other 4%, Garbage 3% ...`. The top percentage is the **confidence**.

A complaint is sent to an officer **automatically** only if all three checks pass:

1. **Sure enough:** top confidence is at least **0.85**.
2. **Clear winner:** the top category beats the second one by at least **0.10**.
3. **Not "Other":** vague complaints always go to a person.

Anything else goes to the **admin review queue**. Emergency phrases such as *open manhole* or *live wire* always go to a
person, however confident the model is. The threshold (0.85) was chosen from a coverage-versus-accuracy curve on
validation data (`ml/muril_gate_curve.py`). On the new English/Hindi/Marathi test set about **79% of complaints were routed
automatically and about 94% of those were correct**; the rest went to a person on purpose.

### 3.4 When the photo and the text disagree, or one of them fails

The photo is **evidence, not the decider**. A photo counts only if it shows one of the four known problems with at least
**60%** confidence (`IMAGE_MIN_CONF`).

| Situation | Result |
|---|---|
| Photo only (no text), photo clear | Category from the photo, routed automatically |
| Photo only, photo unclear or under 60% | Admin review |
| Text given, photo unclear | Photo ignored, the text rules decide as usual |
| Text sure and the photo agrees | Routed automatically |
| Text sure, but the photo shows a different known problem | **Admin review**, both answers shown to the reviewer |
| Text says "Other" (vague), photo clear | Category from the photo, routed automatically |
| Text unsure, photo matches the runner-up category (text at least 40%) | The photo breaks the tie, routed automatically |
| Text unsure, photo matches nothing useful | Admin review |
| Text category has no photo class (Water Supply, Public Health, Encroachment) | The photo is only shown to the admin as a hint |

More detail is in [`docs/ROUTING_AND_PRIORITY.md`](docs/ROUTING_AND_PRIORITY.md).

### 3.5 How priority works

Priority depends on **location only**, never on a guess by the AI. A complaint is **High priority** if its pin is within
**200 m** of a school or college, hospital or clinic, bus station, railway station or marketplace (found with
OpenStreetMap). Everything else is Normal and has no label. Staff can open *Details* to see exactly which place caused it.
Citizens never see priority.

## 4. The AI models

### 4.1 Text model: MuRIL (fine-tuned)

* **What it is:** *MuRIL* (Multilingual Representations for Indian Languages) is a BERT-style Transformer from Google,
  pre-trained on English and many Indian languages including Hindi and Marathi. We use `google/muril-base-cased`
  (12 layers, about 237 million parameters).
* **How it reads a complaint:** the text is cut into word pieces (tokenizer), every piece becomes 768 numbers
  (embedding), 12 Transformer layers let the words look at each other (attention), the first special token `[CLS]`
  summarises the sentence, and a small new layer with softmax turns that summary into 8 percentages.
* **Fine-tuning:** about 6,400 labelled complaints (English, Hindi, Marathi), 4 epochs, batch 16, learning rate 3e-5,
  AdamW, 10% warm-up, 96 tokens maximum. The best epoch is chosen on a separate validation set. Sentences that appear in
  validation or test are removed from training. A *temperature* (about 1.009) is fitted on the validation set so that
  "90% sure" really means about 90%.
* **Backup:** if MuRIL or PyTorch is not available, a lightweight **TF-IDF (character 2–5 grams) + calibrated Logistic
  Regression** model (`ml/models/model.joblib`) is used automatically.

### 4.2 Photo model: MobileNetV3-Large (fine-tuned)

* **What it is:** a small, fast **CNN** (convolutional neural network) from Google, about 5.4 million parameters, so it
  runs on a normal CPU. It is a computer-vision deep-learning model that *learns* its own filters, unlike classic image
  processing (resize, blur) which uses fixed rules.
* **Classes:** Drainage, Garbage, Roads, Streetlight, **Unclear** (no complaint visible).
* **Fine-tuning:** it starts from weights pre-trained on ImageNet (transfer learning). Phase 1: 3 epochs training only
  the new last layer (learning rate 1e-3). Phase 2: 8 epochs on the whole network (learning rate 1e-4). Random crop,
  flip and colour jitter, class weights and label smoothing are used, and a temperature (about 0.57) calibrates the
  confidence. At prediction time the photo and its mirror image are averaged.
* **Data:** 2,671 photos from public datasets (QR4Change potholes and garbage, a drain-overflow set, Flood10k, a Chennai
  streetlight set), split 70/15/15 with near-duplicates removed. The file `ml/data_images/final/manifest.csv`
  (created when you build the dataset) lists the source of every image.

### 4.3 Results

| Model | Test set | Result |
|---|---|---|
| MuRIL (text) | New English/Hindi/Marathi test, 180 rows | **88.3%** accuracy (English 91.5%, Hindi 85.2%, Marathi 88.3%) |
| TF-IDF + Logistic Regression (baseline) | Same 180 rows | 73.3% accuracy |
| MuRIL | Older English/Hindi template test (1,200) and external test (1,344) | 98.4% and 97.6% (easier, template-style text) |
| MobileNetV3 (photo) | 405 test photos | **93.1%** accuracy, macro-F1 92.6% |
| Confidence gate at 0.85 | New test set | about 79% auto-routed, about 94% of those correct |

Full numbers are in `ml/reports/` (`muril_vs_tfidf.json`, `image_metrics.json`, `muril_gate_curve.json`, charts).

> **Please read:** the photo test images come from the **same public sources** as the training images, and no test with
> real citizen photos has been done yet. Part of the text data is generated. Water Supply, Public Health and
> Encroachment have no photo class. See [section 16](#16-honest-limitations-and-future-work).

## 5. Technology used

| Part | Tools |
|---|---|
| Frontend | React 18, TypeScript, Vite, Tailwind CSS v4, i18next (English / Hindi / Marathi), Leaflet maps |
| Backend | Python, FastAPI, SQLAlchemy 2, JWT login (PyJWT), bcrypt password hashing, Pillow (photo GPS) |
| Database | SQLite by default (no setup); PostgreSQL optional via Docker |
| AI | PyTorch, Hugging Face Transformers (MuRIL), torchvision (MobileNetV3), scikit-learn (TF-IDF + Logistic Regression) |
| Free outside services | OpenStreetMap tiles, Nominatim (address lookup), Overpass (nearby places) |
| Tests | pytest, httpx |

## 6. Project folder structure

```
nagar-seva/
├── backend/
│   ├── app/
│   │   ├── main.py              starts the API, seeds demo data on first start
│   │   ├── config.py            all settings (read from .env)
│   │   ├── models.py, schemas.py, database.py, auth.py
│   │   ├── seed.py              departments, categories, demo users
│   │   ├── routers/             auth, complaints, officer, admin, public, geo
│   │   └── services/
│   │       ├── classifier.py    loads MuRIL (or the TF-IDF backup)
│   │       ├── image_classifier.py   loads the MobileNetV3 photo model
│   │       ├── routing.py       the confidence gate
│   │       ├── fusion.py        combines photo and text
│   │       ├── priority.py      location-only priority
│   │       ├── geo.py           map, address and photo-GPS checks
│   │       └── severity.py      emergency phrase list (legacy scoring kept for old rows)
│   ├── tests/                   automatic tests
│   └── export_data.py           exports admin corrections as training data
├── frontend/
│   ├── src/
│   │   ├── pages/               Landing, Login, NewComplaint, MyComplaints, Officer, Admin*, Guide, Profile
│   │   ├── components/          ComplaintCard, Layout, MapView, Badges ...
│   │   └── locales/             en.json, hi.json, mr.json (all screen text)
│   └── package.json
├── ml/
│   ├── data/                    complaint CSV files (text training and test data)
│   ├── models/                  model.joblib (TF-IDF), image_mobilenetv3.pth, image_classes.json,
│   │                            routing_config.json   (the MuRIL folder is NOT in GitHub, see 7.6)
│   ├── reports/                 accuracy numbers and charts
│   ├── train_muril.py           fine-tune MuRIL and compare with TF-IDF
│   ├── muril_gate_curve.py      coverage vs accuracy, used to pick the threshold
│   ├── build_image_dataset.py   prepare the photo dataset
│   ├── train_image_model.py     fine-tune MobileNetV3
│   └── src/                     older TF-IDF baseline scripts
├── docs/                        ROUTING_AND_PRIORITY.md, PROJECT_BRIEF.md, progress.md
├── requirements.txt             backend + core packages
├── requirements-ai.txt          optional: torch, torchvision, transformers
├── docker-compose.yml           optional PostgreSQL
└── .env.example                 copy to .env
```

## 7. Run it on your own laptop (step by step)

You will start **two programs** at the same time: the **backend** (Python, port 8000) and the **frontend**
(the website, port 5173). Keep both terminal windows open.

### 7.1 What you need first

| Tool | Version | Check with | Download |
|---|---|---|---|
| **Python** | 3.10 or newer (3.11 recommended) | `python --version` | https://www.python.org/downloads/ (tick **Add Python to PATH** on Windows) |
| **Node.js** (includes npm) | 18 or newer (20 LTS recommended) | `node --version` | https://nodejs.org |
| **Git** | any | `git --version` | https://git-scm.com/downloads |
| A browser | Chrome, Edge or Firefox | | |

Optional: **Docker Desktop** (only for PostgreSQL), and about **3 GB** of free disk space if you install the AI packages.
An internet connection is needed for installing packages and for the map (OpenStreetMap).

### 7.2 Download the project

**Option A: with Git (recommended)**

```bash
git clone https://github.com/IshantJadhavR/nagar-seva.git
cd nagar-seva
```

**Option B: without Git.** On the GitHub page click the green **Code** button, choose **Download ZIP**, extract it, and
open a terminal inside the extracted folder (`nagar-seva`).

### 7.3 Backend setup (Terminal 1)

Run all backend commands from the **project root folder** (the one that contains `backend`, `frontend` and `ml`).

**Windows (PowerShell):**

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

If PowerShell says scripts are blocked, run `Set-ExecutionPolicy -Scope Process Bypass` once and activate again.

**macOS / Linux:**

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Create your settings file (optional but recommended):

```bash
# Windows PowerShell
copy .env.example .env
# macOS / Linux
cp .env.example .env
```

Then open `.env` and replace the `SECRET_KEY` value with a long random text. You can generate one with:

```bash
python -c "import secrets; print(secrets.token_hex(32))"
```

Start the backend:

```bash
uvicorn backend.app.main:app --reload
```

When you see `Application startup complete`, the API is running at **http://127.0.0.1:8000**. Open
**http://127.0.0.1:8000/docs** to see the interactive API page. On the first start the database file
(`backend/complaints.db`) and the demo users are created automatically.

### 7.4 Frontend setup (Terminal 2, a new window)

```bash
cd frontend
npm install
npm run dev
```

Open **http://localhost:5173** in your browser. That is the Nagar Seva website.

> If your backend is not on `http://127.0.0.1:8000`, copy `frontend/.env.example` to `frontend/.env` and change
> `VITE_API_URL`.

### 7.5 Optional: switch on the photo model (MobileNetV3)

The trained photo model (`ml/models/image_mobilenetv3.pth`) is already in the repository, but it needs PyTorch. Without
PyTorch the app still works: photos are stored and shown to staff, but they are **not analysed**.

In Terminal 1 (with `.venv` activated), stop the backend with `Ctrl+C`, then:

```bash
pip install -r requirements-ai.txt
uvicorn backend.app.main:app --reload
```

If the download is too big, install the smaller CPU-only build of PyTorch first:

```bash
pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu
pip install transformers
```

### 7.6 Optional: switch on the MuRIL text model

GitHub does not allow files over 100 MB, and the fine-tuned MuRIL weights are about **950 MB**
(`ml/models/muril/model.safetensors`). That folder is therefore **not** in the repository. You have three choices:

* **A. Do nothing (easiest).** The app automatically uses the lightweight **TF-IDF + Logistic Regression** model
  (`ml/models/model.joblib`). Everything works; text accuracy is lower, especially for Marathi (about 73% against 88%).
* **B. Get the trained folder from the project owners.** Download the `muril` folder from the link the owners share
  (`<<< OWNERS: paste your Google Drive / Hugging Face link here >>>`) and place it at `ml/models/muril/`.
  It must contain `config.json`, `model.safetensors`, `tokenizer.json`, `tokenizer_config.json`, `vocab.txt`,
  `special_tokens_map.json` and `muril_meta.json`. Then install the AI packages (section 7.5) and restart the backend.
* **C. Train it yourself** with `python ml/train_muril.py` (see [section 12](#12-retrain-the-models-optional)). This needs
  the AI packages and is slow on a CPU, so a free GPU such as Google Colab or Kaggle is recommended.

How to check which text model is running: log in and submit a Marathi complaint such as
*"रस्त्यावर मोठा खड्डा आहे"*. With MuRIL it should be classified as Roads with high confidence. You can also force a model
with `TEXT_MODEL=tfidf` or `TEXT_MODEL=muril` in `.env` (see section 9).

### 7.7 Stop and start again

* Stop a program with `Ctrl+C` in its window.
* Next time, you only need: activate `.venv`, then `uvicorn backend.app.main:app --reload` (Terminal 1) and
  `npm run dev` inside `frontend` (Terminal 2).
* To start with an empty database, stop the backend, delete `backend/complaints.db` and `backend/uploads/`,
  and start it again.

### 7.8 Build the website for deployment (optional)

To put the project online for free, follow **[docs/DEPLOYMENT.md](docs/DEPLOYMENT.md)**.

```bash
cd frontend
npm run build        # checks the TypeScript code and creates frontend/dist
npm run preview      # serves the built site locally
```

## 8. Demo accounts and a quick tour

These accounts are created automatically for the **demo only**. Change or remove them before any real use.

| Role | Email | Password |
|---|---|---|
| Admin | `admin@example.com` | `Admin@123` |
| Citizen | `citizen@example.com` | `Citizen@123` |
| Officer (Roads, Public Works) | `public.officer1@example.com` | `Officer@123` |
| Officer (Garbage) | `solid.officer1@example.com` | `Officer@123` |
| Officer (Water Supply) | `water.officer1@example.com` | `Officer@123` |
| Officer (Drainage) | `drainage.officer1@example.com` | `Officer@123` |
| Officer (Streetlight) | `electrical.officer1@example.com` | `Officer@123` |
| Officer (Public Health) | `health.officer1@example.com` | `Officer@123` |
| Officer (Encroachment) | `building.officer1@example.com` | `Officer@123` |

Each department also has `officer2` (for example `public.officer2@example.com`). Citizens can create their own account
with **Sign up**. Officer and admin accounts cannot be created on the website; they are created by the administration.

**A 3-minute tour**

1. Choose a language (EN, हिन्दी or मराठी) at the top right.
2. Log in as the **citizen**. Add a photo (any road, garbage or drain photo), tap the map, add a few words, and **Submit**.
3. Log in as the **admin**. Open **Review queue** to see uncertain cases, and **Analytics** to see the numbers.
4. Log in as the matching **officer**, open the complaint, press **Start work**, then **Mark resolved** with a note.
5. Log in as the citizen again and **confirm** or **reopen** the complaint.

## 9. Settings (`.env`)

All settings are optional. Put them in a file named `.env` in the project root (copy `.env.example`). This file is
git-ignored and must **never** be committed.

| Variable | Default | Meaning |
|---|---|---|
| `SECRET_KEY` | `dev-secret-change-me` | Secret used to sign login tokens. **Set your own.** |
| `DATABASE_URL` | SQLite file `backend/complaints.db` | Database address. For PostgreSQL see section 10. |
| `TOKEN_MINUTES` | `480` | How long a login lasts. |
| `UPLOAD_DIR` | `backend/uploads` | Where photos are stored. |
| `CORS_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` | Websites allowed to call the API. |
| `TEXT_MODEL` | `auto` | `auto` (MuRIL if available, else TF-IDF), `muril` or `tfidf`. |
| `MURIL_DIR` | `ml/models/muril` | Folder of the fine-tuned MuRIL model. |
| `ROUTE_THRESHOLD` | from `muril_meta.json` (0.85) | Minimum confidence for automatic routing. |
| `ROUTE_MARGIN` | from `muril_meta.json` (0.10) | Required gap between the top two categories. |
| `IMAGE_MODEL` | `auto` | `auto` or `off` (do not analyse photos). |
| `IMAGE_MIN_CONF` | `0.60` | Minimum photo confidence for the photo to count. |
| `PUBLIC_PLACE_RADIUS_M` | `200` | Distance in metres for High priority. |
| `ACT_DAYS` / `ACT_DAYS_HIGH` / `WORK_DAYS` | `3` / `1` / `7` | Deadlines (days) after which the admin is alerted. |
| `ESCALATION_CHECK_MINUTES` | `60` | How often overdue complaints are checked (`0` = off). |
| `FAKE_STRIKES_VERIFY` / `FAKE_STRIKES_BLOCK` | `2` / `3` | Strikes that trigger verification and blocking. |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM` | empty | Email sending (a free Gmail app password works). Empty = messages are only logged. |
| `SMS_PROVIDER` (`twilio` or `webhook`) and its keys | empty | Optional SMS gateway. Empty = SMS only logged. |
| `ADMIN_EMAIL`, `ADMIN_PASSWORD`, `OFFICER_PASSWORD`, `SEED_DEMO_CITIZEN` | demo values | Accounts created on the **first** start. Change them for a public link. |
| `SERVE_FRONTEND`, `BACKGROUND_JOBS`, `PUBLIC_URL` | `1`, `1`, empty | Serve `frontend/dist` from the API; run the hourly scan and email sender; link shown in emails. |

The frontend has its own optional `frontend/.env` with `VITE_API_URL` (default `http://127.0.0.1:8000`).

## 10. Optional: PostgreSQL instead of SQLite

SQLite needs no setup and is perfect for a demo. For a "real" database:

```bash
docker compose up -d
```

Then in `.env` add:

```
DATABASE_URL=postgresql+psycopg2://complaints:complaints@localhost:5432/complaints
```

and restart the backend. The tables and demo users are created automatically.

## 11. Run the tests

From the project root with `.venv` activated:

```bash
pytest backend/tests -q
```

All tests should pass. The tests do not need the real AI models: they use small stand-ins, so they also run on a laptop
without PyTorch.

## 12. Retrain the models (optional)

You do **not** need this to run the app. Use it if you want to reproduce or improve the models.

### 12.1 Text model (MuRIL)

```bash
pip install -r requirements-ai.txt
cd ml
python train_muril.py                 # trains TF-IDF baseline and MuRIL, compares them, saves ml/models/muril
python train_muril.py --tfidf-only    # only the fast baseline (no GPU needed)
python muril_gate_curve.py            # coverage vs accuracy curve, used to choose the 0.85 threshold
```

The first run downloads `google/muril-base-cased` from Hugging Face (needs internet). Training on a CPU can take hours;
use Google Colab or Kaggle with a free GPU if you can. The training data is in `ml/data/`:

| File | Content |
|---|---|
| `nagarseva_complaints_v2_all.csv` | 1,200 complaints: 400 each in English, Hindi and Marathi (split 70/15/15 inside the script) |
| `complaints_train.csv` | 4,800 English and Hindi complaints |
| `complaints_external_pool.csv` | 761 extra complaints |
| `complaints_test.csv`, `complaints_external_test.csv` | older test sets, never used for training |

The script removes any training sentence that also appears in validation or test data.

### 12.2 Photo model (MobileNetV3)

The photo datasets are **not included** in the repository (size and licences). To rebuild them, download the public
datasets and place them under `ml/data_images/` in the layout that `ml/build_image_dataset.py` expects:

| Folder | Dataset |
|---|---|
| `ml/data_images/qr4change/` | "Urban Civic Issues Image Dataset: Potholes and Garbage" |
| `ml/data_images/streetlight_chennai/` | Street-Light-Dataset (Chennai) |
| `ml/data_images/drain_overflow/` | "drain overflow" (YOLOv8 export) |
| `ml/data_images/flood10k/` | Flood10k flood classification dataset |

Check each dataset's licence before reuse. Then:

```bash
cd ml
python build_image_dataset.py      # picks, de-duplicates and splits the photos into data_images/final
python train_image_model.py        # trains, calibrates and saves models/image_mobilenetv3.pth
python train_image_model.py --predict some_photo.jpg    # try one photo
```

### 12.3 Learn from admin corrections

Every time the admin corrects a category, that decision is stored. `backend/export_data.py` exports those corrections so
they can be added to the training data later.

## 13. API overview

Start the backend and open **http://127.0.0.1:8000/docs** for the full interactive list. The main endpoints:

| Area | Endpoint | Who |
|---|---|---|
| Login | `POST /register`, `POST /login`, `GET /me`, `POST /password`, `PUT /phone` | everyone |
| Complaints | `POST /complaints/submit` (photo and/or text, multipart), `GET /complaints/mine`, `GET /complaints/{id}`, `POST /complaints/{id}/confirm`, `POST /complaints/{id}/reopen` | citizen |
| Officer | `GET /officer/complaints`, `PATCH /officer/complaints/{id}/status`, `POST .../wrong-location`, `POST .../help` | officer |
| Admin | `GET /admin/review-queue`, `POST /admin/complaints/{id}/route`, `POST .../location`, `POST .../help-reply`, `POST .../reject` (`fake: true` gives a strike), `GET /admin/analytics`, `GET/PATCH /admin/categories` | admin |
| Deadlines and accounts | `GET /admin/overdue`, `POST /admin/escalate-now`, `GET /admin/suspected-fake`, `GET /admin/users/flagged`, `POST /admin/users/{id}/verify`, `.../block`, `.../unblock`, `GET /admin/outbox` | admin |
| Officer (extra) | `POST /officer/complaints/{id}/suspect-fake` | officer |
| Messages | `GET /notifications`, `POST /notifications/read-all`, `POST /notifications/{id}/read`, `PUT /auth/notifications` | everyone |
| Location | `POST /geo/check`, `POST /geo/photo-gps` | citizen |
| Public | `GET /public/stats`, `GET /health` | anyone |

Responses for citizens never contain priority, urgency, confidence or the model's reasons.

## 14. Privacy and safety

* **Role-based access:** citizens see only their own complaints, officers only complaints assigned to them, the admin sees all.
* **Passwords** are stored hashed (bcrypt). Login uses signed JWT tokens.
* **Phone numbers** are optional. Only the admin sees them. An officer sees a number only if the admin shares it for
  **one open complaint**, and that sharing is logged.
* **Human in the loop:** uncertain, conflicting, "Other" and emergency complaints always go to a person.
* **Rejected complaints are kept** in the database with the reason; nothing is silently deleted.
* **Secrets** (`.env`) and uploaded photos are git-ignored. Demo passwords are for demonstration only.
* Photos are served by random file names; for a real deployment use authenticated or signed URLs.

## 15. Troubleshooting

| Problem | What to do |
|---|---|
| `python` or `pip` is not recognised | Reinstall Python and tick **Add Python to PATH**, or try `py` instead of `python` on Windows. |
| PowerShell blocks `.venv\Scripts\activate` | Run `Set-ExecutionPolicy -Scope Process Bypass`, then activate again. |
| `ModuleNotFoundError: backend` | You are not in the project root. `cd` to the folder that contains `backend`, `frontend` and `ml`, and run `uvicorn backend.app.main:app --reload` there. |
| Website says "Cannot reach the server" | The backend is not running. Start it (section 7.3) and keep its window open. Open the site on **port 5173**. |
| `Address already in use` (port 8000 or 5173) | Another copy is running. Close it, or use another port: `uvicorn backend.app.main:app --port 8001` and set `VITE_API_URL` accordingly. |
| `npm install` fails | Check `node --version` (need 18+). Delete `frontend/node_modules` and run `npm install` again. |
| Map is grey or has no tiles | You need an internet connection (OpenStreetMap tiles). |
| Photos are saved but not analysed | PyTorch is not installed. Run `pip install -r requirements-ai.txt` (section 7.5). |
| Everything is sent to the admin queue | Normal for vague text or unclear photos. Try a clear photo or a clearer sentence. |
| Marathi/Hindi text is classified poorly | You are probably using the TF-IDF backup. Add the MuRIL folder (section 7.6). |
| Backend crashes with a database error after a code update | Stop it, delete `backend/complaints.db`, start again (this removes demo complaints). |
| Address or place lookup shows "not available" | Free map services (Nominatim, Overpass) are rate-limited or offline. The complaint is still accepted. |
| Login says wrong role | Use the matching tab (Citizen / Officer / Admin) on the login page. |

## 16. Honest limitations and future work

**Limitations**

* The photo model knows only four problems (Roads, Garbage, Drainage, Streetlight) plus "Unclear". Water Supply, Public
  Health and Encroachment are decided from text only.
* Photo accuracy (93.1%) was measured on images from the **same public sources** as the training photos. Real photos
  taken by citizens (night, blur, odd angles) have not been tested yet and may often come out "Unclear".
* The text training data is partly **generated**. MuRIL scored 88.3% on a small (180 row) English/Hindi/Marathi test set.
* OpenStreetMap coverage can be thin in villages, so nearby school/hospital checks may miss places. Photo GPS works only
  if the photo still has location data (many apps remove it).
* The fine-tuned MuRIL weights are too large for GitHub and must be shared separately.

**Future work**

* Collect and test on real citizen photos; add photo classes for water leakage, health and encroachment.
* Read the stamped address on geo-tag photos using OCR.
* Hinglish support, SMS / WhatsApp notifications, a mobile app, staff management pages.

## 17. Glossary

| Term | Meaning |
|---|---|
| **Classification** | Choosing one label (category) for a complaint. |
| **MuRIL** | Google's BERT-type language model for Indian languages. |
| **BERT / Transformer** | A neural network that understands text by letting words look at each other (attention). |
| **MobileNetV3 / CNN** | A small image-recognition neural network that learns filters for edges, textures and objects. |
| **Fine-tuning** | Extra training of an already-trained model on our own data. |
| **Pre-training / transfer learning** | Re-using what a model learned on huge general data (language, or ImageNet photos). |
| **Epoch** | One full pass over the training data. |
| **Softmax** | Turns raw scores into percentages that add up to 100. |
| **Confidence** | The top percentage the model gives. |
| **Calibration / temperature scaling** | Adjusting confidence so "90% sure" really is right about 90% of the time. |
| **Threshold and margin** | The minimum confidence and the minimum gap to the runner-up needed for automatic routing. |
| **Auto-routing** | Sending a complaint to a department with no human decision. |
| **Admin review queue** | The list of complaints a person must decide. |
| **TF-IDF + Logistic Regression** | A simple, fast text model used as our backup. |
| **Train / validation / test** | Study material, practice exam, final exam. The test data is never used for training. |
| **Accuracy, precision, recall, F1** | Ways to measure how often the model is right. |
| **ECE** | How far the model's confidence is from its real accuracy (lower is better). |
| **EXIF GPS** | Location stored inside a photo file by the phone camera. |
| **Nominatim / Overpass** | Free OpenStreetMap services for addresses and for nearby places. |
| **JWT** | A signed token that proves you are logged in. |
| **Seed** | Starter data (departments, categories, demo users) created automatically. |
| **Virtual environment (`.venv`)** | A private folder of Python packages for this project only. |

## 18. Team, credits and licence

**Team (Group 21):** Snehal A. Bhosale, Ritesh N. Deshmukh, Jayesh K. Girase, Ishant R. Jadhav
**Guide:** Dr. S. N. Gunjal
**Institute:** Sanjivani College of Engineering, Kopargaon (Department of Computer Engineering), B.Tech 2026-27.

**Credits**

* MuRIL: S. Khanuja et al., *MuRIL: Multilingual Representations for Indian Languages*, arXiv:2103.10730, 2021.
* MobileNetV3: A. Howard et al., *Searching for MobileNetV3*, ICCV 2019.
* Map data © OpenStreetMap contributors. Public image datasets belong to their respective authors; check their licences.

**Licence:** this is an academic final-year project. No open-source licence has been chosen yet, so please ask the authors
before reusing it commercially.
