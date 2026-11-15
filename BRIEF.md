# Data Quality Monitoring Platform (project brief)

**General idea:** A dashboard that checks recurring datasets for missing values, duplicate records, schema changes, stale data, and unusual shifts in distributions. Target small analytics teams that do not need an enterprise observability suite.

**First release:** Support CSV/Parquet uploads and one PostgreSQL connector, let users define checks, schedule runs, and send email alerts with historical trends. Use read-only access and avoid modifying source data.

**Preferred tech stack:** Python with FastAPI, Polars and DuckDB for analysis, PostgreSQL for configuration and check history, Next.js for the dashboard, and a background job queue. Package the checker as a CLI so it can also run in customer-controlled environments.

**Master's-level depth:** Statistical drift detection, adaptive baselines, false-positive reduction, and query-cost management. Test against seeded anomalies and report detection quality, not just attractive charts.

**Release and revenue:** Charge **$39/team/month** for a small number of datasets and scheduled runs. **5–25 paying teams → $195–$975 MRR.** A bring-your-own-runner option can keep infrastructure costs and data exposure lower.

**Main business risk:** Teams may not trust an unknown service with production data. Start with low-sensitivity datasets and make it clear exactly what data leaves the customer's environment.
