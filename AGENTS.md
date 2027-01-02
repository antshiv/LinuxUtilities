## Production CKE deployments

Keep discovery and refresh read-only. Prefer verified native releases for end users. Never install PyTorch, reference models, oracle fixtures or compiler toolchains during routine installation, startup, inference or recovery. If a model requires conversion, disclose the extra dependencies and require an explicit local build action. Keep conversion tools isolated from runtime packages. Do not turn a failed deployment into a framework download.

Test the clean-profile and existing-install paths. Verify native workers with their trusted inventory digest and an empty executable search path. Keep private weights, recordings, credentials and raw lab reports out of commits.
