# What you can say

Say what you want in your own words. There is nothing to learn, but these words do something special.

| You say | What happens |
|---|---|
| "still same" | Claude reproduces the problem before it changes anything more |
| "use helpers" | agents share the work, side by side. Without it Claude builds most things itself; in our test that was faster and cheaper |
| "check everything end to end", "find what is missing" | an audit: findings by weight, each with its place in the code |
| a large feature, "write the spec first" | agents write the plan, and others who know nothing test it until they find nothing serious. 20 minutes or more, then it is built |
| "is this app safe?", "scan it for security holes" | a scan beside your work. One line says how long it takes and how much of your week it uses |
| `/invoke-review`, `/invoke-debug`, `/invoke-design`, anywhere in a message | exactly this kind of work, by the agent for it |
| "draw this on my whiteboard", "look at the board" | Claude draws on the Excalidraw board of this computer, `http://127.0.0.1:3939`, or reads what you drew there |
| "remember: ..." | later sessions in this project know it |
| "stop caveman" | normal sentences |
| "repair the Claude setup" | this setup itself. The first lines of a new session say when that is needed |

## Models and thinking

Every agent gets its model by itself. On the Ultra plan that is Sonnet for most work, Opus for design, plans, hard bugs and everything risky, and all
of them think at `xhigh`.

| You say | What happens |
|---|---|
| "use opus" | the agents of this task run on it |
| "fable for the plan, opus for the rest" | each part of this task gets its model |
| "opus only", "sonnet only" | all agents of this session, until you change it |
| "use opus for this project" | all agents in this project, in later sessions too |
| "max effort" | Claude and all its agents, for this session |
| "back to normal" | ends all of these |

The status line shows what holds: `agents: opus only, max effort`. The model you talk to is `/model`. [All sentences](MODEL-ROUTING.md)

## Live servers, live data and `main`

Claude commits, pushes and changes something live only on your word. Your word holds until it is done; after that, the next piece of work needs a new one.

| You say | What it opens |
|---|---|
| "commit and push", "push to main" | the commit, the push |
| "deploy it", "restart the api on the server" | the deploy, with stop and start of that app and its settings |
| "run the backfill", "fix it in the live db" | rows in a live database |
| "delete the old container", "drop that table" | the deletion. Only typed words do that, never a click |
| "don't deploy yet" | no deploy and no push to `main`, and nobody asks |

Forgot to say it? While you are there you get one question with what would change and where, and your click counts like your word. When you are away,
Claude finishes everything else and asks once, in its last line. Your "yes" to that is usually enough, hours later too.
[All rules](../hooks/README.md#what-opens-a-gate)

Too much on the screen: `/ui quiet`. Too loud: `/sound off`.
