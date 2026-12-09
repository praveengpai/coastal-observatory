# Deploying a new observatory with Docker (any country, any setting)

This takes a fresh Linux server to a running observatory with its own profile. It does not touch any existing
deployment. The live Kerala server keeps `OBS_PROFILE=kerala-coastal`, which is also the default.

## 1. Make the profile (about an hour)

```bash
git clone https://github.com/praveengpai/coastal-observatory && cd coastal-observatory
cp -r profiles/lake-victoria-riverine profiles/my-observatory     # start from the closest example
```

Edit `profiles/my-observatory/profile.yaml`:

1. `deployment`: set `id: my-observatory`, the name, `setting`, `country`, `timezone` (IANA, e.g. `Asia/Dhaka`)
   and `centre` (lat/lon used for weather).
2. `languages`: set `field` to the second language code (or `null` for English only) and add it to `available`.
3. `phone`: set the country code, the national mobile pattern (a regex without the country code) and the emergency
   numbers.
4. `geography`: set the names of your 3 tiers (for example District / Upazila / Union) and a 2-letter
   household-code prefix.
5. `geography.top_units_seed`: point to `seed/top_units.csv`, with columns `code,name_en,name_ml`. The code has 2
   digits, and name_ml holds the field-language name.
6. `roles.labels`: use your cadre names. Use `roles.disabled` for roles you will not use.
7. `programmes`: name your national surveillance system, animal-disease system, AMR plan and weather service.
8. `standards`: set your national water limits and alert thresholds, with the source in `source`.
9. `modules`: switch off what does not apply. In particular, `tide` and `oh_env` are coastal, and `programmes`
   holds Kerala programme definitions.
10. Replace `partners.json` (labs, vet partner, pilot sites) and `branding`. Put a logo in `branding/`.

Check it before deploying:

```bash
pip install -r requirements.txt
python -c "from app import profile; print(profile.validate(profile.load('my-observatory')) or 'profile OK')"
OBS_PROFILE=my-observatory python -m pytest -q tests/test_profile.py
```

## 2. Run it

```bash
cp .env.example .env
#   set OBS_PROFILE=my-observatory, OBS_SECRET_KEY, OBS_DB_PASSWORD, OBS_PUBLIC_BASE_URL (your domain)
docker compose up -d --build              # Postgres + app + scheduled jobs
docker compose exec app python -m tools.create_user admin "Admin name" admin    # first admin
```

The app listens on 127.0.0.1:8000. Put Caddy or nginx in front for HTTPS (`deploy/install_vps.sh` does this with
Caddy; `docker compose --profile nginx up -d` uses the bundled nginx config).

Open `https://<your domain>/api/profile` to confirm the right profile is live. As admin,
`/api/profile/check` lists the modules that are on and off.

## 3. Field forms

```bash
docker compose exec -e OBS_PROFILE=my-observatory app python forms/build_forms.py forms/dist
```

Then publish the forms to your ODK Central (`tools/setup_central.py`, `tools/publish_forms.py`). Field-language
form text comes from `profiles/my-observatory/i18n/forms_<lang>.json`.

## 4. Before going live

- Translate the pages' UI strings into `profiles/my-observatory/i18n/<lang>.json`. Keys are in `web/i18n/en.json`.
- Read `docs/PORTABILITY_AUDIT.md`. It lists the content that is still Kerala-specific, which you should switch off or adapt.
- Run the full test suite: `python -m pytest -q tests`.
