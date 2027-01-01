---
symptom: "the live session is still on the disk: /etc/cups/subscriptions.conf"
area: "installer"
---

# The cups subscriptions of the live user stay on the disk (#6496)

## Symptom

`bonito:kde` `btrfs_migrate` run 53031087783 failed:

```
the live session is still on the disk: /etc/cups/subscriptions.conf.O, /etc/cups/subscriptions.conf
```

## Cause

Read from the code, not measured. `medium-live-undo record` compares `/etc`
right after the live setup. cupsd writes the two files later, during the live
session, with a subscription that `liveuser` owns. So `changed.json` does not
list them, and the first start from the disk left them.

## Fix

`medium-live-undo run` removes both files when they name `liveuser`, also when
the record does not list them. The fix is `proven`: `bonito:kde` `btrfs_migrate`
run 53065574934 passed, and its `live-undo` journal has:

```
medium-live-undo: /etc/cups/subscriptions.conf: removed
medium-live-undo: /etc/cups/subscriptions.conf.O: removed
```
