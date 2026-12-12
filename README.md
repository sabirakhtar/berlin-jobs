# Berlin + Remote Germany data job tracker

A daily snapshot of AI and data job postings that are listed in **Berlin** or
that mention **remote** work elsewhere in Germany.

Based on [chrisinho8/dach-data-job-market](https://github.com/chrisinho8/dach-data-job-market)
(MIT). The Databricks pipeline is replaced by plain Python on GitHub Actions.

## How it works

`src/pipeline.py` searches the Adzuna API for 11 job titles, twice: once around
Berlin and once nationwide for remote keywords. It classifies the titles, drops
duplicates and out-of-scope roles, extracts skills and writes `docs/data/*.json`.
`.github/workflows/daily.yml` runs it every morning and deploys `docs/` to
GitHub Pages.

## Set up

1. Get a free `app_id` and `app_key` at <https://developer.adzuna.com>.
2. In the repository settings, add the Actions secrets `ADZUNA_APP_ID` and
   `ADZUNA_APP_KEY`.
3. Under Settings > Pages, set the source to **GitHub Actions**.
4. Run the **daily update** workflow once from the Actions tab.

## Run locally (PowerShell)

```powershell
pip install -r requirements.txt
```

```powershell
$env:ADZUNA_APP_ID="..."; $env:ADZUNA_APP_KEY="..."; python src/pipeline.py
```

```powershell
python -m http.server 8000 -d docs
```

## Limitations

- An advert listed city by city is counted once, under Berlin if one of the
  copies is there, otherwise under the first city seen.
- **Remote is inferred.** Adzuna has no remote flag. `remote` means the title or
  the preview says so; `remote?` means Adzuna matched it somewhere in the full
  ad, which can include hybrid jobs.
- Descriptions are cut to about 500 characters, so skill counts are mention
  rates.
- A posting was live at the last run; it may have been filled since.
- Check the call count a run prints against your Adzuna plan's daily, weekly and
  monthly limits.

## Licence

MIT, see `LICENSE`. The job data belongs to Adzuna and its source boards.
