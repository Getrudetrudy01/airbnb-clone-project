# Deploying to Render (with a Neon database)

Render runs one **web service**: Django serving the API, the admin and the built React app on the same domain. The **PostgreSQL** database lives on [Neon](https://neon.com), because Render's free databases expire 30 days after they're created and are deleted two weeks later. Neon's free plan doesn't expire.

```
 browser ──▶ keyhouse  (Render web service, Docker, free plan)
              ├─ /          React app
              ├─ /api/...   Django REST API ──────▶ Stripe
              └─ /admin/    Django admin
                    │
                    ▼
             Neon PostgreSQL  (free plan, sleeps when idle)

 cron-job.org ──▶ /api/health/live/ every 10 minutes, so Render never puts the service to sleep
              └─▶ /api/tasks/run/   every 3 hours: releases unpaid rides, refunds rides no driver took
```

The web service is described in [`render.yaml`](../render.yaml). Every time it starts, [`scripts/start.sh`](../scripts/start.sh) runs migrations, creates the admin account if it doesn't exist yet, optionally loads demo data, then starts Gunicorn. Running it again changes nothing, so restarts are safe.

**Already running Keyhouse on Render with Render's own database?** Skip to [Moving an existing service to Neon](#moving-an-existing-service-to-neon).

## Before you start

- CI is green on `main` (Actions tab on GitHub).
- A Render account. Signing up with GitHub is easiest, because Render then sees your repositories.
- A Neon account (free, no card needed).
- Optional now, needed later: your Stripe **test** secret key (`sk_test_…`).

## 1. Create the Neon database

1. In Neon: **New project**. Name it `keyhouse`, choose the newest Postgres version, and pick the region closest to your Render service. Render's default region is Oregon, so choose **AWS US West 2 (Oregon)**.
2. On the project dashboard, click **Connect**. Leave **Connection pooling** switched **off** and copy the connection string. It looks like:

   ```
   postgresql://neondb_owner:…@ep-something-123456.us-west-2.aws.neon.tech/neondb?sslmode=require&channel_binding=require
   ```

   Use the direct string, the one whose host doesn't contain `-pooler`. The pooled one runs PgBouncer in transaction mode, which needs extra Django settings Keyhouse doesn't use.

Keep this string private: it contains the database password.

## 2. Create the web service from the Blueprint

1. In Render: **New → Blueprint**.
2. Connect **Getrudetrudy01/airbnb-clone-project** and pick the `main` branch. Render reads `render.yaml` and lists one resource: `keyhouse` (web service).
3. Render asks for the variables marked as secrets:

   | Variable | What to enter |
   |---|---|
   | `DATABASE_URL` | The Neon connection string from step 1 |
   | `DJANGO_SUPERUSER_EMAIL` | The email you'll use to log in to `/admin/` |
   | `DJANGO_SUPERUSER_PASSWORD` | A strong password for that account |
   | `STRIPE_SECRET_KEY` | Your `sk_test_…` key, or leave empty for now |
   | `STRIPE_WEBHOOK_SECRET` | Leave empty. You'll get it in step 6. |

   `SECRET_KEY` isn't in this list: Render generates a random one for you.
4. Click **Apply**. The first build takes about 5–10 minutes, because it builds the React app and then the Python image. Follow it in the service's **Logs** tab.

**Check it worked:** open `https://<service-name>.onrender.com/api/health/`. It should show `{"status":"ok"}`, which means Django reached Neon. Then open the home page and log in at `/admin/` with the account from step 3.

> If Render added a suffix to the name (e.g. `keyhouse-ab12`), use the URL shown at the top of the service page.

## 3. Optional: demo data

For a portfolio or demo site: service → **Environment** → set `SEED_DEMO` to `True` → **Save, rebuild and deploy**. The next start creates 12 listings with photos, demo hosts and guests, and a demo driver with a car (password `Keyhouse-demo-2026`). Set it back to `False` afterwards. It won't create duplicates either way.

The demo photos ship with the app as static files, so unlike uploaded photos they survive restarts without a bucket. **Seeded before photos or rides were added?** Run the seed again the same way: it keeps the existing demo data and only adds what's missing: photos, the listings' map locations and time zones, and the demo driver.

Don't do this on a site with real users.

## 4. Keep it awake (no cold starts)

Render's free plan puts a service to sleep after 15 minutes without visitors, and the next visit then takes about a minute. A free uptime pinger prevents that:

1. Sign up at [cron-job.org](https://cron-job.org) (free).
2. **Create cronjob**:
   - **URL:** `https://<service-name>.onrender.com/api/health/live/`
   - **Schedule:** every 10 minutes
   - Optional: turn on failure notifications, so you hear when the site is down.
3. Save, then use **Test run**. It should succeed with status 200.

Why this URL and these settings:

- `/api/health/live/` answers without touching the database. Neon's free plan includes 100 compute hours a month and pauses the database after 5 minutes of inactivity. If the pinger hit `/api/health/`, which does check the database, Neon would never pause and would run out of hours mid-month.
- `CONN_MAX_AGE=0` (set in `render.yaml`) closes the database connection after each request, for the same reason.
- Render's free plan includes 750 instance hours a month. One service kept awake all month uses about 744, so this fits, but it leaves no free hours for a second free service on the same account.

When Neon has paused, the first request that needs the database waits about half a second while it wakes. Visitors won't notice.

### Scheduled tasks for rides

A few things need doing on a timer: releasing rides that weren't paid in time, and **refunding** paid rides that no driver accepted by an hour before pickup. Guests see those rides as cancelled straight away either way; the job records it and sends the refund. Render's free plan has no cron, so cron-job.org runs it too:

1. In Render → `keyhouse` → **Environment**, copy the value of `CRON_SECRET` (the Blueprint generates one; add it yourself if your service predates it).
2. In cron-job.org, **Create cronjob**:
   - **URL:** `https://<service-name>.onrender.com/api/tasks/run/`
   - **Schedule:** every 3 hours
   - **Advanced → Request method:** `POST`
   - **Advanced → Headers:** `Authorization` = `Bearer <CRON_SECRET>`
3. **Test run** should return status 200 with counts, e.g. `{"unpaid_bookings": 0, "lapsed_rides": 0}`.

Why every 3 hours rather than every 10 minutes: unlike the pinger, this job uses the database, and each run keeps Neon awake for about 5 minutes. Every 3 hours costs about 20 of the 100 free compute hours a month; every 10 minutes would use them all. The trade-off is that a refund for an unaccepted ride can take up to 3 hours to go through. With a paid database, run it every 10 minutes.

## 5. Keep uploaded photos

Free Render services have no permanent disk, so photos uploaded by hosts disappear whenever the service restarts or redeploys. Store them in a bucket instead. Cloudflare R2 has a free tier:

1. In Cloudflare: **R2 → Create bucket**, e.g. `keyhouse-media`.
2. **R2 → Manage API tokens → Create API token** with *Object Read & Write* on that bucket. Copy the access key ID and secret.
3. Optional but recommended: in the bucket's **Settings**, enable public access (the `r2.dev` URL) so photo links don't expire.
4. In Render → `keyhouse` → **Environment**, add:

   | Variable | Value |
   |---|---|
   | `AWS_STORAGE_BUCKET_NAME` | `keyhouse-media` |
   | `AWS_ACCESS_KEY_ID` | from step 2 |
   | `AWS_SECRET_ACCESS_KEY` | from step 2 |
   | `AWS_S3_ENDPOINT_URL` | `https://<account-id>.r2.cloudflarestorage.com` |
   | `AWS_S3_REGION_NAME` | `auto` |
   | `AWS_S3_CUSTOM_DOMAIN` | the bucket's public host, e.g. `pub-xxxx.r2.dev` (only if you did step 3) |

## 6. Payments (Stripe test mode)

1. Stripe dashboard (test mode) → **Developers → Webhooks → Add endpoint**.
2. Endpoint URL: `https://<your-service>.onrender.com/api/payments/webhook/`
3. Events: `checkout.session.completed`, `checkout.session.expired`, `checkout.session.async_payment_succeeded`, `checkout.session.async_payment_failed`.
4. Copy the signing secret (`whsec_…`) into `STRIPE_WEBHOOK_SECRET` on Render. Also set `STRIPE_SECRET_KEY` if you skipped it earlier.

## 7. Recommended settings

- **Deploy only after CI passes:** service → **Settings → Build & Deploy → Auto-Deploy** → *After CI Checks Pass*. A failing test then never reaches the live site.
- **HSTS:** once HTTPS works, set `SECURE_HSTS_SECONDS` to `31536000`.

## 8. Smoke test

- [ ] `/api/health/` returns `{"status":"ok"}` (the database is reachable)
- [ ] `/api/health/live/` returns `{"status":"ok"}`
- [ ] The home page lists stays (see step 3 if it's empty)
- [ ] Sign up, log in, and open `/trips` directly in a new tab
- [ ] Book a stay and pay with `4242 4242 4242 4242`, any future date, any CVC
- [ ] The trip turns **Confirmed** within a few seconds
- [ ] As a host, upload a photo, then **Manual Deploy → Restart service**, and check the photo is still there
- [ ] `/admin/` works
- [ ] As the demo guest, book a stay and pay, then **Book a ride** from that trip and pay for it
- [ ] **Explore as a driver** shows that ride under *Waiting for a driver*; accept it, and the guest's trip shows the driver and car
- [ ] cron-job.org's **Test run** of `/api/tasks/run/` returns 200
- [ ] An hour later, the home page still loads instantly (the pinger is working)

## Moving an existing service to Neon

For a Keyhouse service that was created from the older Blueprint, with a Render database (`keyhouse-db`).

1. **Create the Neon database** as in [step 1](#1-create-the-neon-database). Pick the Neon region closest to your service's region, shown on the service's **Settings** page.
2. **Optional: copy your existing data.** Skip this for a demo site, because step 5 below recreates the demo data. You can only copy data while Render still has the database: it's deleted 14 days after it expires. On your computer, with PostgreSQL's client tools installed:

   ```bash
   # Render: keyhouse-db → Connect → External Database URL
   pg_dump --no-owner --no-acl "<Render external URL>" > keyhouse.sql
   psql "<Neon connection string>" < keyhouse.sql
   ```

3. **Point the service at Neon:** Render → `keyhouse` → **Environment**:
   - Edit `DATABASE_URL` and paste the Neon connection string. If the variable is linked to `keyhouse-db`, remove the link first, then add it back as a plain value.
   - Add `CONN_MAX_AGE` = `0`.
   - Click **Save, rebuild and deploy**.
4. **Update the health check:** **Settings → Health Check Path** → `/api/health/live/`. This also happens automatically the next time the Blueprint syncs from `render.yaml`.
5. **For a demo site:** set `SEED_DEMO` to `True` and redeploy, as in [step 3](#3-optional-demo-data). Then set it back to `False`.
6. **Check** `/api/health/` returns `{"status":"ok"}` and the home page lists stays.
7. **Set up the pinger** ([step 4](#4-keep-it-awake-no-cold-starts)).
8. **Delete `keyhouse-db`** in Render once everything works. Removing a database from `render.yaml` doesn't delete it from Render.

## What the free plans mean

| Limit | Effect on Keyhouse |
|---|---|
| Render puts the service to sleep after 15 minutes without visitors | Prevented by the pinger (step 4). Without it, the first visit afterwards takes up to a minute. |
| Render: 750 instance hours a month | Enough to keep one service awake all month, not two. |
| Neon: 100 compute hours a month, 1 GB storage | Plenty for a demo, as long as the database can pause when idle (step 4 explains how). |
| Neon pauses the database after 5 minutes idle | The next request waits about half a second. |
| No cron jobs | cron-job.org calls `/api/tasks/run/` instead ([scheduled tasks](#scheduled-tasks-for-rides)). Unpaid reservations stop holding dates by themselves; the job records that and refunds rides no driver took. On a paid plan you can use a Render Cron Job running `python manage.py run_scheduled_tasks` instead. |
| No permanent disk on Render | Use a bucket for photos (step 5). |

## Using your own domain

Service → **Settings → Custom Domains** → add it and follow the DNS instructions. Then set:

| Variable | Value |
|---|---|
| `ALLOWED_HOSTS` | `keyhouse.example.com` |
| `CSRF_TRUSTED_ORIGINS` | `https://keyhouse.example.com` |
| `FRONTEND_URL` | `https://keyhouse.example.com` |

Update the Stripe webhook URL and the cron-job.org URL to the new domain as well.

## Troubleshooting

| Symptom | Likely cause |
|---|---|
| Deploy fails with `no such file or directory: scripts/start.sh` | The Blueprint is pointing at an old branch. Use `main`. |
| Deploy fails during `migrate` | `DATABASE_URL` is missing or wrong. Paste Neon's connection string again, including `?sslmode=require`. |
| `/api/health/` returns 503 but `/api/health/live/` works | Django is running but can't reach Neon. Check `DATABASE_URL`, and that the Neon project hasn't been deleted. |
| Errors mentioning `prepared statement` or `cursor does not exist` | The pooled (`-pooler`) connection string is in use. Switch to the direct one. |
| Neon says the compute-hours limit was reached | Something is keeping the database awake: check `CONN_MAX_AGE` is `0` and the pinger uses `/api/health/live/`. |
| The site is slow on the first visit again | The pinger stopped. Check its history on cron-job.org. |
| `Bad Request (400)` | A custom domain that's missing from `ALLOWED_HOSTS`. |
| `CSRF verification failed` on `/admin/` | Add the site's `https://` origin to `CSRF_TRUSTED_ORIGINS`. |
| Can't log in to `/admin/` | `DJANGO_SUPERUSER_*` were empty on the first start. Set them and restart. The account is only created if it doesn't exist. |
| Payments say "isn't set up on this server yet" | `STRIPE_SECRET_KEY` is missing. |
| Trips stay "Awaiting payment" after paying | The Stripe webhook URL or `STRIPE_WEBHOOK_SECRET` is wrong. Stripe's webhook page shows failed deliveries. |
| Photos vanish after a while | No bucket configured (step 5). |
| Out-of-memory restarts | Lower `WEB_CONCURRENCY` to `1`. |
