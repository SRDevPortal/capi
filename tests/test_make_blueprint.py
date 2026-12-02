"""Structural checks for the import template; not a replacement for a Make runtime test."""
import json
from pathlib import Path
import unittest

ROOT=Path(__file__).parents[1]/"integrations/make"

class MakeBlueprintTests(unittest.TestCase):
    def setUp(self):
        self.doc=json.loads((ROOT/"capi-to-meta.blueprint.json").read_text())
        self.top={node['id']:node for node in self.doc['flow']}

    def test_unique_module_ids_and_claim_before_router(self):
        ids=[]
        def walk(nodes):
            for node in nodes:
                ids.append(node['id'])
                walk(node.get('onerror',[]))
                for route in node.get('routes',[]):walk(route['flow'])
        walk(self.doc['flow'])
        self.assertEqual(len(ids),len(set(ids)))
        self.assertEqual([node['id'] for node in self.doc['flow']],[1,2,3,4])
        self.assertFalse(self.top[3]['mapper']['overwrite'])
        self.assertIn('event_id',self.top[3]['mapper']['key'])
        self.assertIn('event_name',self.top[3]['mapper']['key'])

    def test_routes_never_send_meta_credentials_in_body(self):
        for test,route in zip((True,False),self.top[4]['routes']):
            body,http,receipt,store,respond=route['flow']
            self.assertEqual(set(body['mapper']),{'data','test_event_code'} if test else {'data'})
            self.assertEqual(body['filter']['conditions'][0][0]['o'],'text:notequal' if test else 'text:equal')
            self.assertEqual(http['mapper']['jsonStringBodyContent'],'{{'+str(body['id'])+'.json}}')
            self.assertEqual(http['mapper']['headers'][0]['value'],'Bearer {{2.meta.access_token}}')
            self.assertFalse(http['mapper']['allowRedirects'])
            self.assertFalse(http['mapper']['stopOnHttpError'])
            self.assertTrue(http['mapper']['parseResponse'])
            self.assertEqual(store['mapper']['key'],self.top[3]['mapper']['key'])
            self.assertEqual(respond['mapper']['body'],'{{'+str(receipt['id'])+'.json}}')
            self.assertIn(str(http['id'])+'.data.messages',receipt['mapper']['meta_warning_count'])
            self.assertNotIn('access_token',json.dumps(receipt['mapper']))
            self.assertEqual(receipt['mapper']['meta_http_status'],'{{'+str(http['id'])+'.statusCode}}')

    def test_errors_respond_without_replay(self):
        for route in self.top[4]['routes']:
            for node in route['flow'][:-1]:
                error=node['onerror']
                self.assertEqual(error[0]['module'],'gateway:WebhookRespond')
                self.assertIn(int(error[0]['mapper']['status']),(400,502))
                self.assertEqual(error[-1]['module'],'builtin:Ignore')
        self.assertEqual(self.top[3]['onerror'][0]['mapper']['status'],'409')
        scenario=self.doc['metadata']['scenario']
        self.assertTrue(scenario['confidential'])
        self.assertFalse(scenario['sequential'])
        self.assertFalse(scenario['dlq'])

    def test_separate_live_sample_cannot_add_test_code(self):
        live=json.loads((ROOT/'sample-meta-live-body.json').read_text())
        test=json.loads((ROOT/'sample-meta-test-body.json').read_text())
        self.assertNotIn('test_event_code',live)
        self.assertIn('test_event_code',test)
        self.assertEqual(live['data'],test['data'])
        self.assertNotIn('meta',live)
        self.assertNotIn('access_token',json.dumps(live))

class SimpleMakeImportTests(unittest.TestCase):
    def test_no_receipt_structure_dependency_and_responder_not_sequential(self):
        doc=json.loads((ROOT/'capi-to-meta-simple.blueprint.json').read_text())
        self.assertFalse(doc['metadata']['scenario']['sequential'])
        nodes={n['id']:n for n in doc['flow']}
        self.assertEqual(len(nodes),6)
        self.assertEqual(nodes[7]['module'],'json:TransformToJSON')
        self.assertNotIn('type',nodes[7]['parameters'])
        self.assertIn('meta_http_status',nodes[7]['mapper']['object'])
        self.assertIn('6.statusCode',nodes[7]['mapper']['object'])
        self.assertNotIn('access_token',nodes[7]['mapper']['object'])
        self.assertEqual(nodes[9]['mapper']['body'],'{{7.json}}')
        self.assertTrue(all('onerror' not in n and 'routes' not in n for n in nodes.values()))
