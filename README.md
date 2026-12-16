# Berlin + Remote Germany finance job tracker

A daily snapshot of FP&A and controlling job postings listed in **Berlin** or
that mention **remote** work elsewhere in Germany.

Based on [chrisinho8/dach-data-job-market](https://github.com/chrisinho8/dach-data-job-market)
(MIT). The Databricks pipeline is replaced by plain Python on GitHub Actions.

## How it works

`src/sources.py` reads two sources that need no account or key:

- **Bundesagentur fuer Arbeit Jobsuche**, through the
  [unofficial API](https://github.com/bundesAPI/jobsuche-api): every match in
  Berlin, and nationwide adverts that allow home office.
- **[Arbeitnow](https://www.arbeitnow.com)** job board API, as a supplement.

`src/pipeline.py` classifies the titles, merges duplicates, keeps Berlin and
remote postings and writes `docs/data/*.json`. Descriptions are analysed for
skills and German level, and not stored. `.github/workflows/daily.yml` runs this every morning and
deploys `docs/` to a Cloudflare Worker.

## Privacy

Never commit a CV, profile export, name, email address or secret to this repository.

The site is protected by Cloudflare Access, configured in the Cloudflare
dashboard (Workers & Pages > berlin-data-jobs > Access, **All traffic**, one
allowed email). The workflow needs the secrets `CLOUDFLARE_API_TOKEN` and
`CLOUDFLARE_ACCOUNT_ID`, and skips the deploy without them.

## Run it

Run the **daily update** workflow from the Actions tab. Locally (PowerShell):

```powershell
pip install -r requirements.txt
```

```powershell
python src/pipeline.py
```

```powershell
python -m http.server 8000 -d docs
```

## Limitations

- **Remote is inferred.** `remote` means the title, a 100% home-office share or
  Arbeitnow's flag says so; `remote?` means home office is allowed and the text
  mentions remote, which can include hybrid jobs.
- An advert listed city by city is counted once, under Berlin if one of the
  copies is there.
- The Bundesagentur API is unofficial, has no published terms for this use and
  can change or block without notice.
- A posting was live at the last run; it may have been filled since.

## Licence

MIT, see `LICENSE`. The job data belongs to the Bundesagentur fuer Arbeit, Arbeitnow and the employers.
