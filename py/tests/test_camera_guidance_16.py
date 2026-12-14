"""Single-image guidance contract tests. No network or model calls."""
import json
import unittest
from providers.vision.guidance import decision_events
from providers.vision.prompts import _build_prompt, _build_retry_prompt
from providers.vision.response_parser import _events_from_raw_text
from providers.vision.tip_policy import _should_reject_redundant_move
from app.services.analyze_service import normalize_event


class CameraGuidanceTests(unittest.TestCase):
    def decision(self, **values):
        return {"state":"adjust","observation":"人物头后有灯杆","instruction":"稍换角度，避开头后的灯杆",
                "action_type":"change_viewpoint","overlay":None,"needs_visual_recheck":True,**values}

    def test_specific_instruction_survives_and_does_not_invent_target(self):
        events=_events_from_raw_text(json.dumps(self.decision(),ensure_ascii=False),"portrait",{})
        self.assertEqual(events[2]["text"],"稍换角度，避开头后的灯杆")
        self.assertIsNone(events[1]["target_point_norm"])

    def test_ready_and_lighting_do_not_create_movement_arrows(self):
        overlay={"grid":"center","target_point_norm":[.5,.5]}
        for value in (self.decision(state="ready",overlay=overlay),self.decision(action_type="lighting",overlay=overlay)):
            events=decision_events(value)
            self.assertIsNone(events[1]["target_point_norm"])

    def test_fenced_valid_json_is_not_displayed_as_raw_json(self):
        text="```json\n"+json.dumps(self.decision())+"\n```"
        events=_events_from_raw_text(text,"portrait",{})
        self.assertEqual(events[0]["type"],"guidance")

    def test_invalid_json_contract_is_retried_instead_of_shown_as_advice(self):
        self.assertIsNone(_events_from_raw_text('{"state":"wrong","instruction":"乱写"}',"portrait",{}))

    def test_reframe_requires_valid_observed_coordinates(self):
        value=self.decision(action_type="reframe",overlay={"grid":"none","target_point_norm":[.33,.5]})
        self.assertEqual(decision_events(value)[1]["target_point_norm"],[.33,.5])
        for point in ([float("nan"),.5],[1.2,.5],[.5]):
            value["overlay"]["target_point_norm"]=point
            self.assertIsNone(decision_events(value))

    def test_plain_text_fallback_does_not_assign_default_composition(self):
        events=_events_from_raw_text("向左一点，避开人物头后的灯杆","portrait",{})
        self.assertEqual(events[0],{"type":"strategy","grid":"none","target_point_norm":None})
        self.assertFalse(any(e["type"]=="param" for e in events))

    def test_server_does_not_truncate_meaningful_sentence_to_24_chars(self):
        text="先保持人物不动，你稍微换个角度，避开人物头后那根明显的灯杆"
        self.assertEqual(normalize_event({"type":"ui","text":text})["text"],text)
        self.assertIsNone(normalize_event({"type":"strategy","target_point_norm":None})["target_point_norm"])

    def test_prompt_and_retry_allow_holding_existing_advice(self):
        context={"capture_mode":"portrait","shooting_goal":"自然人像","previous_tip_text":"稍微后退一点"}
        for prompt in (_build_prompt("portrait",context),_build_retry_prompt("portrait",context,1)):
            self.assertIn("不要声称看过调整过程",prompt)
            self.assertIn("当前已经合适",prompt)
            self.assertNotIn("必须与 recent_tip_texts 不同",prompt)
            self.assertNotIn("<=24",prompt)

    def test_legacy_redundant_move_guard_has_readable_keywords(self):
        self.assertTrue(_should_reject_redundant_move([
            {"type":"strategy","target_point_norm":[.5,.5]},
            {"type":"ui","text":"将主体移到画面中心"}],{"subject_center_norm":[.5,.5]}))

    def test_follow_up_requires_current_visual_evidence_instead_of_trusting_history(self):
        prompt=_build_prompt("portrait",{"previous_tip_text":"往窗户方向转一点"})
        self.assertIn("先独立观察当前图片",prompt)
        self.assertIn("历史不是当前事实",prompt)
        self.assertIn("只有当前图片有明确证据时才沿用旧动作",prompt)
        self.assertNotIn("上个动作没完成就继续保持",prompt)

    def test_recheck_flag_survives_the_server_event_contract(self):
        events=decision_events(self.decision(state="ready",needs_visual_recheck=False))
        self.assertFalse(events[0]["needs_visual_recheck"])


if __name__=="__main__":unittest.main()
