from __future__ import annotations

import io
import json
import unittest

from pari_core.studio_bridge import StdioAuthorizedJsonTransport
from pari_sdk.adapters.nibo import NIBO_CREDENTIAL_HEADER, NIBO_ORIGIN, NIBO_SCHEDULES_PATH
from pari_sdk.contracts import ConnectorContext, CredentialRef, ConnectorError


class StdioHostTransportTests(unittest.TestCase):
    def test_sends_only_scoped_reference_and_receives_json(self):
        response = {"type": "host_response", "request_id": 1, "ok": True, "data": {"items": []}}
        output = io.BytesIO()
        transport = StdioAuthorizedJsonTransport(
            stdin=io.BytesIO(json.dumps(response).encode() + b"\n"), stdout=output,
        )
        result = transport.get_json(
            ConnectorContext(organization_id="workspace", company_ids=frozenset({"company-1"}),
                             instance_id="instance-1", granted_permissions=frozenset({"financial.read"})),
            credential=CredentialRef(id="credential-1"), credential_header=NIBO_CREDENTIAL_HEADER,
            origin=NIBO_ORIGIN, path=NIBO_SCHEDULES_PATH,
            query={"$top": "1"}, timeout_seconds=10, max_response_bytes=1024,
        )
        sent = json.loads(output.getvalue().decode().splitlines()[0])
        self.assertEqual(result, {"items": []})
        self.assertEqual(sent["operation"], "nibo.schedules.get")
        self.assertEqual(sent["payload"]["credentialId"], "credential-1")
        self.assertNotIn("password", sent["payload"])
        self.assertNotIn("token", sent["payload"])

    def test_rejects_unapproved_origin_before_host_request(self):
        output = io.BytesIO()
        with self.assertRaises(ConnectorError):
            StdioAuthorizedJsonTransport(stdin=io.BytesIO(), stdout=output).get_json(
                ConnectorContext(organization_id="workspace", company_ids=frozenset({"company-1"}),
                                 instance_id="instance-1", granted_permissions=frozenset({"financial.read"})),
                credential=CredentialRef(id="credential-1"), credential_header="ApiToken",
                origin="https://evil.invalid", path=NIBO_SCHEDULES_PATH,
                query={}, timeout_seconds=1, max_response_bytes=10,
            )
        self.assertEqual(output.getvalue(), b"")


if __name__ == "__main__":
    unittest.main()
