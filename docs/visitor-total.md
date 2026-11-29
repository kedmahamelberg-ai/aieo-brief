# Brief visitor count

The footer uses cumulative GA4 Total users for property 549530905, filtered to the exact hostname brief.hamelberg-ai.com, from 1 September 2026. It displays the report end date above the existing 1,000-user publication threshold. The initial saved report counted 287 users through 28 October 2026.

The repository workflow “Refresh Brief GA4 visitor total” requests one cumulative number daily at 05:39 UTC. The end date is two calendar days before the run in Europe/Amsterdam, allowing time for GA4 processing. A successful refresh updates the saved report and triggers the ordinary no-cost publication. An unavailable or incomplete report fails the workflow and preserves the last verified value.

## Read reports with billing disabled

Use a Google Cloud project with billing disabled. Enable the Google Analytics Data API, create a dedicated service account with no Google Cloud project roles, and grant its email **Viewer** on Analytics property 549530905. In GitHub repository Settings → Secrets and variables → Actions, store the Google-issued service account JSON in the secret `GA4_READER_CREDENTIALS_JSON`. Keep the key private and revoke it in Google Cloud when replacing it. The scheduled job uses it to request the Analytics read-only scope. If billing or a trial is offered, leave it disabled. The report only reads existing traffic and retains the dated last verified number on failure.

## Use an existing federated reader

1. Enable the Google Analytics Data API in the Google Cloud project. Give the reporting service account the Viewer role on GA4 property 549530905.
2. Configure Google Cloud Workload Identity Federation for GitHub Actions. Restrict the trust to this repository and its main branch. Grant that workload permission to impersonate the reporting service account.
3. In the Brief repository's Actions variables, set GA4_WORKLOAD_IDENTITY_PROVIDER to the full provider resource name and GA4_READER_SERVICE_ACCOUNT to the reporting service account email. The workflow requests the analytics.readonly scope.
4. Run the workflow once. Inspect its result and the dated snapshot in config/site.json.

[Google Analytics Data API setup](https://developers.google.com/analytics/devguides/reporting/data/v1/quickstart-client-libraries) · [Google’s GitHub Actions authentication guide](https://github.com/google-github-actions/auth#workload-identity-federation-through-a-service-account)
