# utils/extras.py — paid extras a client can ask for (Aaron switches them on). Each is an AddOn row with kind=<key>:
#   requested -> active (Aaron switched it on) | paused. The extras themselves are separate projects.
# Only list an extra here once it exists and can be switched on: everything in this list is offered to clients on My plan.
# With nothing in it, the Extras section is hidden. Entry: {"key", "icon", "name", "line" (what it does), "price"}.
EXTRAS = []


def status(account, key):
    ad = account.addon(key)
    return ad.status if ad else None
