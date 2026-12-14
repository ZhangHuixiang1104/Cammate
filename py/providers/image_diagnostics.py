"""Bounded, redacted upstream diagnostics; never expose the raw response body."""
import re


def safe_text(value, limit=180):
    value=str(value or '')[:2000]
    value=re.sub(r'data:image/[^\s"\']+', '[image]', value, flags=re.I)
    value=re.sub(r'https?://[^\s"\']+', '[url]', value, flags=re.I)
    value=re.sub(r'(?i)(bearer\s+|(?:api[_-]?key|token|secret)\s*[=:]\s*)[^\s,;"\']+', r'\1[redacted]', value)
    value=re.sub(r'\bsk-[A-Za-z0-9_-]+', '[redacted]',value)
    value=re.sub(r'[A-Za-z0-9+/=_-]{80,}', '[data]',value)
    return ' '.join(value.split())[:limit]


def upstream_problem(response):
    try:
        body=response.json()
    except ValueError:
        body={}
    if not isinstance(body,dict):body={}
    error=body.get('error',{})
    error=error if isinstance(error,dict) else {'message':error}
    code=safe_text(error.get('code') or body.get('code') or 'unknown',80)
    request_id=safe_text(response.headers.get('x-request-id') or response.headers.get('x-tt-logid')
                         or body.get('request_id') or error.get('request_id') or '',100)
    message=safe_text(error.get('message') or body.get('message') or '')
    return code,request_id,message


NON_RETRYABLE_INPUT_CODES=frozenset({'image_request_invalid','image_provider_http','image_authentication',
                                    'image_configuration','request_invalid','image_output_policy','image_input_policy'})

def rejection(status, code, upstream_message=''):
    """HTTP status alone cannot distinguish policy rejection from invalid parameters."""
    if code.startswith(('OutputImageSensitiveContentDetected','OutputImageRiskDetection')):
        # PolicyViolation is broader than copyright; only name copyright if the
        # provider actually supplied that reason.
        copyright_hint='copyright' in upstream_message.lower() or '版权' in upstream_message
        reason='服务商提示生成图片可能涉及版权限制' if copyright_hint else '服务商内容规则限制'
        return 'image_output_policy',f'生成结果未通过云端审核（{reason}），本次没有可展示的图片',False
    if code.startswith(('InputImageSensitiveContentDetected','InputTextSensitiveContentDetected','SensitiveContentDetected','InputTextRiskDetection','InputImageRiskDetection')):
        return 'image_input_policy','输入内容未通过云端审核，请使用自己的原创或有授权的照片与描述',False
    if status in (400,422) and code.startswith(('InvalidParameter','InvalidImage','MissingParameter')):
        return 'image_request_invalid','图片或参数不符合接口要求，请检查输入',False
    if status in (401,403):return 'image_authentication','云端鉴权失败，请联系管理员',False
    if status==429:return 'image_rate_limited','云端限流，请稍后重试',True
    if status in (400,422):return 'image_provider_http','云端拒绝本次请求，具体原因请参考错误码和请求编号',False
    return 'image_outcome_unknown','云端生成结果待核查，请勿重复提交',False

def public_failure(code,message):
    # Legacy rows retain their original audit text; presentation may correct old categorization.
    if 'OutputImageSensitiveContentDetected' in message or 'OutputImageRiskDetection' in message:
        new,text,_=rejection(400,'OutputImageSensitiveContentDetected.PolicyViolation' if 'PolicyViolation' in message else 'OutputImageSensitiveContentDetected',message)
        reference=re.search(r'请求编号\s+([A-Za-z0-9_-]{1,100})',message)
        return new,text+(f'；请求编号 {reference.group(1)}' if reference else '')
    return code,message
