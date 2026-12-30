"""
The decisions behind flair, role and nickname sync.

Everything here is a pure function of plain data and Discord objects' attributes,
with no config, database or bot dependency, so it can be tested directly. The
callers in subsync.sync, subsync.translator and commands.sync apply the results.
"""


def parse_flair_color(color):
    """Convert a flair's "#RRGGBB" color to an int; an empty or null color is black."""
    if not color:
        return 0x000000
    return int(color.replace("#", "0x"), 16)


def flair_needs_resync(role_name, role_color, flair):
    """True if a role's name or color (str(role.color)) has drifted from its flair."""
    return role_name != flair['label'] or role_color != f"#{parse_flair_color(flair['color']):06x}"


# A role is kept either for a flair, keyed by the flair's name, or for a
# subscription, keyed as the website names the subscription's automatic flair
# condition. Admins choose which flair a subscription gives, so who gets a
# subscription's role depends on the subscription alone; the role only takes
# its name and color from the flair.
TIER_KEYS = {f"subscriber-tier-{tier}": tier for tier in range(1, 6)}
TWITCH_KEY = "twitch-subscriber"
SUBSCRIPTION_KEYS = set(TIER_KEYS) | {TWITCH_KEY}

# The flair each subscription gave before admins could choose. A config that
# still translates one of them gets that subscription's role.
LEGACY_SUBSCRIPTION_FLAIRS = {
    "flair13": "subscriber-tier-1",
    "flair1": "subscriber-tier-2",
    "flair3": "subscriber-tier-3",
    "flair8": "subscriber-tier-4",
    "flair42": "subscriber-tier-5",
    "flair9": TWITCH_KEY,
}


def role_keys(translate):
    """The config's translate entries (flair names and subscription keys) as role keys."""
    return {LEGACY_SUBSCRIPTION_FLAIRS.get(entry, entry) for entry in translate}


def flair_for_key(flair_json, key):
    """
    The flair a role key's role looks like, or None: the flair of that name or,
    for a subscription, the one flairs.json says the subscription gives.
    """
    if key == TWITCH_KEY:
        return next((flair for flair in flair_json if flair.get('twitchSubscriber')), None)
    if key in TIER_KEYS:
        return next((flair for flair in flair_json if TIER_KEYS[key] in flair.get('subscriberTiers', [])), None)
    return next((flair for flair in flair_json if flair['name'] == key), None)


def keys_with_flairs(flair_json, keys):
    """
    The keys that have a flair to look like right now, each with its flair, in
    the flairs API's order (and by key where two share a flair), which is the
    order their roles are created in.
    """
    found = [(key, flair_for_key(flair_json, key)) for key in keys]
    order = {flair['name']: index for index, flair in enumerate(flair_json)}
    return sorted(((key, flair) for key, flair in found if flair is not None), key=lambda pair: (order[pair[1]['name']], pair[0]))


def valid_role_keys(flair_json, keys):
    """
    The role keys whose roles should exist: a flair's while the flairs API has
    the flair, and a subscription's even while it gives no flair.
    """
    names = {flair['name'] for flair in flair_json}
    return {key for key in keys if key in SUBSCRIPTION_KEYS or key in names}


def stale_flairs(rows, valid_keys):
    """
    Pick the (role_id, role_key) mappings whose key is no longer valid.

    Args:
        rows: (discord_role, dgg_flair) pairs from the flairmap table
        valid_keys: set returned by valid_role_keys()
    """
    return [(role_id, key) for role_id, key in rows if key not in valid_keys]


def subscription_keys(profile):
    """
    The subscription keys a profile is entitled to, from its dggSub (the highest
    tier subscribed on DGG) and twitchSub. Both profile APIs have them.
    """
    keys = []
    tier = (profile.get('dggSub') or {}).get('tier')
    if tier is not None:
        keys.append(f"subscriber-tier-{int(tier)}")
    if profile.get('twitchSub'):
        keys.append(TWITCH_KEY)
    return keys


def entitled_keys(profile):
    """The role keys a profile is entitled to: its flairs' names, then its subscriptions."""
    return list(profile['features']) + subscription_keys(profile)


def roles_to_add(member_role_ids, profile, rolemap):
    """
    The role IDs a member should be given for their profile's flairs and subscriptions.

    Args:
        member_role_ids: IDs of the roles the member already has
        profile: DGG profile dict
        rolemap: role key -> role ID, as built by subsync.sync.role_map()
    """
    have = {int(role_id) for role_id in member_role_ids}
    add = []
    for key in entitled_keys(profile):
        if key in rolemap and int(rolemap[key]) not in have and rolemap[key] not in add:
            add.append(rolemap[key])
    return add


def roles_to_remove(member_role_ids, profile, flairmap):
    """
    The synced role IDs a member has but is no longer entitled to.

    A member with no linked profile (profile is None) loses every synced role.

    Args:
        member_role_ids: IDs of the roles the member has
        profile: DGG profile dict, or None if the member isn't linked
        flairmap: role ID -> role key, as built by subsync.sync.flair_map()
    """
    synced = set(member_role_ids) & set(flairmap.keys())
    if profile is None:
        return synced
    entitled = set(entitled_keys(profile))
    return {role_id for role_id in synced if flairmap[role_id] not in entitled}


def index_members(response):
    """
    Index the all-users API response by Discord ID.

    Only active accounts are indexed. Each entry gets a "subscription" key
    copied from "dggSub" so it matches the single-profile API response.
    Returns None if the response is missing or unsuccessful.
    """
    if not response or response.get('status') != "success":
        return None

    index = {}
    for member in response['data']:
        if member['status'] != "Active":
            continue

        # Discord IDs arrive as strings; disnake uses ints
        snowflake = int(member['authId'])
        index[snowflake] = member

        if member['dggSub'] is not None:
            member['subscription'] = member['dggSub']

    return index


def target_nick(profile):
    """The Discord nickname a profile syncs to, or None if it has no name."""
    return profile.get('nick') or profile.get('username')


def can_modify_member(bot_member, target_member, owner_id):
    """
    True if the bot can change the target member's nickname.

    Args:
        bot_member: the bot's own Member in the guild, or None if not found
        target_member: the Member to modify
        owner_id: the guild owner's user ID
    """
    if bot_member is None:
        return False

    # nobody can change the server owner's nickname
    if target_member.id == owner_id:
        return False

    # the bot's highest role must be above the target's
    return bot_member.top_role > target_member.top_role
