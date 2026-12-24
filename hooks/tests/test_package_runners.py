"""A tool behind a package runner is the tool itself: `pnpm dlx vercel --prod` is a deploy like `vercel --prod`, and `npx "prisma@^5"` is prisma. What `npx -c '…'` and `bash -c '…'`
run is judged as well: `test_quoted_lines.py`. Nothing here is run."""
import json

import pytest

from test_database_tools import NEWEST, production  # puts the hooks folder on the path
import dispatch
from lib.package_runners import readings

PRODUCTION = next(one for one in json.loads(dispatch.CONFIG.read_text(encoding="utf-8"))["chains"]["pre-tool-use"] if one["id"] == "production-gate")


def kind(command, cwd="/nowhere"):
    """What the production gate finds in the command, or in one of the further readings that the dispatcher gives it."""
    views = dispatch._views(PRODUCTION, {"tool_input": {"command": command}})
    return next(filter(None, (production.shell_finding(view["tool_input"]["command"], {}, cwd, "as_written" in view)[0] for view in views)), "")


WAYS = ["npm exec ", "npm exec --yes -- ", "npm x -w web -- ", "npm --prefix web exec ", "pnpm ", "pnpm exec ", "pnpm dlx ", "pnpm --filter web exec ", "pnpm -C web ", "yarn ", "yarn dlx ", "yarn workspace web ", "bunx ", "bunx --bun ",
        "bun x ", "npx -y ", "npx -p typescript "]
HOSTS = {"vercel --prod": "release", "vercel": "release", "vercel rm shop --yes": "delete", "wrangler deploy": "release", "wrangler secret put KEY": "change", "netlify-cli deploy --prod": "release", "firebase-tools deploy": "release",
         "eas-cli submit": "release", "@railway/cli up": "release", "aws-cdk deploy": "release", "cdk destroy": "delete", "supabase functions deploy": "release", "heroku pg:reset": "delete", "serverless deploy": "release",
         "sst deploy --stage production": "release", "@aws-amplify/cli publish": "release", "convex deploy": "release", "@shopify/cli theme push": "release"}


@pytest.mark.parametrize("way", WAYS)
def test_a_deploy_is_seen_whatever_starts_the_tool(way):
    for tool, wanted in HOSTS.items():
        package, _, rest = tool.partition(" ")
        for version in ("", "@4", NEWEST):
            command = f"{way}{package}{version} {rest}".strip()
            assert kind(command) == wanted, command
            assert kind(f"cd web && {command} 2>&1 | tail -5") == wanted, command


@pytest.mark.parametrize("command", [
    "npm exec vercel -- --prod", "npx --package=netlify-cli -- netlify deploy --prod", "npx --package netlify-cli netlify deploy --prod", "CI=1 pnpm dlx vercel --prod", "mercy-run pnpm dlx vercel --prod", "pnpm vercel --token x --prod",
    # in quotes, with and without a version
    f"npx 'vercel{NEWEST}' --prod", "npx \"netlify-cli@^17\" deploy --prod", "pnpm dlx '@railway/cli@>=4 <5' up", "npx -y \"wrangler\" deploy", "cd web && npx 'vercel@33' --prod && echo 'done'"])
def test_every_spelling_of_it(command):
    assert kind(command) == "release"


@pytest.mark.parametrize("command", [
    # the package is handled, not started
    "pnpm add vercel --prod", "npm install -g vercel", "yarn add -D firebase-tools", "bun add convex", "pnpm remove netlify-cli", "npm view vercel version", "pnpm why wrangler", "npm ls supabase", "npx create-app vercel",
    "npm run build", "npm test -- vercel", "pnpm build vercel",
    # `run` starts a script of package.json, whatever its name is
    "npm run vercel", "npm run vercel -- --prod", "pnpm run vercel", "yarn run vercel", "npm run cdk deploy", "npm run render -- out.mp4",
    # work on this machine and what only reads
    "pnpm vercel build", "pnpm vercel dev", "pnpm vercel env ls", "pnpm wrangler dev", "pnpm wrangler types", "yarn firebase emulators:start", "pnpm supabase start", "pnpm cdk synth", "pnpm cdk diff", "pnpm serverless offline", "pnpm sst dev",
    "pnpm shopify theme dev", "pnpm convex dev", "yarn heroku logs --tail", "npx 'vercel@33' build", "pnpm supabase db push --local", "pnpm supabase migration up --local", "pnpm wrangler kv key delete x --local",
    "pnpm railway up --help", "pnpm vercel rm --help", "pnpm dlx vercel --prod -h", "yarn wrangler deploy --version 2>&1",
    # a try, a preview, and a deploy that names dev
    "pnpm wrangler deploy --dry-run", "yarn netlify deploy", "pnpm dlx vercel deploy --target=preview", "pnpm wrangler versions upload", "yarn firebase hosting:channel:deploy pr-12", "pnpm firebase deploy --project shop-dev",
    "npm run build && pnpm wrangler deploy --env staging", "pnpm sst deploy --stage dev", "pnpm eas update --branch dev", "npx 'firebase-tools@13' deploy --project shop-dev",
    # only a text
    "grep -rn \"pnpm dlx vercel --prod\" docs", "echo 'pnpm vercel --prod' >> notes.md"])
def test_what_passes_goes_on_passing(command):
    assert kind(command) == ""


def test_a_script_of_package_json_is_read_for_what_it_runs(tmp_path):
    (tmp_path / "package.json").write_text(json.dumps({"scripts": {"vercel": "vercel --prod", "firebase": "firebase emulators:start"}}), encoding="utf-8")
    assert kind("npm run vercel", str(tmp_path)) == "release" and kind("npm run firebase", str(tmp_path)) == ""


@pytest.mark.parametrize("command", [
    "pnpm wrangler deploy --env production", "pnpm vercel rm shop --target preview", "yarn heroku pg:reset -a shop-dev", "pnpm sst deploy --stage dev --stage production", "pnpm sst dev --stage production", "yarn netlify deploy -p",
    "pnpm wrangler deploy --env dev && pnpm wrangler deploy", "pnpm wrangler deploy --dry-run=false", "pnpm wrangler deploy --dry-run false", "pnpm supabase db push", "pnpm supabase db push --local false", "pnpm vercel --local-config x.json --prod",
    "pnpm vercel --prod --message --help-us",
    # what had a question without a runner or behind npx keeps it
    "npx serverless offline", "netlify deploy", "npx vercel deploy --target=preview", "sst deploy --stage dev", "supabase db push --local", "railway up --help"])
def test_a_harmless_word_opens_nothing_else(command):
    assert kind(command)


def test_a_line_without_a_runner_is_read_once():
    for text in ("git commit -m \"me@x\"", "ssh \"root@web1\" 'ls'", "npx tool -c 'x'", "npm config set email \"me@x.example\"", "grep -c 'x' a", json.dumps({"a": "npm"}), "npm run 'build it'", "ls", "npx vitest run"):
        assert readings(text, "npx|sh") == [text]
