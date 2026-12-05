# Settings

CBA settings, server-side: the decision loop runs where the group is local.

| Setting | Default | Range | Meaning |
| --- | --- | --- | --- |
| `system1_endpoint` | `http://localhost:8000` | | Base URL of the decision service |
| `system1_model` | `convaiinnovations/laya-multilingual` | | Model name sent to the decision service; Laya serves only this one |
| `system1_interval` | 30 | 5–300 | Seconds between decisions per group |
| `system1_maxContacts` | 8 | 1–50 | Contacts listed in the context; the model rejects contexts over 4096 tokens |
