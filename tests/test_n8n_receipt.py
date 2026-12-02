"""Execute the real N8N receipt script and feed its output into CAPI classification."""
import json
from pathlib import Path
import subprocess
import unittest
from unittest.mock import MagicMock
from test_workflow import Doc, provider

class N8NReceiptContractTests(unittest.TestCase):
    def test_real_script_receipts_match_capi_contract(self):
        root = Path(__file__).parents[1]
        scenarios = [
            ({"statusCode":200,"data":'{"events_received":1,"messages":[],"fbtrace_id":"trace"}'}, "Meta Accepted", True),
            ({"statusCode":200,"data":'{"events_received":1,"messages":["test_event_code does not match an active Test Events session"],"fbtrace_id":"trace"}'}, "Meta Accepted", False),
            ({"statusCode":400,"data":'{"error":{"code":190,"message":"synthetic-secret"}}'}, "Failed", False),
            ({"statusCode":200,"data":{"events_received":1}}, "Meta Accepted", True),
            ({"statusCode":200,"body":'{"events_received":1,"fbtrace_id":"trace"}'}, "Meta Accepted", True),
            ({"statusCode":400,"body":{"error":{"code":190,"message":"synthetic-secret"}}}, "Failed", False),
            ({"statusCode":200,"body":{"events_received":1,"messages":["test_event_code inactive"]}}, "Meta Accepted", False),
            ({"error":"Timeout synthetic-secret"}, "Unknown", False),
            ({"statusCode":502,"body":"<html>Bad gateway</html>"}, "Unknown", False),
            ({"statusCode":200,"body":{"events_received":0}}, "Unknown", False),
        ]
        script = """const fs=require('fs');
const run=new Function('$input','$',fs.readFileSync('integrations/n8n/build-receipt.js','utf8'));
const results=JSON.parse(fs.readFileSync(0,'utf8')).map(result=>run(
 {first:()=>({json:result})},()=>({first:()=>({json:{event_id:'E',config:{dataset_id:'123'}}})}))[0].json);
process.stdout.write(JSON.stringify(results));"""
        results=json.loads(subprocess.check_output(['node','-e',script],cwd=root,
            input=json.dumps([row[0] for row in scenarios]),text=True))
        self.assertNotIn('synthetic-secret',json.dumps(results))
        for output, (_, expected_status, verified) in zip(results,scenarios):
            with self.subTest(expected_status=expected_status, verified=verified):
                response=MagicMock(status_code=output['reply_status'])
                response.json.return_value=output['receipt']
                status,info=provider.classify_delivery(Doc(delivery_transport='N8N',dataset_id='123'),
                    {'data':[{'event_id':'E'}]},response)
                self.assertEqual(status,expected_status)
                self.assertEqual(provider.test_receipt_result(status,info)[0],verified)
