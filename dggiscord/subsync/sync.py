import logging

import disnake

from subsync.rules import roles_to_add, roles_to_remove, index_members, target_nick, can_modify_member

logger = logging.getLogger(__name__)
logger.info("loading...")

""" https://www.destiny.gg/api/info/profile?privatekey=xxx&discordid=252869311545212928
{
    nick: "Cake",
    username: "Cake",
    userId: "30157",
    status: "Active",
    createdDate: "2014-01-05T01:55:37+0000",
    roles: [
        "USER",
        "ADMIN",
        "MODERATOR",
        "EMOTES",
        "FLAIRS"
    ],
    features: [
        "protected",
        "moderator",
        "flair5",
        "flair8"
    ],
    subscription: {
        tier: "4",
        source: "destiny.gg",
        type: "1-MONTH-SUB4",
        start: "2018-04-27T22:20:16+0000",
        end: "2019-08-28T22:20:16+0000"
    },
    dggSub: {
        tier: 4,
        type: "1-MONTH-SUB4",
        startDate: "2018-04-27 22:20:16",
        endDate: "2019-08-28 22:20:16"
    },
    twitchSub: false
}

Sub roles go by dggSub and twitchSub, which /api/users-with-auth has too.
"""

# remove a role, requies: role(ID), Discord.Member
async def remove_role(role, member):
    role_obj = member.guild.get_role(role)
    if role_obj is None:
        logger.warning(f"remove_role() role ID:{role} no longer exists in guild {member.guild.id}, skipping")
        return False
    await member.remove_roles(role_obj)
    return True

# add a role, requies: role(ID), Discord.Member
async def add_role(role, member):
    role_obj = member.guild.get_role(role)
    if role_obj is None:
        logger.warning(f"add_role() role ID:{role} no longer exists in guild {member.guild.id}, skipping")
        return False
    await member.add_roles(role_obj)
    return True

# add the "Dgg Verified" role to a member if they don't already have it
async def add_verified_role(member):
    """Add the 'Dgg Verified' role to a member. Creates the role if it doesn't exist. Returns True if role was added, False otherwise."""
    verified_role = disnake.utils.get(member.guild.roles, name="Dgg Verified")

    # Create the role if it doesn't exist
    if verified_role is None:
        try:
            verified_role = await member.guild.create_role(
                name="Dgg Verified",
                color=disnake.Color.green(),
                reason="Auto-created by DGG sync bot for verified users"
            )
            logger.info(f"add_verified_role() created 'Dgg Verified' role in guild {member.guild.id}")
        except disnake.Forbidden:
            logger.warning(f"add_verified_role() forbidden to create role in guild {member.guild.id}")
            return False
        except disnake.HTTPException as e:
            logger.error(f"add_verified_role() failed to create role in guild {member.guild.id}: {e}")
            return False

    if already_has_role(verified_role.id, member):
        logger.debug(f"add_verified_role() member {member.id} already has 'Dgg Verified' role")
        return True

    try:
        await add_role(verified_role.id, member)
        logger.info(f"add_verified_role() added 'Dgg Verified' role to member {member.id} in guild {member.guild.id}")
        return True
    except disnake.Forbidden:
        logger.warning(f"add_verified_role() forbidden to add role to member {member.id} in guild {member.guild.id}")
        return False
    except disnake.HTTPException as e:
        logger.error(f"add_verified_role() failed to add role to member {member.id}: {e}")
        return False

# return true if the user already has the role, required: role(ID), Discord.Member
def already_has_role(roleid, member):
    for role in member.roles:
        if role.id == int(roleid):
            return True

    return False

# checks the roles applied vs what the API has, requires get_profile(), Discord.Member, flair_map()
async def remove_user_roles(profile, member, flairmap):
    for role in roles_to_remove([role.id for role in member.roles], profile, flairmap):
        if profile is None:
            logger.info("remove_user_roles() removing role ID:{0} to member ID:{1.id} server ID:{1.guild.id} (NO SYNC)".format(role, member))
        else:
            logger.info("remove_user_roles() removing role ID:{0} to member ID:{1.id} server ID:{1.guild.id}".format(role, member))
        await remove_role(role, member)

# checks and assigns the role to a user if the user does not already have the role, requires: profile(json), Discord.Member, role_map()
async def add_user_roles(profile, member, rolemap):
    for role in roles_to_add([role.id for role in member.roles], profile, rolemap):
        logger.info("add_user_roles() applying role ID:{0} to member ID:{1.id} on server ID:{1.guild.id}".format(role, member))
        await add_role(role, member)

class MemberSync:
    """Syncs members' roles and nicknames with their DGG profiles."""

    def __init__(self, store, api):
        """
        Args:
            store: helpers.store.Store
            api: helpers.http.DggApi
        """
        self.store = store
        self.api = api

    # build a map of the server's role ID -> role key (a flair name or a subscription key), requires: Discord.Guild
    # Uses guild.get_role (disnake in-memory cache, no HTTP). Skips rows whose role isn't
    # in the cache, but does NOT delete those rows: the cache can be transiently empty
    # after a gateway disconnect or while a guild is unavailable, and silently deleting
    # the mapping on a cache miss caused duplicate role creation.
    # FlairTranslator.flairs_to_roles -> cleanup_stale_flairs is the authoritative path for removing rows.
    def flair_map(self, server):
        flairmap = {}
        for role_id, flair_name in self.store.flair_mappings(server.id):
            if server.get_role(role_id) is not None:
                flairmap[role_id] = flair_name
            else:
                logger.warning(f"flair_map() role ID:{role_id} for flair '{flair_name}' not in cache for guild {server.id}, skipping for this call")

        return flairmap

    # build a map of the role key -> role ID, requires: Discord.Guild
    def role_map(self, server):
        fmap = self.flair_map(server)
        rmap = {value: key for key, value in fmap.items()}
        return rmap

    # get the user's account as it stands on DGG, requires: Discord.Member
    async def get_profile(self, member):
        return await self.api.profile(member.id)

    # the 1 line abstraction to call to update a user throughout the bot, requires: Discord.Member, optional: flair_map() and role_map()
    async def update_member(self, member, fmap=None, rmap=None, dgg_index=None):
        if fmap is None:
            fmap = self.flair_map(member.guild)
        if rmap is None:
            rmap = self.role_map(member.guild)

        # poll DGG for the user if we don't have the subscriber index
        if dgg_index is None:
            logger.info(f'update_member() looking up {member.id} directly against API')
            profile = await self.get_profile(member)
        else:
            # return api result if in index, if not signal None and move on
            profile = dgg_index.get(member.id)
            if profile is not None:
                logger.debug(f'update_member() {member.id} found in subscriber index')

        if profile is not None:
            await add_user_roles(profile, member, rmap)
        await remove_user_roles(profile, member, fmap)

    # get all accounts with discord from dgg, index the data and return a k/v store by Discord ID,
    # or None if the API call failed
    async def get_all_members_indexed(self):
        members = await self.api.all_profiles()

        index = index_members(members)
        if index is None:
            logger.error(f'get_all_members_indexed() API responded with unparsable result {members}')
            return None

        logger.info(f'get_all_members_indexed() Index completed with {len(index)} accounts from {len(members["data"])} results')
        return index

    # update member's username to match DGG profile, requires: Discord.Member, optional: dgg_index
    async def update_member_username(self, member, dgg_index=None):
        # Get profile from index or API
        if dgg_index is None:
            logger.info(f'update_member_username() looking up {member.id} directly against API')
            profile = await self.get_profile(member)
        else:
            profile = dgg_index.get(member.id)
            if profile is not None:
                logger.debug(f'update_member_username() {member.id} found in index')

        if profile is None:
            return

        dgg_nick = target_nick(profile)
        if dgg_nick is None:
            return

        # Check if we can modify this member
        if not can_modify_member(member.guild.me, member, member.guild.owner_id):
            logger.debug(f"update_member_username() cannot modify member {member.id} in guild {member.guild.id}")
            return

        # Skip if nickname already matches
        if member.nick == dgg_nick:
            logger.debug(f"update_member_username() {member.id} nickname already matches '{dgg_nick}'")
            return

        try:
            await member.edit(nick=dgg_nick)
            logger.info(f"update_member_username() set nickname for {member.id} to '{dgg_nick}' in guild {member.guild.id}")
            await add_verified_role(member)
        except disnake.Forbidden:
            logger.warning(f"update_member_username() forbidden to change nickname for {member.id} in guild {member.guild.id}")
        except disnake.HTTPException as e:
            logger.error(f"update_member_username() failed to change nickname for {member.id}: {e}")
