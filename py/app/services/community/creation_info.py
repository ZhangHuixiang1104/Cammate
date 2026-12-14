"""Presentation metadata distinguishes image jobs from successful text-only guides."""
import time
from .job_policy import _CREATIVE_RESULT_TTL_SEC

def title(kind):
    return {'cocreate':'双人合影','compose':'虚拟打卡','remake_guide':'拍摄参考指导'}.get(kind,'创作记录')

def result_kind(kind):return 'image' if kind in {'compose','cocreate'} else 'text'

def media_status(row):
    if result_kind(row['job_type'])=='text':return 'not_applicable'
    if row['error_code']=='result_expired':return 'expired'
    if row['status']!='success':return 'not_ready'
    if row['error_code']=='result_expired' or (row['finished_at'] or row['updated_at'])+_CREATIVE_RESULT_TTL_SEC<=time.time():return 'expired'
    return 'available' if row['result_storage_key'] or row['result_image_path'] or row['legacy_result'] else 'missing'
