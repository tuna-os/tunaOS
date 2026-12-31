# Draft MR: window: Add a user page that creates the account at install time

Submit `patches/0012-*.patch` to https://gitlab.gnome.org/Teams/STF/setup.
Do NOT post from an agent account; a human submits this file's content.
Replace the placeholder author (`contrib@tunaos.invalid`) with your
own identity first (`git commit --amend --author` after `git am`).

## Title

window: Add a user page that creates the account at install time

## Description

`data/pages.conf` names a `user` page in the `initial-setup` mode, but
`build_page_for_name` does not have it, so setup logs a warning and skips it.
An image with no first-boot setup of its own then has no account.

This adds the page: full name, username, and a password entered twice. Next is
off until the username and the password are set and the passwords match. On
Next, setup gives the account to the installer service, and it goes on only
after the service took it. A refused value, a missing service or a failed call
shows an error on the page. Demo mode makes no call.

The backend is `ConfigureTarget` of `io.tunaos.Fisherman`, the tunaOS installer
service. `io.systemd.SysInstall` has no call that takes an account. Expect
review on this point: upstream may want a different backend for the same page.

## Checklist

- Patch applies on the pinned commit in `PIN` after 0001-0011.
- No translated string in a blueprint closure, so the page loads before GTK 4.20.
- The debug output of the call does not have the password.
