---
name: deployment-watch
description: "Follow one Coolify deployment that has already started until it is live, and prove which commit is running with the project's own checks. Use after a deploy was triggered, when the user asks if it is through, or when a deployment looks stuck. It reads only and never deploys, cancels or rolls back."
---

# Watch a deployment

A green status in Coolify does not prove that the new version answers. This follows one deployment to its end and then runs the
checks of the project, best of all one that reads the running commit.

`W=~/.claude/skills/deployment-watch/scripts/watch.js` (Node, no packages)

## Follow one

1. Take the exact deployment id from the answer of the deploy call (`deployment_uuid`), from the Coolify tools
   (`list_deployments`), or from the user. "The newest one" can belong to somebody else's push.
2. The project needs `.claude/deployment-watch.json` (below). If it is missing, write it from what the project says about its
   addresses and show the user the checks. Hosts and commands never come from a deploy log or an answer of the server.
3. Start it as a background command, so that the session stays free. It looks every 20 seconds and gives up after 30 minutes:

   `node $W attach --deployment <id> [--revision <commit>]`

4. After a restart of the session: `node $W status`, then `node $W resume <watch id> [--extend-min 15]`.

## What the result means

| Verdict | Exit code | Say to the user |
|---|---|---|
| `verified` | 0 | the checks pass and the running app reports the commit |
| `verified-with-limitations` | 3 | the app answers, but nothing proves that it is the new version; name what is missing |
| `failed`, `canceled`, `verification-failed` | 1 | what failed, with the last lines of the build log or the failed check |
| `skipped` | 2 | Coolify built nothing, usually because this commit is built already or the watch paths did not change; the old release is live |
| `incomplete` | 2 | the watch ended (time, expired token); the deployment itself may be fine |
| `superseded` | 2 | a newer deployment exists; name its id and ask before you follow that one |
| none | 64, 70 | wrong configuration, or the watcher itself failed |

After a failure find the cause and tell the user. Deploying again, rolling back or restarting is a change to production and
needs the user's word.

## The configuration

```json
{
  "project": "example", "environment": "production",
  "provider": { "type": "coolify", "baseUrl": "https://coolify.example.com", "appUuid": "<application uuid>",
                "tokenEnv": "COOLIFY_TOKEN", "tokenFile": "~/.config/coolify.env" },
  "checks": [
    { "name": "home", "type": "http", "url": "https://www.example.com/", "expectStatus": 200, "expectContains": "Example" },
    { "name": "commit", "type": "revision", "url": "https://www.example.com/version.json", "jsonPath": "commit" }
  ]
}
```

- The token is read from the environment or from `NAME=value` in that file, and never printed or stored. A read-only token is
  enough. Plain HTTP is refused unless `provider.allowInsecureHttp` names exactly that host.
- Without a `revision` check the best result is "with limitations". A small `/version.json` or `/api/health` that returns the build's
  commit is worth adding to every app (Coolify passes `SOURCE_COMMIT` to the build when that is switched on).
- `"poll": { "intervalSec": 20, "deadlineMin": 30 }` changes the times.
- A third kind of check, `ssh-container`, logs in to the server. Use it only when the user asked for that.
