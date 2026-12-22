# Medical Device Recall Tracker

**See it live: <https://medical-device-recall-tracker.vercel.app>**

Upload a hospital's equipment list and see which devices the FDA has recalled, with the most dangerous recalls first. A daily job downloads the FDA's recalls again and emails staff when something they own is newly affected.

Built with Python, FastAPI and PostgreSQL on the [openFDA device enforcement API](https://open.fda.gov/apis/device/enforcement/).

The recalls are real. The equipment in `data/sample_inventory.csv` is made up, and it was chosen to have plenty of recalls, so don't read anything into how many of its devices match.

## Run it

You need [uv](https://docs.astral.sh/uv/), which installs Python and the packages for you. On Windows, install it from PowerShell, then open a new terminal:

```powershell
winget install --id=astral-sh.uv -e
```

In the project folder, download the recalls (about a minute), then start the page:

```sh
uv run python -m recall_tracker.daily
uv run uvicorn recall_tracker.app:app --reload
```

Open <http://127.0.0.1:8000> and upload `data/sample_inventory.csv`. This way of running it keeps its data in a SQLite file, `recalls.db`.

To run it with PostgreSQL and the daily job, use [Docker](https://www.docker.com/products/docker-desktop/) instead:

```sh
docker compose up --build
```

## Put it online

The public version shows only the made-up equipment list and refuses uploads. It fits the free plans of [Neon](https://neon.com) for the database, GitHub Actions for the daily job, and [Vercel](https://vercel.com) for the page, whose free plan is for non-commercial use.

1. Create a Neon project in the AWS US East 1 region, select **Connect** and copy the connection string. It contains a password, so only paste it into the two places below.
2. In the GitHub repository, open **Settings > Secrets and variables > Actions** and add a repository secret named `DATABASE_URL` with that string.
3. Open **Actions > Daily recall check** and select **Run workflow**. This fills the database.
4. In Vercel, open <https://vercel.com/new> and import the repository. Under **Environment Variables**, add `DATABASE_URL` with the same string and `PUBLIC_DEMO` with `true`, then select **Deploy**.

GitHub turns off scheduled jobs in a public repository after 60 days without activity. The Actions page then shows a button to turn the job back on.

Neon's free plan allows 5 GB of traffic out of the database a month. The recalls list hundreds of megabytes of serial numbers, so the daily job sends them for the database to compare instead of reading them back, and Vercel reuses each page for up to six hours.

## Settings

All are optional environment variables.

| Name | What it does |
| --- | --- |
| `DATABASE_URL` | The database, such as `postgresql+psycopg://user:password@host/name` |
| `PUBLIC_DEMO` | Set it to `true` to show only the made-up list and refuse uploads. On Vercel this is already on, unless you set it to `false`. |
| `RECALL_YEARS` | How many calendar years of recalls to download. The default is 5. |
| `OPENFDA_API_KEY` | A free [openFDA key](https://open.fda.gov/apis/authentication/), for higher request limits |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD` | The mail server. It must support STARTTLS. |
| `ALERT_FROM`, `ALERT_TO` | Who alerts come from and go to |

Without `SMTP_HOST`, alerts are saved as `.eml` files in the `outbox` folder.

## How matching works

Hospital lists and FDA notices describe the same device differently. A list might say `Hillrom, Progressa ICU bed, P7500` where the FDA says `Baxter Healthcare Corporation, Hill-Rom Progressa Bed System`. Each device is scored against every recall by the same manufacturer:

- **Manufacturer, 30%.** Words like "Inc" and "Healthcare" are ignored, misspellings are allowed, and a short table covers companies that recall under another name.
- **Model number, 40%.** `MX40` matches `MX-40` but not `MX400`.
- **Device name, 30%.** Rare words count most, so "Alaris" matters more than "pump".

A device with no model number gets up to 50% from its name instead. A score of 70 or more is a likely match, and 50 to 69 is a possible one. If the recall lists the device's exact serial number, the score is 100. The page shows the reasons for every match.

## How accurate it is

70 devices were each paired with up to 12 recalls, and each pair was labelled by reading the recall. The rules were tuned on 44 of the devices. The other 26 were labelled afterwards and only used to measure the result:

| 26 test devices, 188 pairs, 37 truly covered | Covered recalls found | Flagged pairs that were right |
| --- | --- | --- |
| Likely matches | 76% (28 of 37) | 80% (28 of 35) |
| Likely and possible matches | 95% (35 of 37) | 43% (35 of 81) |

Possible matches are often another model in the same product line. They are shown separately because missing a recall is worse than checking an extra one.

This is a small test, and it can't count a recall that neither the matcher nor a keyword search turned up. Another 22 pairs were too unclear to label and are left out. The labels were made with AI help and have not been checked by a biomedical engineer. To repeat the measurement, or list each mistake:

```sh
uv run python -m evaluation.measure
uv run python -m evaluation.measure --mistakes
```

## Limits

- It covers recalls reported in the last five calendar years, not older ones.
- Ranges such as "serial numbers 1000 to 2000" are not understood, only serial numbers that are written out.
- There is no sign-in, and everyone who opens the page shares one equipment list. Don't put a real hospital's list on a public address.

## Code

- `recall_tracker/fda.py` downloads the recalls.
- `recall_tracker/inventory.py` reads the uploaded CSV or Excel file.
- `recall_tracker/matching.py` scores a device against a recall.
- `recall_tracker/tracker.py` saves everything and works out which matches are new.
- `recall_tracker/alerts.py` writes and sends the emails.
- `recall_tracker/daily.py` is the daily job, and `recall_tracker/app.py` is the web page.

The typeface is [Inter](https://rsms.me/inter/), under the SIL Open Font License in `recall_tracker/static/fonts/`.

## Test it

```sh
uv run pytest
uv run ruff check
```

The tests use made-up recalls, so they need no network. GitHub runs them against PostgreSQL on each push, then starts the Docker version.
