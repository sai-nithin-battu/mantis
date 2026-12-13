# Terraform

This directory describes the restricted Mantis V2 public demo. `enable_resources` defaults to false, so a plan creates nothing until that variable is set.

The live demo keeps resource group `rg-mantis-v2` in UK South and runs the Container Apps environment in Germany West Central. The public hostname is `mantis-v2.nicesea-55858031.germanywestcentral.azurecontainerapps.io`. The deployed image is pinned by digest. Registry, storage, Key Vault, PostgreSQL, the worker, and monitoring stay off unless their own flags are set.

The previous file described unapplied AWS resources for S3 and ECS. That sketch is no longer the active configuration. It remains in git history. It was never applied.

State files can store resource identifiers and the sensitive PostgreSQL password variable. Do not commit `terraform.tfstate`. This directory does not configure a remote backend. Local state stays on the operator's disk.

Secret values are inputs. They are not hardcoded and they are not outputs. The budget notification address is an input. Do not commit it.

Do not apply this configuration unless the change is approved. Do not enable paid extras. This deployment is a restricted public demo, not an enterprise production service.
