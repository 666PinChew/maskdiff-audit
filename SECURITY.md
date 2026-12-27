# Privacy and security

MaskDiff processes annotations locally. The web form sends selected data to a Python process on the same computer. It binds to loopback and handles one comparison at a time. Use it on a trusted machine. Keep the port private and stop the process with Ctrl+C when finished.

## Before sharing

- Private HTML embeds its JSON and CSV. Treat the entire file as sensitive. Paths, categories, IDs, coordinates and mask geometry can identify a dataset.
- Generate a separate copy with `--share --no-shapes` or select **Replace names and remove source records** and set previews to zero in the web form. Inspect the resulting files. Counts, dimensions and patterns can still identify a project.
- Use synthetic fixtures in issues. Avoid attaching real reports, mappings, terminal screenshots or original datasets. Keep generated output outside your repository. Git ignore patterns alone cannot protect renamed files.
- Reports contain JavaScript. Open only trusted files. Process large or unfamiliar datasets in a resource-limited environment. The app's input limits cannot guarantee a memory ceiling.

## Report a vulnerability

Use **Security → Report a vulnerability** in the GitHub repository if available. Otherwise contact a maintainer privately or request a private reporting channel in a public issue without disclosing the details. Include the version, platform, impact and a minimal synthetic reproduction in the private report.
