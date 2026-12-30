import unittest
from types import SimpleNamespace

from subsync.rules import (
    can_modify_member,
    flair_for_key,
    flair_needs_resync,
    index_members,
    keys_with_flairs,
    parse_flair_color,
    role_keys,
    roles_to_add,
    roles_to_remove,
    stale_flairs,
    subscription_keys,
    target_nick,
    valid_role_keys,
)

# role IDs for the flairs and subscriptions a guild syncs
SUB_ROLE = 101
TIER4_ROLE = 102
MOD_ROLE = 103
TWITCH_ROLE = 104
UNSYNCED_ROLE = 999

FLAIRMAP = {SUB_ROLE: "subscriber-tier-1", TIER4_ROLE: "subscriber-tier-4", MOD_ROLE: "moderator", TWITCH_ROLE: "twitch-subscriber"}
ROLEMAP = {key: role for role, key in FLAIRMAP.items()}


def flair(name, label=None, color="#EE1F1F", tiers=(), twitch=False):
    return {"name": name, "label": label or name.capitalize(), "color": color, "subscriberTiers": list(tiers), "twitchSubscriber": twitch}


def profile(*features, tier=None, twitch=False, nick="Cake", username="Cake"):
    dgg_sub = None if tier is None else {"tier": tier, "type": f"1-MONTH-SUB{tier}"}
    return {"nick": nick, "username": username, "features": list(features), "dggSub": dgg_sub, "twitchSub": twitch}


def api_member(auth_id, status="Active", dgg_sub=None, **overrides):
    m = {"authId": str(auth_id), "status": status, "dggSub": dgg_sub, "nick": f"user{auth_id}", "features": []}
    m.update(overrides)
    return m


def member(member_id, top_role):
    return SimpleNamespace(id=member_id, top_role=top_role)


class FlairColorTest(unittest.TestCase):
    def test_parses_hex_color(self):
        self.assertEqual(parse_flair_color("#EE1F1F"), 0xEE1F1F)

    def test_empty_color_is_black(self):
        self.assertEqual(parse_flair_color(""), 0x000000)

    def test_null_color_is_black(self):
        self.assertEqual(parse_flair_color(None), 0x000000)


class FlairResyncTest(unittest.TestCase):
    def test_matching_role_is_left_alone(self):
        # str(disnake.Color) is lowercase hex
        self.assertFalse(flair_needs_resync("Admin", "#ee1f1f", flair("admin", "Admin", "#EE1F1F")))

    def test_renamed_role_is_resynced(self):
        self.assertTrue(flair_needs_resync("Renamed", "#ee1f1f", flair("admin", "Admin", "#EE1F1F")))

    def test_recolored_role_is_resynced(self):
        self.assertTrue(flair_needs_resync("Admin", "#000000", flair("admin", "Admin", "#EE1F1F")))

    def test_a_flair_without_a_color_is_black(self):
        self.assertFalse(flair_needs_resync("Admin", "#000000", flair("admin", "Admin", None)))
        self.assertTrue(flair_needs_resync("Admin", "#ee1f1f", flair("admin", "Admin", None)))


class RoleKeysTest(unittest.TestCase):
    def test_flair_names_and_subscription_keys_are_kept(self):
        self.assertEqual(role_keys(["flair12", "subscriber-tier-1", "twitch-subscriber"]), {"flair12", "subscriber-tier-1", "twitch-subscriber"})

    def test_legacy_subscription_flairs_become_their_subscription(self):
        self.assertEqual(
            role_keys(["flair12", "flair8", "flair3", "flair1", "flair13", "flair42", "flair9"]),
            {"flair12", "subscriber-tier-4", "subscriber-tier-3", "subscriber-tier-2", "subscriber-tier-1", "subscriber-tier-5", "twitch-subscriber"},
        )


class FlairForKeyTest(unittest.TestCase):
    API = [flair("flair12"), flair("flair99", tiers=[1, 2]), flair("flair13"), flair("flair77", twitch=True)]

    def test_a_tier_looks_like_the_flair_it_gives(self):
        self.assertEqual(flair_for_key(self.API, "subscriber-tier-2")["name"], "flair99")

    def test_twitch_looks_like_the_flair_it_gives(self):
        self.assertEqual(flair_for_key(self.API, "twitch-subscriber")["name"], "flair77")

    def test_a_flair_name_is_that_flair(self):
        self.assertEqual(flair_for_key(self.API, "flair12")["name"], "flair12")

    def test_a_tier_that_gives_no_flair(self):
        self.assertIsNone(flair_for_key(self.API, "subscriber-tier-3"))

    def test_a_flair_missing_from_the_api(self):
        self.assertIsNone(flair_for_key(self.API, "retired"))

    def test_flairs_json_without_subscription_fields(self):
        self.assertIsNone(flair_for_key([{"name": "flair13", "label": "T1", "color": ""}], "subscriber-tier-1"))
        self.assertIsNone(flair_for_key([{"name": "flair9", "label": "Twitch", "color": ""}], "twitch-subscriber"))


class KeysWithFlairsTest(unittest.TestCase):
    def test_in_the_apis_order_leaving_out_keys_without_a_flair(self):
        api = [flair("flair42", tiers=[4, 5]), flair("flair12"), flair("flair13", tiers=[1])]
        keys = {"subscriber-tier-1", "subscriber-tier-3", "subscriber-tier-4", "subscriber-tier-5", "flair12"}
        self.assertEqual(
            [(key, f["name"]) for key, f in keys_with_flairs(api, keys)],
            [("subscriber-tier-4", "flair42"), ("subscriber-tier-5", "flair42"), ("flair12", "flair12"), ("subscriber-tier-1", "flair13")],
        )


class StaleFlairsTest(unittest.TestCase):
    def test_flairs_must_be_in_api_and_config(self):
        api = [flair("flair12"), flair("flair5"), flair("admin")]
        self.assertEqual(valid_role_keys(api, {"flair12", "flair5", "retired"}), {"flair12", "flair5"})

    def test_subscriptions_in_config_stay_valid_without_a_flair(self):
        self.assertEqual(valid_role_keys([flair("flair12")], {"subscriber-tier-1", "twitch-subscriber"}), {"subscriber-tier-1", "twitch-subscriber"})

    def test_picks_mappings_for_invalid_keys(self):
        rows = [(SUB_ROLE, "subscriber-tier-1"), (TIER4_ROLE, "retired"), (MOD_ROLE, "moderator")]
        self.assertEqual(stale_flairs(rows, {"subscriber-tier-1", "moderator"}), [(TIER4_ROLE, "retired")])

    def test_nothing_stale(self):
        self.assertEqual(stale_flairs([(SUB_ROLE, "subscriber-tier-1")], {"subscriber-tier-1"}), [])


class SubscriptionKeysTest(unittest.TestCase):
    def test_not_subscribed(self):
        self.assertEqual(subscription_keys(profile()), [])

    def test_dgg_tier(self):
        self.assertEqual(subscription_keys(profile(tier=3)), ["subscriber-tier-3"])

    def test_twitch_and_dgg(self):
        self.assertEqual(subscription_keys(profile(tier=1, twitch=True)), ["subscriber-tier-1", "twitch-subscriber"])

    def test_tier_as_a_string(self):
        self.assertEqual(subscription_keys(profile(tier="4")), ["subscriber-tier-4"])

    def test_profile_without_the_fields(self):
        self.assertEqual(subscription_keys({"features": []}), [])


class RolesToAddTest(unittest.TestCase):
    def test_adds_roles_for_synced_features_and_subscriptions(self):
        self.assertEqual(roles_to_add([], profile("moderator", tier=4, twitch=True), ROLEMAP), [MOD_ROLE, TIER4_ROLE, TWITCH_ROLE])

    def test_skips_roles_the_member_has(self):
        self.assertEqual(roles_to_add([SUB_ROLE], profile("moderator", tier=1), ROLEMAP), [MOD_ROLE])

    def test_ignores_features_without_a_role(self):
        self.assertEqual(roles_to_add([], profile("protected", "moderator"), ROLEMAP), [MOD_ROLE])

    def test_repeated_feature_is_added_once(self):
        self.assertEqual(roles_to_add([], profile("moderator", "moderator"), ROLEMAP), [MOD_ROLE])

    def test_a_subscription_role_goes_by_the_subscription_not_the_flair(self):
        # Tier 1 used to give flair13; whichever flair it gives now, the tier gets the role.
        self.assertEqual(roles_to_add([], profile("flair13"), ROLEMAP), [])
        self.assertEqual(roles_to_add([], profile("flair99", tier=1), ROLEMAP), [SUB_ROLE])

    def test_a_tier_with_no_role(self):
        self.assertEqual(roles_to_add([], profile(tier=5), ROLEMAP), [])

    def test_role_ids_stored_as_strings_still_match(self):
        self.assertEqual(roles_to_add([SUB_ROLE], profile(tier=1), {"subscriber-tier-1": str(SUB_ROLE)}), [])


class RolesToRemoveTest(unittest.TestCase):
    def test_removes_roles_for_lost_features_and_subscriptions(self):
        self.assertEqual(roles_to_remove([SUB_ROLE, TIER4_ROLE, MOD_ROLE, TWITCH_ROLE], profile(tier=1), FLAIRMAP), {TIER4_ROLE, MOD_ROLE, TWITCH_ROLE})

    def test_keeps_roles_for_current_features_and_subscriptions(self):
        self.assertEqual(roles_to_remove([SUB_ROLE, MOD_ROLE, TWITCH_ROLE], profile("moderator", tier=1, twitch=True), FLAIRMAP), set())

    def test_a_subscriber_whose_tier_now_gives_another_flair_keeps_the_role(self):
        self.assertEqual(roles_to_remove([SUB_ROLE], profile("flair99", tier=1), FLAIRMAP), set())

    def test_unlinked_member_loses_every_synced_role(self):
        self.assertEqual(roles_to_remove([SUB_ROLE, MOD_ROLE, UNSYNCED_ROLE], None, FLAIRMAP), {SUB_ROLE, MOD_ROLE})

    def test_never_touches_roles_the_bot_does_not_sync(self):
        self.assertEqual(roles_to_remove([UNSYNCED_ROLE], profile(), FLAIRMAP), set())
        self.assertEqual(roles_to_remove([UNSYNCED_ROLE], None, FLAIRMAP), set())


class IndexMembersTest(unittest.TestCase):
    def test_indexes_active_accounts_by_int_discord_id(self):
        index = index_members({"status": "success", "data": [api_member(252869311545212928)]})
        self.assertEqual(list(index), [252869311545212928])

    def test_skips_inactive_accounts(self):
        index = index_members({"status": "success", "data": [api_member(1), api_member(2, status="Banned")]})
        self.assertEqual(list(index), [1])

    def test_copies_dgg_sub_to_subscription(self):
        sub = {"tier": "4", "source": "destiny.gg"}
        index = index_members({"status": "success", "data": [api_member(1, dgg_sub=sub), api_member(2)]})
        self.assertEqual(index[1]["subscription"], sub)
        self.assertNotIn("subscription", index[2])

    def test_failed_request_returns_none(self):
        self.assertIsNone(index_members(None))

    def test_unsuccessful_response_returns_none(self):
        self.assertIsNone(index_members({"status": "error", "data": []}))

    def test_empty_success_is_an_empty_index(self):
        self.assertEqual(index_members({"status": "success", "data": []}), {})


class TargetNickTest(unittest.TestCase):
    def test_prefers_nick(self):
        self.assertEqual(target_nick({"nick": "Cake", "username": "cake_account"}), "Cake")

    def test_falls_back_to_username(self):
        self.assertEqual(target_nick({"nick": "", "username": "cake_account"}), "cake_account")

    def test_no_name(self):
        self.assertIsNone(target_nick({}))


class CanModifyMemberTest(unittest.TestCase):
    OWNER_ID = 1

    def test_bot_above_target(self):
        self.assertTrue(can_modify_member(member(10, top_role=5), member(20, top_role=3), self.OWNER_ID))

    def test_bot_not_in_guild(self):
        self.assertFalse(can_modify_member(None, member(20, top_role=3), self.OWNER_ID))

    def test_server_owner(self):
        self.assertFalse(can_modify_member(member(10, top_role=5), member(self.OWNER_ID, top_role=0), self.OWNER_ID))

    def test_target_with_equal_top_role(self):
        self.assertFalse(can_modify_member(member(10, top_role=5), member(20, top_role=5), self.OWNER_ID))

    def test_target_above_bot(self):
        self.assertFalse(can_modify_member(member(10, top_role=5), member(20, top_role=7), self.OWNER_ID))


if __name__ == "__main__":
    unittest.main()
