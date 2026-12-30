"""
Key subscription roles by subscription instead of by flair.

Admins now choose which flair each subscription gives on the website, so a
subscription's role is kept by the subscription's key (named as the website
names its automatic flair condition) rather than by the flair it used to give.
The Discord roles themselves, and their permissions, stay as they are.
"""
name = "Key subscription roles by subscription"

# the flair each subscription gave before admins could choose
LEGACY_SUBSCRIPTION_FLAIRS = {
    "flair13": "subscriber-tier-1",
    "flair1": "subscriber-tier-2",
    "flair3": "subscriber-tier-3",
    "flair8": "subscriber-tier-4",
    "flair42": "subscriber-tier-5",
    "flair9": "twitch-subscriber",
}


def upgrade(cur, con):
    """Re-key the legacy subscription flairs' rows by their subscription."""
    for flair, key in LEGACY_SUBSCRIPTION_FLAIRS.items():
        cur.execute("UPDATE flairmap SET dgg_flair = ? WHERE dgg_flair = ?", (key, flair))

    con.commit()


def downgrade(cur, con):
    """Key subscription rows by the flair the subscription used to give."""
    for flair, key in LEGACY_SUBSCRIPTION_FLAIRS.items():
        cur.execute("UPDATE flairmap SET dgg_flair = ? WHERE dgg_flair = ?", (flair, key))

    con.commit()
