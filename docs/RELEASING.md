# Releasing a version

Every installed machine looks once a day for a new tag `vX.Y.Z` and takes it only when it is signed with a key that its present version
knows. So the key is what keeps strangers from running code on all these machines.

## Once: the keys

1. Make a key with a passphrase, and a second one that stays offline (a USB stick), for the day the first is lost:
   `ssh-keygen -t ed25519 -f ~/.ssh/agentic-mercy-release` and `ssh-keygen -t ed25519 -f <stick>/agentic-mercy-release-2`
2. Write both public keys into `installer/allowed_signers`, one line each: `* namespaces="git" ssh-ed25519 AAAA...`
3. `git config user.signingkey ~/.ssh/agentic-mercy-release`

A machine accepts only keys its installed version has. To change a key, first release a version that holds the new one, signed with the old.
Until the file exists, no machine looks for updates and the doctor says so.

## Each time

1. Raise `version` in `installer/manifest.json` and add the section at the top of `docs/CHANGELOG.md`.
2. Raise programs when it is time: `python3 scripts/bump_tools.py` lists what is newer, at least seven days old.
3. After the push to `main`: `gh workflow run ci.yml --ref main` also runs the real installs on all systems.
4. `python3 scripts/release.py` says what is missing. `--tag` signs, `git push origin vX.Y.Z` publishes.

Machines on `auto` install it a day later, the others are told about it. A bad release is not repaired by moving its tag: publish the next
version. A machine on which a release breaks a check goes back by itself and does not try that release again.

CI cannot show a person's own Mac or a Windows account with Defender. Try both once before a release that changes the installer.
