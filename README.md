# AGR-03 NPK Synergy Ratios Dashboard

A Flask-based research prototype for examining nitrogen (N), phosphorus (P), and potassium (K) patterns across documented crop classes.

## Required pages and features

- **Home:** project title, assigned Topic ID (AGR-03), engineering problem, and application purpose.
- **Sign Up:** animated registration page, email validation, password policy, confirmation matching, duplicate-account prevention, readable feedback, and securely hashed passwords.
- **Sign In:** animated login page, hashed-password authentication, invalid-credential feedback, and redirect to the protected dashboard.
- **Research Dashboard:** authentication required; dataset summary, numerical results, engineering interpretation, NPK distributions, Pearson correlation heatmap, animated crop-group comparison, and ratio summaries.
- **Dataset / Analysis View:** authentication required; cleaned-data preview, unique crop-group filter, cleaning summary, numerical results, zero-denominator review, and comparison groups.
- **About / Methodology:** dataset source description, data-processing steps, application features, limitations, and relationship to the research topic.
- **Sign Out:** POST logout clears the authenticated session before showing an animated sign-out confirmation page. Protected pages require sign-in again.

## Project structure

```text
AGR03_NPK_Synergy/
├── app.py
├── analysis.py
├── requirements.txt
├── README.md
├── templates/
│   ├── base.html
│   ├── home.html
│   ├── signup.html
│   ├── login.html
│   ├── dashboard.html
│   ├── analysis_view.html
│   ├── about.html
│   └── signed_out.html
├── static/
│   └── style.css
├── data/
│   ├── demo_npk_data.csv
│   └── csv_upload_template.csv
└── instance/
    └── users.db  (created automatically)
```

## Run in Windows / VS Code

1. Extract the ZIP and open the `AGR03_NPK_Synergy` folder in VS Code.
2. Open **Terminal → New Terminal**.
3. Create a virtual environment:
   `py -m venv venv`
4. Activate it in PowerShell:
   `.\venv\Scripts\Activate.ps1`
5. Install packages:
   `python -m pip install -r requirements.txt`
6. Start the app:
   `python app.py`
7. Open `http://127.0.0.1:5000`.
8. Create an account using **Sign Up**, then sign in.
9. Open **Research Dashboard** and upload the documented CSV dataset.

If PowerShell blocks activation, run:
`Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass`
then activate again.

## Registration password requirements

- At least 8 characters.
- At least one uppercase letter.
- At least one lowercase letter.
- At least one number.
- Confirmation must match.
- Email addresses are unique (case-insensitive).
- Passwords are stored as Werkzeug password hashes, not plain text.

## Dataset columns

Required: `N`, `P`, `K`, and one crop/group field. Accepted crop/group names include `label`, `crop`, `crop_class`, `crop_group`, and `sample_group`.

Optional unit field: `unit`, `units`, or `reported_unit`.

The commonly used Crop Recommendation CSV has columns `N,P,K,temperature,humidity,ph,rainfall,label`. Its header does not itself state the measurement unit. Confirm the unit in the exact version's source documentation before entering a unit override.

## Ratio definitions and cleaning rules

- N:P = N / P
- N:K = N / K
- P:K = P / K
- A zero denominator produces an undefined (`NaN`) ratio, not zero or infinity.
- Rows with missing/non-numeric NPK values, missing crop labels, or negative NPK values are removed.
- Zero nutrient values are retained.
- NPK percentage shares are undefined when N + P + K equals zero.

## Demo data

`data/demo_npk_data.csv` is synthetic data intended only to check that the application runs. It is labelled as demo data in the dashboard. It is not empirical research data and must not be reported as research findings.

## Security notes

This is a classroom prototype. It uses password hashing, parameterized SQLite queries, session cookies marked HttpOnly and SameSite=Lax, and CSRF tokens for POST forms. Before deployment, set a strong random `SECRET_KEY` environment variable, enable HTTPS and `COOKIE_SECURE=1`, disable Flask debug mode, add rate limiting and account recovery controls, and use an appropriately secured database and hosting environment.

## Research limitations

Ratios, group means, and Pearson correlations describe patterns in the available records. They do not establish biological synergy, causation, or optimal fertilizer application rates. Field-specific fertilizer recommendations require documented experimental evidence, local soil testing, and qualified agronomic interpretation.

## Suggested dataset source

- Kaggle: https://www.kaggle.com/datasets/atharvaingle/crop-recommendation-dataset
