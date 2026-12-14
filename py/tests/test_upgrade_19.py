"""Photo geometry and multi-dimensional guidance; no paid model calls."""
from io import BytesIO
import json
import sqlite3
import unittest
from providers.vision.guidance import decision_events
from providers.vision.prompts import _build_prompt
from app.services.community.photo_dimensions import dimensions, save_dimensions
from PIL import Image


class PhotoGeometryTests(unittest.TestCase):
    def image(self, size, orientation=1):
        image=Image.new('RGB',size)
        exif=Image.Exif();exif[274]=orientation
        out=BytesIO();image.save(out,format='JPEG',exif=exif)
        return out.getvalue()

    def test_dimensions_follow_exif_display_orientation(self):
        self.assertEqual(dimensions(self.image((800,400))), (800,400))
        self.assertEqual(dimensions(self.image((800,400),6)), (400,800))

    def test_only_metadata_changes_and_original_is_retained(self):
        conn=sqlite3.connect(':memory:')
        conn.execute('CREATE TABLE community_posts(id INTEGER PRIMARY KEY,image_width INTEGER,image_height INTEGER,image_blob BLOB)')
        body=self.image((200,900))
        conn.execute('INSERT INTO community_posts(id,image_blob) VALUES(1,?)',(body,))
        save_dimensions(conn,1,body)
        self.assertEqual(conn.execute('SELECT image_width,image_height,image_blob FROM community_posts').fetchone(),(200,900,body))
        conn.close()


class MultiDimensionTests(unittest.TestCase):
    def decision(self, **kw):
        return {'state':'adjust','observation':'脸部明显偏暗','instruction':'试着让脸朝亮一点的方向',
                'action_type':'lighting','focus':'lighting','checks':{'lighting':'issue','background':'ok'},**kw}

    def test_focus_and_checks_reach_wire_without_creating_overlay(self):
        events=decision_events(self.decision())
        self.assertEqual(events[0]['focus'],'lighting')
        self.assertEqual(events[0]['checks']['background'],'ok')
        self.assertIsNone(events[1]['target_point_norm'])
        self.assertEqual(events[2]['text'],'试着让脸朝亮一点的方向')

    def test_invalid_score_or_unknown_dimension_is_rejected(self):
        for checks in ({'lighting':92},{'lighting':'perfect'},{'beauty':'issue'}):
            self.assertIsNone(decision_events(self.decision(checks=checks)))

    def test_ready_remains_ready_instead_of_forcing_a_new_problem(self):
        events=decision_events(self.decision(state='ready',focus='overall'))
        self.assertEqual(events[0]['state'],'ready')
        self.assertEqual(events[0]['action_type'],'hold')

    def test_prompt_uses_device_context_not_historical_assumptions(self):
        prompt=_build_prompt('portrait',{'lens_facing':'front','exposure_compensation':2})
        for key in ('framing','lighting','viewpoint','pose','background','color'):
            self.assertIn(key,prompt)
        self.assertIn('"lens_facing": "front"',prompt)
        self.assertIn('"exposure_compensation_steps": 2',prompt)
        self.assertIn('不轮流',prompt)
