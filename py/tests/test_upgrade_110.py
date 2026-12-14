import asyncio
import base64
import io
import json
import unittest
from unittest.mock import patch
import httpx
from PIL import Image
from providers.image_diagnostics import upstream_problem
from providers.image_edit_provider import DoubaoImageEditProvider
from providers.image_errors import ImageGenerationError
from providers.vision.guidance import decision_events
from providers.vision.response_parser import _events_from_raw_text


class ConvergenceTests(unittest.TestCase):
    def value(self,**kw):
        return dict(state='adjust',observation='人物完整，背景有一处小色块',instruction='再换个角度让背景更干净',
                    action_type='change_viewpoint',issue_level='minor',certainty='clear',**kw)
    def test_minor_preferences_cannot_keep_assigning_actions(self):
        events=decision_events(self.value())
        self.assertEqual(events[0]['state'],'ready')
        self.assertFalse(events[0]['needs_visual_recheck'])
        self.assertEqual(events[2]['text'],'现在就可以拍，保持这个角度。')
        self.assertIsNone(events[1]['target_point_norm'])
    def test_uncertainty_does_not_become_a_fake_ready_or_new_fault(self):
        value=self.value();value['certainty']='uncertain'
        events=decision_events(value)
        self.assertEqual(events[0]['state'],'uncertain')
        self.assertEqual(events[0]['action_type'],'none')
    def test_important_problem_is_not_forced_to_ready_by_history(self):
        value=self.value();value.update(issue_level='important',issue_key='face_underexposed',focus='lighting')
        events=decision_events(value)
        self.assertEqual(events[0]['state'],'adjust')
        self.assertEqual(events[0]['issue_key'],'face_underexposed')
    def test_ready_cannot_contradict_a_clear_important_issue(self):
        value=self.value();value.update(issue_level='important',state='ready')
        self.assertIsNone(decision_events(value))
    def test_live_contract_cannot_bypass_convergence_with_legacy_text(self):
        context={'guidance_contract_version':2}
        self.assertIsNone(_events_from_raw_text('继续换个角度','portrait',context))
        self.assertIsNone(_events_from_raw_text(json.dumps({'state':'adjust'}),'portrait',context))
        events=_events_from_raw_text(json.dumps(self.value()),'portrait',context)
        self.assertEqual(events[0]['state'],'ready')


class GenerationDiagnosisTests(unittest.TestCase):
    def test_upstream_details_are_bounded_and_sensitive_data_redacted(self):
        response=httpx.Response(400,headers={'x-request-id':'test-request-42'},json={'error':{
            'code':'InvalidParameter.Image','message':'image https://example.test/a?token=secret data:image/jpeg;base64,'+'A'*150+' Bearer secret-value api_key=secret-value'}})
        code,request,message=upstream_problem(response)
        self.assertEqual(code,'InvalidParameter.Image');self.assertEqual(request,'test-request-42')
        self.assertLessEqual(len(message),180)
        for secret in ('secret-value','example.test','A'*80):self.assertNotIn(secret,message)
    def test_three_image_400_is_not_repeated_and_retains_support_reference(self):
        data=io.BytesIO();Image.new('RGB',(128,128)).save(data,'JPEG')
        image=base64.b64encode(data.getvalue()).decode();calls=[]
        original=httpx.AsyncClient
        def handle(request):
            calls.append(json.loads(request.content))
            return httpx.Response(400,headers={'x-request-id':'test-3-image'},json={'error':{'code':'InvalidParameter.Image','message':'invalid image'}})
        with patch.dict('os.environ',{'COMMUNITY_IMAGE_API_KEY':'test','COMMUNITY_IMAGE_MODEL':'doubao-seedream-5-5-test','COMMUNITY_IMAGE_RESPONSE_FORMAT':'b64_json'}),patch('providers.image_edit_provider.httpx.AsyncClient',side_effect=lambda **kw:original(transport=httpx.MockTransport(handle),**kw)):
            provider=DoubaoImageEditProvider(config_prefix='COMMUNITY_IMAGE')
            with self.assertRaises(ImageGenerationError) as error:
                asyncio.run(provider.compose([image,image],image,'人物A、人物B、场景'))
        self.assertEqual(len(calls),1);self.assertEqual(len(calls[0]['image']),3)
        self.assertEqual(error.exception.code,'image_request_invalid')
        self.assertFalse(error.exception.retryable)
        self.assertIn('test-3-image',str(error.exception))
