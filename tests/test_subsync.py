import unittest

import disnake

from discord.background import BackgroundSync
from subsync.sync import MemberSync
from subsync.translator import FlairTranslator
from tests.fakes import FakeApi, FakeGuild, FakeMember, migrated_store

NOW = "2026-10-04T18:00:00+00:00"


def flair(name, label=None, color="#ee1f1f", tiers=(), twitch=False):
    return {"name": name, "label": label or name.capitalize(), "color": color, "subscriberTiers": list(tiers), "twitchSubscriber": twitch}


def profile(*features, tier=None, nick="Cake"):
    dgg_sub = None if tier is None else {"tier": tier}
    return {"nick": nick, "username": nick, "features": list(features), "subscription": dgg_sub, "dggSub": dgg_sub, "twitchSub": False}


class MemberSyncTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.store = migrated_store(self)
        self.api = FakeApi()
        self.sync = MemberSync(self.store, self.api)

        self.guild = FakeGuild()
        self.sub_role = self.guild.add_role("Sub")
        self.mod_role = self.guild.add_role("Mod")
        self.other_role = self.guild.add_role("Other")
        self.store.add_flair_role(self.guild.id, self.sub_role.id, "subscriber-tier-1", NOW)
        self.store.add_flair_role(self.guild.id, self.mod_role.id, "moderator", NOW)

    async def test_adds_roles_for_profile_features_and_subscription(self):
        member = FakeMember(self.guild)
        self.api.profiles[member.id] = profile("moderator", tier=1)
        await self.sync.update_member(member)
        self.assertEqual(member.role_ids(), {self.sub_role.id, self.mod_role.id})

    async def test_removes_roles_for_lost_features(self):
        member = FakeMember(self.guild, roles=[self.sub_role, self.mod_role, self.other_role])
        self.api.profiles[member.id] = profile("moderator")
        await self.sync.update_member(member)
        self.assertEqual(member.role_ids(), {self.mod_role.id, self.other_role.id})

    async def test_unlinked_member_loses_synced_roles_only(self):
        member = FakeMember(self.guild, roles=[self.sub_role, self.other_role])
        await self.sync.update_member(member)
        self.assertEqual(member.role_ids(), {self.other_role.id})

    async def test_uses_the_index_instead_of_the_api(self):
        member = FakeMember(self.guild)
        self.api.profiles[member.id] = profile()
        await self.sync.update_member(member, dgg_index={member.id: profile(tier=1)})
        self.assertEqual(member.role_ids(), {self.sub_role.id})

    async def test_member_missing_from_the_index_is_treated_as_unlinked(self):
        member = FakeMember(self.guild, roles=[self.sub_role])
        self.api.profiles[member.id] = profile(tier=1)
        await self.sync.update_member(member, dgg_index={})
        self.assertEqual(member.role_ids(), set())

    async def test_mapping_for_an_uncached_role_is_skipped_not_deleted(self):
        self.guild.roles.remove(self.mod_role)
        self.assertEqual(self.sync.flair_map(self.guild), {self.sub_role.id: "subscriber-tier-1"})
        self.assertIsNotNone(self.store.flair_role(self.guild.id, "moderator"))

    async def test_username_sync_sets_nick_and_verified_role(self):
        member = FakeMember(self.guild, nick="old")
        await self.sync.update_member_username(member, {member.id: profile(nick="Cake")})
        self.assertEqual(member.nick, "Cake")
        self.assertEqual([role.name for role in member.roles], ["Dgg Verified"])

    async def test_username_sync_skips_members_above_the_bot(self):
        member = FakeMember(self.guild, nick="old", top_position=200)
        await self.sync.update_member_username(member, {member.id: profile(nick="Cake")})
        self.assertEqual(member.nick, "old")

    async def test_username_sync_skips_the_server_owner(self):
        member = FakeMember(self.guild, member_id=self.guild.owner_id, nick="old")
        await self.sync.update_member_username(member, {member.id: profile(nick="Cake")})
        self.assertEqual(member.nick, "old")

    async def test_member_index(self):
        self.api.all_profiles_response = {"status": "success", "data": [{"authId": "42", "status": "Active", "dggSub": None}]}
        self.assertEqual(list(await self.sync.get_all_members_indexed()), [42])

    async def test_member_index_failure(self):
        self.api.all_profiles_response = None
        self.assertIsNone(await self.sync.get_all_members_indexed())


class FlairTranslatorTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.store = migrated_store(self)
        self.api = FakeApi(flairs=[
            flair("flair13", "Tier 1", tiers=[1]),
            flair("flair8", "Tier 4", tiers=[4]),
            flair("flair12", "Broadcaster", color="#ffffff"),
            flair("admin"),
        ])
        self.translator = FlairTranslator(self.store, self.api, ["subscriber-tier-1", "subscriber-tier-4", "flair12"], resync_properties=True)
        self.guild = FakeGuild()

    def mapped_role(self, key):
        return self.guild.get_role(self.store.flair_role(self.guild.id, key))

    async def test_creates_a_role_per_translated_flair_and_subscription(self):
        await self.translator.flairs_to_roles(self.guild)
        self.assertEqual(sorted(role.name for role in self.guild.roles), ["Broadcaster", "Tier 1", "Tier 4"])
        self.assertEqual(self.mapped_role("subscriber-tier-1").name, "Tier 1")
        self.assertEqual(str(self.mapped_role("subscriber-tier-1").color), "#ee1f1f")
        self.assertEqual(self.mapped_role("flair12").name, "Broadcaster")

    async def test_legacy_config_names_get_their_subscriptions_roles(self):
        self.translator = FlairTranslator(self.store, self.api, ["flair13", "flair8", "flair12"], resync_properties=True)
        await self.translator.flairs_to_roles(self.guild)
        self.assertEqual(self.mapped_role("subscriber-tier-1").name, "Tier 1")
        self.assertEqual(self.mapped_role("subscriber-tier-4").name, "Tier 4")
        self.assertIsNone(self.store.flair_role(self.guild.id, "flair13"))

    async def test_second_run_creates_nothing_new(self):
        await self.translator.flairs_to_roles(self.guild)
        roles = list(self.guild.roles)
        await self.translator.flairs_to_roles(self.guild)
        self.assertEqual(self.guild.roles, roles)

    async def test_a_tier_given_another_flair_keeps_its_role_restyled(self):
        await self.translator.flairs_to_roles(self.guild)
        role = self.mapped_role("subscriber-tier-1")
        self.api.flair_list = [
            flair("flair13", "Tier 1"),
            flair("flair99", "Festive Tier 1", color="#00ff00", tiers=[1]),
            flair("flair8", "Tier 4", tiers=[4]),
            flair("flair12", "Broadcaster", color="#ffffff"),
        ]
        await self.translator.flairs_to_roles(self.guild)
        self.assertIs(self.mapped_role("subscriber-tier-1"), role)
        self.assertEqual((role.name, str(role.color)), ("Festive Tier 1", "#00ff00"))
        self.assertFalse(role.deleted)

    async def test_a_tier_that_gives_no_flair_keeps_its_role_as_it_is(self):
        await self.translator.flairs_to_roles(self.guild)
        role = self.mapped_role("subscriber-tier-4")
        # tier 4's flair was deleted
        self.api.flair_list = [flair("flair13", "Tier 1", tiers=[1]), flair("flair12", "Broadcaster", color="#ffffff")]
        await self.translator.flairs_to_roles(self.guild)
        self.assertIs(self.mapped_role("subscriber-tier-4"), role)
        self.assertEqual(role.name, "Tier 4")
        self.assertFalse(role.deleted)

    async def test_a_subscription_without_a_flair_gets_no_role_yet(self):
        self.translator = FlairTranslator(self.store, self.api, ["twitch-subscriber"], resync_properties=True)
        await self.translator.flairs_to_roles(self.guild)
        self.assertEqual(self.guild.roles, [])
        self.api.flair_list = [flair("flair9", "Twitch Subscriber", twitch=True)]
        await self.translator.flairs_to_roles(self.guild)
        self.assertEqual(self.mapped_role("twitch-subscriber").name, "Twitch Subscriber")

    async def test_a_tier_given_a_flair_without_a_color_gets_a_black_role(self):
        self.api.flair_list = [flair("flair14", "Minecraft VIP", color=None, tiers=[1])]
        self.translator = FlairTranslator(self.store, self.api, ["subscriber-tier-1"], resync_properties=True)
        await self.translator.flairs_to_roles(self.guild)
        role = self.mapped_role("subscriber-tier-1")
        self.assertEqual((role.name, str(role.color)), ("Minecraft VIP", "#000000"))
        await self.translator.flairs_to_roles(self.guild)
        self.assertIs(self.mapped_role("subscriber-tier-1"), role)

    async def test_reverts_edited_roles(self):
        await self.translator.flairs_to_roles(self.guild)
        role = self.mapped_role("subscriber-tier-1")
        role.name = "Renamed"
        role.color = disnake.Color(0)
        await self.translator.flairs_to_roles(self.guild)
        self.assertEqual((role.name, str(role.color)), ("Tier 1", "#ee1f1f"))

    async def test_leaves_edits_when_resync_is_off(self):
        self.translator.resync_properties = False
        await self.translator.flairs_to_roles(self.guild)
        role = self.mapped_role("subscriber-tier-1")
        role.name = "Renamed"
        await self.translator.flairs_to_roles(self.guild)
        self.assertEqual(role.name, "Renamed")

    async def test_recreates_a_deleted_role(self):
        await self.translator.flairs_to_roles(self.guild)
        old = self.mapped_role("subscriber-tier-1")
        self.guild.roles.remove(old)
        await self.translator.flairs_to_roles(self.guild)
        self.assertNotEqual(self.store.flair_role(self.guild.id, "subscriber-tier-1"), old.id)
        self.assertEqual(self.mapped_role("subscriber-tier-1").name, "Tier 1")

    async def test_uncached_role_is_not_recreated(self):
        await self.translator.flairs_to_roles(self.guild)
        role = self.mapped_role("subscriber-tier-1")
        self.guild.roles.remove(role)
        self.guild.uncached_roles.append(role)
        await self.translator.flairs_to_roles(self.guild)
        self.assertEqual(self.store.flair_role(self.guild.id, "subscriber-tier-1"), role.id)

    async def test_removes_role_and_mapping_for_a_flair_gone_from_the_api(self):
        await self.translator.flairs_to_roles(self.guild)
        role = self.mapped_role("flair12")
        self.api.flair_list = [flair("flair13", "Tier 1", tiers=[1]), flair("flair8", "Tier 4", tiers=[4])]
        await self.translator.flairs_to_roles(self.guild)
        self.assertTrue(role.deleted)
        self.assertIsNone(self.store.flair_role(self.guild.id, "flair12"))

    async def test_removes_role_and_mapping_for_a_key_dropped_from_config(self):
        await self.translator.flairs_to_roles(self.guild)
        role = self.mapped_role("subscriber-tier-4")
        self.translator.translate = {"subscriber-tier-1", "flair12"}
        await self.translator.flairs_to_roles(self.guild)
        self.assertTrue(role.deleted)
        self.assertIsNone(self.store.flair_role(self.guild.id, "subscriber-tier-4"))

    async def test_keeps_mapping_when_role_delete_fails(self):
        await self.translator.flairs_to_roles(self.guild)
        self.guild.fail_role_deletes = True
        self.translator.translate = {"subscriber-tier-1", "flair12"}
        await self.translator.flairs_to_roles(self.guild)
        self.assertIsNotNone(self.store.flair_role(self.guild.id, "subscriber-tier-4"))

    async def test_api_failure_changes_nothing(self):
        await self.translator.flairs_to_roles(self.guild)
        self.api.flair_list = None
        await self.translator.flairs_to_roles(self.guild)
        self.assertEqual(len(self.store.flair_mappings(self.guild.id)), 3)


class BackgroundSyncTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.store = migrated_store(self)
        self.api = FakeApi(flairs=[flair("flair13", "Tier 1", tiers=[1])])
        self.member_sync = MemberSync(self.store, self.api)
        self.translator = FlairTranslator(self.store, self.api, ["subscriber-tier-1"], resync_properties=True)
        self.cog = BackgroundSync(None, self.store, self.member_sync, self.translator, refresh_minutes=240)

        self.guild = FakeGuild()
        self.member = FakeMember(self.guild, nick="old")

    def index(self, *features, tier=None, nick="Cake"):
        dgg_sub = None if tier is None else {"tier": tier, "type": f"1-MONTH-SUB{tier}", "startDate": NOW, "endDate": NOW}
        self.api.all_profiles_response = {"status": "success", "data": [
            {"authId": str(self.member.id), "status": "Active", "dggSub": dgg_sub, "twitchSub": False, "nick": nick, "features": list(features)},
        ]}

    async def test_interval_comes_from_config(self):
        self.assertEqual(self.cog.background_update_roles.minutes, 240)

    async def test_syncs_roles_and_names_where_enabled(self):
        self.store.set_sync_settings(self.guild.id, sync_subscription=True, sync_username=True)
        self.index("flair13", tier=1)
        await self.cog.sync_guilds([self.guild])
        self.assertEqual(sorted(role.name for role in self.member.roles), ["Dgg Verified", "Tier 1"])
        self.assertEqual(self.member.nick, "Cake")

    async def test_username_only_does_not_create_flair_roles(self):
        self.store.set_sync_settings(self.guild.id, sync_username=True)
        self.index("flair13", tier=1)
        await self.cog.sync_guilds([self.guild])
        self.assertEqual(self.store.flair_mappings(self.guild.id), [])
        self.assertEqual(self.member.nick, "Cake")

    async def test_skips_disabled_guilds(self):
        self.index("flair13", tier=1)
        await self.cog.sync_guilds([self.guild])
        self.assertEqual((self.member.roles, self.member.nick), ([], "old"))

    async def test_skips_the_pass_when_the_index_fails(self):
        self.store.set_sync_settings(self.guild.id, sync_subscription=True, sync_username=True)
        self.api.all_profiles_response = None
        self.api.profiles[self.member.id] = profile("flair13", tier=1)
        await self.cog.sync_guilds([self.guild])
        self.assertEqual((self.member.roles, self.member.nick), ([], "old"))


if __name__ == "__main__":
    unittest.main()
