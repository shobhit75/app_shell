# AgentSphere Preview auth secret (Terraform)

This stack manages exactly one Vercel setting:

- Project: `agentsphere` (`prj_lJptCWRWBqcfgzU5JCMblJDfXQB1`)
- Team: `shobhits-projects-bf15bb1b`
- Key: `APP_AUTH_SECRET`
- Target: Preview only
- Git branch: `work/agentsphere-production-readiness`

It does not create or manage a Vercel project, touch `APP_DATABASE_URL`, change deployment protection, or configure Production.

## Security model

Terraform generates a 64-character random secret using the HashiCorp Random provider. The Vercel resource uses the provider's write-only `value_wo` argument. The existing Vercel variable is imported with the provider's `write-only:` import ID so the old value is never read into Terraform state.

**The local Terraform state still contains the generated secret** because the Random provider must retain it to keep future applies stable and to provide the same value to the local smoke test. The state is stored at `../../.secrets/agentsphere-preview.tfstate`, and the repository ignores `.secrets/`. Treat the state as a credential: keep it on a disk protected by OS account permissions and full-disk encryption; never commit, upload, or paste it. Do not create plan files and do not run `terraform state pull` into a shared location.

A sensitive Terraform output is used to place the same value directly into the local PowerShell process environment. It is not written to an additional local secret file.

## Prerequisites

- Terraform 1.11 or later.
- A Vercel API token with access to this team/project. The Terraform provider does not reuse the Vercel CLI's saved `vercel login` session; provide the token as `VERCEL_API_TOKEN` in the current PowerShell session.
- The repository checkout on the branch that contains this Terraform configuration.

Create a Vercel token in your Vercel account settings. Do not put it in a Terraform variable, `.tfvars`, command-line argument, Git file, or chat.

From the repository root in PowerShell, set the token without echoing it:

```powershell
$secureToken = Read-Host "Vercel API token" -AsSecureString
$tokenPointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($secureToken)
try {
    $env:VERCEL_API_TOKEN = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($tokenPointer)
}
finally {
    [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($tokenPointer)
    $secureToken.Dispose()
}
```

## Initialize, import, review, and apply

Create the ignored state directory and initialize:

```powershell
New-Item -ItemType Directory -Force .secrets | Out-Null
terraform -chdir=infra/vercel-preview init
```

The existing Preview variable was found with this Vercel environment-variable ID: `jIoLEdBe2StrBeRP`. Import it using the write-only import form:

```powershell
terraform -chdir=infra/vercel-preview import vercel_project_environment_variable.app_auth_secret "write-only:team_hNCX9fyS83OZfMylj5fIEntN/prj_lJptCWRWBqcfgzU5JCMblJDfXQB1/jIoLEdBe2StrBeRP"
```

Review the plan before applying:

```powershell
terraform -chdir=infra/vercel-preview plan
```

Expected plan scope: create one `random_password` in local state and update the imported `APP_AUTH_SECRET` value in place. It must remain `target = ["preview"]` and `git_branch = "work/agentsphere-production-readiness"`. Stop if the plan proposes Production changes, changes to other environment variables, project replacement, or deletion.

Only after checking that exact scope, apply:

```powershell
terraform -chdir=infra/vercel-preview apply
```

After a successful apply, remove the API token from the PowerShell session:

```powershell
Remove-Item Env:VERCEL_API_TOKEN -ErrorAction SilentlyContinue
```

## Run the authenticated Preview smoke test

The existing Preview deployment must be redeployed after changing an environment variable; environment-variable updates do not retroactively alter an already-built deployment. Redeploy the latest Preview for the target branch from Vercel, and use that newly created deployment URL below.

From the repository root, capture the sensitive Terraform output directly into the process environment (the assignment does not print the value):

```powershell
$env:APP_AUTH_SECRET = terraform -chdir=infra/vercel-preview output -raw app_auth_secret
$env:PREVIEW_BASE_URL = "https://YOUR-NEW-PREVIEW-URL.vercel.app"
$env:PREVIEW_MINT_LOCAL_TOKEN = "1"

try {
    python .\scripts\preview_api_smoke.py
}
finally {
    Remove-Item Env:APP_AUTH_SECRET -ErrorAction SilentlyContinue
    Remove-Item Env:PREVIEW_BASE_URL -ErrorAction SilentlyContinue
    Remove-Item Env:PREVIEW_MINT_LOCAL_TOKEN -ErrorAction SilentlyContinue
}
```

The script mints a 15-minute least-privilege `ai_builder` token locally and runs its disposable document lifecycle checks. It never prints the secret, token, or Authorization header.

## Future secret rotation

Do not delete the Terraform state. To intentionally rotate the secret later, increment `value_wo_version` in `main.tf` (for example, from `1` to `2`), then run `terraform apply`. The Random provider will retain the current generated password unless its resource is explicitly replaced. For a new generated value, review the replacement plan for `random_password.app_auth_secret` and the in-place Preview variable update before applying.

## State and recovery

The local backend is deliberately used for this single-developer Preview setup. It is not a team-shared state service. Back up the state only to an encrypted private location. If the state is lost, do not blindly re-import and apply: generate a new secret deliberately, re-import the Vercel variable using the write-only import ID, and rotate it with a reviewed plan.
