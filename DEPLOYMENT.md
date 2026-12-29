# Deploying for the study team

Technicians at Colorado State perform the necropsies and enter data daily.
Pathology is read from Frederick. That means one shared database both sites
reach — a copy on each machine would diverge within a week and there would be
no way to reconcile them.

This document is written to be handed to whoever runs your servers.

---

## What to ask for

A small Linux virtual machine at **Colorado State**, because that is where the
animals and the daily data entry are. Frederick reads over the network.

| | |
|---|---|
| CPU | 1 core |
| Memory | 2 GB |
| Disk | 20 GB, plus room for photographs |
| OS | Ubuntu 22.04 LTS or Rocky 9 |
| Network | Reachable from CSU campus and from Frederick, over institutional VPN |
| Software | Python 3.10+, nginx, access to PyPI for seven packages |
| Backup | Nightly snapshot of `/opt/necropsy/data`, retained 30 days |

This is a genuinely small application. Five concurrent users, a few thousand
rows, a few thousand photographs over four years. The 1 core and 2 GB above is
not an underestimate.

### How much data to expect

Over the life of the study: roughly 3,500 animals, perhaps 40,000 sample
records, 10,000 or so photographs. The database itself will stay well under
500 MB. Photographs dominate the disk — budget 1 to 2 MB each.

---

## Do not put this on the public internet

It holds no human subject data and nothing export-controlled, but it is a
research record of a federal contract, and the login is a username and
password with no second factor. Restrict it to the institutional network and
require VPN from outside. Both of the following should be true:

- nginx terminates TLS with a real certificate, not a self-signed one
- the firewall allows 443 only from CSU address ranges and your VPN pool

---

## Installation

```bash
sudo mkdir -p /opt/necropsy
sudo chown "$USER" /opt/necropsy
cd /opt/necropsy

# copy the necropsy_app folder here, then:
python3 -m venv venv
./venv/bin/pip install -r necropsy_app/requirements.txt
./venv/bin/python necropsy_app/selftest.py     # should report all checks passing
```

Generate a fixed secret key. Without one the application makes a new key on
each start, which signs everyone out on every restart:

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(48))"
```

Put the configuration somewhere only the service account can read:

```bash
sudo tee /etc/necropsy.env >/dev/null <<'EOF'
NECROPSY_SECRET_KEY=paste-the-generated-key-here
NECROPSY_DATA_DIR=/opt/necropsy/data
NECROPSY_HOST=127.0.0.1
NECROPSY_PORT=8000
EOF
sudo chmod 600 /etc/necropsy.env
```

`NECROPSY_HOST=127.0.0.1` is deliberate. The application listens only on
loopback; nginx is the only thing that talks to it.

### Run it as a service

`/etc/systemd/system/necropsy.service`:

```ini
[Unit]
Description=NASA GCR Mouse Necropsy and Pathology
After=network.target

[Service]
Type=simple
User=necropsy
Group=necropsy
WorkingDirectory=/opt/necropsy/necropsy_app
EnvironmentFile=/etc/necropsy.env
ExecStart=/opt/necropsy/venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000
Restart=always
RestartSec=5
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=full
ReadWritePaths=/opt/necropsy/data

[Install]
WantedBy=multi-user.target
```

```bash
sudo useradd --system --home /opt/necropsy --shell /usr/sbin/nologin necropsy
sudo chown -R necropsy:necropsy /opt/necropsy
sudo systemctl enable --now necropsy
sudo systemctl status necropsy
sudo journalctl -u necropsy -n 50      # the first-run admin password is here
```

**The administrator password is printed once, at first start.** Read it out of
the journal with the command above, sign in, and change it immediately.

### nginx

```nginx
server {
    listen 443 ssl http2;
    server_name necropsy.colostate.edu;      # whatever name you are given

    ssl_certificate     /etc/ssl/certs/necropsy.crt;
    ssl_certificate_key /etc/ssl/private/necropsy.key;

    # Photographs and spreadsheet uploads
    client_max_body_size 60M;

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host              $host;
        proxy_set_header X-Real-IP         $remote_addr;
        proxy_set_header X-Forwarded-For   $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_read_timeout 120s;
    }
}

server {
    listen 80;
    server_name necropsy.colostate.edu;
    return 301 https://$host$request_uri;
}
```

`client_max_body_size` matters. nginx defaults to 1 MB, which silently rejects
photographs and the animal spreadsheet.

Session cookies are marked `secure` automatically once requests arrive over
HTTPS, which the `X-Forwarded-Proto` header above makes visible.

---

## If it has to be Windows

It runs on Windows unchanged. Use [NSSM](https://nssm.cc) to install it as a
service so it survives a reboot and does not depend on anyone staying logged
in:

```
nssm install NecropsyApp "C:\necropsy\venv\Scripts\uvicorn.exe"
nssm set NecropsyApp AppParameters "app.main:app --host 127.0.0.1 --port 8000"
nssm set NecropsyApp AppDirectory "C:\necropsy\necropsy_app"
nssm set NecropsyApp AppEnvironmentExtra NECROPSY_SECRET_KEY=... NECROPSY_DATA_DIR=C:\necropsy\data
nssm start NecropsyApp
```

Put IIS with URL Rewrite, or nginx for Windows, in front for TLS. The same
rule applies: the application listens on loopback only.

A scheduled task running `py run.py` at logon is **not** a deployment. It stops
when the account logs off and nothing restarts it.

---

## Moving to Postgres

SQLite is genuinely fine here. It handles five concurrent users comfortably,
runs in WAL mode so reading never blocks writing, and the whole database is one
file to back up. Reach for Postgres only if your IT group requires a managed
database, not for performance.

If they do:

```bash
NECROPSY_DATABASE_URL=postgresql+psycopg://necropsy:password@db.example.edu:5432/necropsy
```

and `pip install "psycopg[binary]"`. No application code changes. Migrate the
existing data with `pgloader`, or simply re-import the spreadsheet into the
empty Postgres database if no necropsies have been recorded yet — which is the
easier path and the one to take if you move early.

---

## Accounts

Create one account per person under **Admin → Users**. Do not share a login:
the audit log attributes every change to an account, and a shared account makes
that worthless.

| Role | For |
|---|---|
| `admin` | You. User management, imports, study structure. |
| `pathologist` | Whoever signs out diagnoses. |
| `technician` | CSU staff recording monitoring, deaths, necropsies, samples. |
| `viewer` | Collaborators who should read but not change. |

Each person sets their own password at first sign in.

---

## Backups

Everything is in `NECROPSY_DATA_DIR`: the database, the photographs, the
imported workbooks. Back up that whole folder.

```bash
# /etc/cron.d/necropsy-backup
30 2 * * * necropsy /opt/necropsy/venv/bin/python /opt/necropsy/necropsy_app/backup.py /backup/necropsy --keep 30
```

`backup.py` uses SQLite's own backup, so it is safe while the service is
running. A plain `cp` of the database file is not — WAL mode means you can
capture a torn copy.

Test a restore before you rely on it. Copy a backup folder's contents into a
scratch directory, point `NECROPSY_DATA_DIR` at it, and start the application.

---

## Checks before going live

- [ ] `selftest.py` passes on the server
- [ ] `NECROPSY_SECRET_KEY` is set and the file is `chmod 600`
- [ ] The service starts on boot and restarts on failure
- [ ] HTTPS works with a real certificate; plain HTTP redirects
- [ ] `client_max_body_size` is raised, and a photograph actually uploads
- [ ] Reachable from a CSU workstation and from Frederick over VPN
- [ ] The first-run admin password has been changed
- [ ] One account per person, correct roles
- [ ] A backup has run and a restore has been tested
- [ ] The animal spreadsheet has been imported and the dashboard shows 2,151

---

## A request you can send

> I need a small Linux VM to host a data-tracking application for a
> NASA-funded research contract (NASA HRP, solicitation 80JSC026Q0003). It
> tracks ~3,500 mice through a four-year radiation carcinogenesis study.
>
> **Specification:** 1 core, 2 GB RAM, 20 GB disk, Ubuntu 22.04 or Rocky 9,
> Python 3.10+, nginx. Outbound access to PyPI to install seven open-source
> Python packages. Nightly backup of one directory, 30-day retention.
>
> **Access:** HTTPS, reachable from CSU campus and from a collaborator at
> Frederick National Laboratory over VPN. Not exposed to the public internet.
> Roughly five users.
>
> **Data:** research records only. No human subject data, no PII, nothing
> export-controlled.
>
> Installation and service configuration are documented and I can provide
> them. The application is a self-contained Python web application with no
> external database requirement.
