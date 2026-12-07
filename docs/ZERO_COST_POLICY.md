# Zero-cost policy

Mantis v2.0 must not add expenditure. The ceiling is **£0**.

## Allowed

- Open-source libraries already used by the project, installed locally.
- Local CPU inference and local embeddings (FastEmbed is already in the tree).
- The existing free tiers of Groq and Pinecone, only while quota remains.
- GitHub for the existing public repository, including GitHub Actions on the free tier.
- Synthetic PDFs generated in this repository.
- Deployment files for Azure that are not applied.

## Not allowed

- A new paid API, a paid model, or a paid vector database.
- Creating, starting, or resizing a cloud resource, including Azure, AWS, and Render.
- A credit-card trial, even when the first period is advertised as free.
- An automatic fallback from an exhausted free tier onto a paid tier.
- Buying a domain, a certificate, or a hosted database.

## When a free tier runs out

Stop the request. Record the provider, the limit that was hit, and the time. Leave the feature **Blocked** in `docs/UPGRADE_TRACKER.md`. Do not switch the call to a paid endpoint, a different paid model, or a newly created cloud service.

Local behaviour that already works without that provider must keep working. The audit graph already has an offline reviewer and an in-memory policy index for that reason.

## Cloud files versus cloud resources

Terraform and future Azure configuration files are text in the repository. Writing them does not spend money. `terraform apply`, an Azure deployment, an AWS apply, or a change to a live site does spend money or changes production, and both require an explicit approval that this policy still does not grant.

The AWS files under `infra/terraform/` are not applied.
