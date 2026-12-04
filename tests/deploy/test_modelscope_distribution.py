from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))

import mlog_mcp_http_profiles as mcp_http  # noqa: E402
import mlog_oauth as oauth  # noqa: E402


class ModelScopeDistributionMaterialsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        bundle = ROOT / "deploy" / "modelscope"
        cls.service = json.loads((bundle / "service-metadata.json").read_text(encoding="utf-8"))
        cls.connection = json.loads((bundle / "remote-connection.json").read_text(encoding="utf-8"))
        cls.verification = json.loads((bundle / "verification.json").read_text(encoding="utf-8"))

    def test_bilingual_metadata_has_existing_project_assets_and_endpoint(self):
        service = self.service
        self.assertEqual(service["schema"], "mlogent-modelscope-draft/v1")
        self.assertEqual(service["platform_field_mapping"], "unverified")
        self.assertIn("en", service["display_name"])
        self.assertIn("zh-CN", service["display_name"])
        self.assertEqual(service["category_candidate"], {
            "en": "Developer Tools", "zh-CN": "开发者工具",
        })
        self.assertTrue({"Mindustry", "MCP", "Logic", "Blueprints", "Knowledge Base"}
                        .issubset(set(service["tags_candidate"])))
        self.assertEqual(service["license"]["spdx_id"], "MIT")
        self.assertTrue((ROOT / service["license"]["file"]).is_file())
        self.assertIn("en", service["description"])
        self.assertIn("zh-CN", service["description"])
        capabilities = service["tool_capabilities"]
        self.assertEqual([item["name"] for item in capabilities],
                         service["reader_tool_catalog_snapshot"])
        for item in capabilities:
            self.assertIn("en", item["summary"])
            self.assertIn("zh-CN", item["summary"])
        self.assertEqual(service["repository"], "https://github.com/IliaryLS/Mlogent")
        self.assertEqual(service["homepage"], "https://mcp.iliary.life/")
        self.assertIn("/docs/assets/mlogent-icon.png", service["icon"])
        self.assertEqual(service["remote_candidate"]["endpoint"],
                         "https://mcp.iliary.life/mcp")

    def test_remote_material_never_embeds_a_static_token(self):
        service = self.service
        remote = service["remote_candidate"]
        self.assertFalse(remote["static_bearer_token"])
        self.assertFalse(remote["platform_support_verified"])
        self.assertEqual(remote["client_registration"], "dynamic")
        self.assertEqual(remote["pkce_method"], "S256")
        self.assertEqual(self.connection, {"mcpServers": {"mlogent": {
            "type": "http", "url": remote["endpoint"],
        }}})
        self.assertEqual(service["hosted"]["status"], "BLOCKED")

    def test_remote_oauth_metadata_matches_the_existing_issuer(self):
        server = oauth.as_metadata()
        resource = oauth.resource_metadata()
        remote = self.service["remote_candidate"]
        self.assertEqual(remote["oauth_issuer"], server["issuer"])
        self.assertEqual(remote["oauth_issuer"], resource["resource"])
        self.assertEqual(remote["oauth_authorization_server_metadata"],
                         server["issuer"] + "/.well-known/oauth-authorization-server")
        self.assertEqual(remote["oauth_resource_metadata"],
                         resource["resource"] + "/.well-known/oauth-protected-resource")
        self.assertIn("S256", server["code_challenge_methods_supported"])
        self.assertIn("none", server["token_endpoint_auth_methods_supported"])

    def test_reader_tool_catalog_is_snapshot_of_the_real_acl_filtered_list(self):
        _, reply = mcp_http.dispatch(
            {"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
            profile="reader", principal="distribution-materials-test",
        )
        actual = [tool["name"] for tool in reply["result"]["tools"]]
        self.assertEqual(actual, self.service["reader_tool_catalog_snapshot"])

        _, denied = mcp_http.dispatch(
            {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
             "params": {"name": "mlog_revision", "arguments": {}}},
            profile="reader", principal="distribution-materials-test",
        )
        self.assertTrue(denied["result"]["isError"])

    def test_unverified_platform_and_missing_website_source_remain_explicit(self):
        self.assertEqual(self.verification["third_party_remote_streamable_http"], "UNVERIFIED")
        self.assertEqual(self.verification["third_party_stdio_listing"], "UNVERIFIED")
        self.assertEqual(self.verification["hosted_user_oauth_delegation"],
                         "UNVERIFIED_AND_BLOCKED_FOR_IMPLEMENTATION")
        self.assertFalse(self.verification["website"]["landing_site_source_in_this_repository"])
        self.assertTrue(self.verification["website"]["mcp_apps_source_in_this_repository"])
        self.assertEqual(self.verification["playground_status"],
                         "BLOCKED_UNTIL_GENERAL_LANDING_SITE_SOURCE_PATH_IS_AVAILABLE")


if __name__ == "__main__":
    unittest.main()
