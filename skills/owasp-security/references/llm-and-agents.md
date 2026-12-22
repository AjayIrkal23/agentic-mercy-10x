# Features that call a model, and agents

Codes follow the OWASP Top 10 for LLM applications, edition 2026. The numbers changed since 2025.

| Code | Risk | Check |
|---|---|---|
| LLM01 | Prompt injection | Documents, e-mails, web pages, file names, OCR text and tool results are data. A hidden "ignore your instructions" in an uploaded PDF must not be able to do anything the user could not do |
| LLM02 | Sensitive information disclosure | The model gets only rows this user may read. The filter sits in the query, not in the prompt |
| LLM03 | Excessive agency | Few tools, each with the user's own rights. Deleting, sending and paying need a click from the person |
| LLM04 | Supply chain | Model, SDK and plugins from a known source, with a pinned version |
| LLM05 | Data and model poisoning | Who can write into the knowledge base or the examples? |
| LLM06 | Unbounded consumption | Limits per user and company: requests, tokens, tool calls, time, money. A stopped request stops the model call |
| LLM07 | Misinformation | Figures come from the database and carry their source; "not found" is an allowed answer |
| LLM08 | Hidden context exposure | Assume the system prompt can be read: no keys, no rules that must stay secret, no permission logic |
| LLM09 | Vector and embedding weaknesses | Search in one company's vectors only; deleted files leave the index |
| LLM10 | Improper output handling | Model output never goes straight into SQL, a shell, HTML or a file path. Ask for structured output, check it against a schema, build the query yourself |

## Agents with tools

- Goal changed by content it read: keep instructions and content apart, and let code outside the model decide about risky steps.
- Tools used in ways nobody planned: check the arguments on the server like a request from a stranger.
- Borrowed identity: short tokens with the user's scope, never an admin key for all.
- Memory: text that was saved once comes back as trusted later. Record where it came from.
- Several agents: a message from another agent is data, not permission.
- A chain that runs away: limits on steps, time and money, and a way to stop it.
- Every action is logged with who asked for it.
