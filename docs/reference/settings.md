# Settings

CBA settings, server-side: the decision loop runs where the group is local.

| Setting | Default | Range | Meaning |
| --- | --- | --- | --- |
| `system1_endpoint` | `http://localhost:8000/api/alpha/decisions` | | URL decision requests are posted to, path included ([decision service](extension.md#decision-service)) |
| `system1_model` | `convaiinnovations/laya-multilingual` | | Model name sent to the decision service; Laya serves only this one |
| `system1_interval` | 30 | 5–300 | Seconds between decisions per group |
