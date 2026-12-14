"""One diagnostic call for a confirmed rejected request, never an ambiguous outcome."""
import argparse,asyncio,json,os,sqlite3,sys,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from providers.image_edit_provider import DoubaoImageEditProvider
from providers.composition_prompts import build_composition_prompt
from providers.image_errors import ImageGenerationError

async def main():
    parser=argparse.ArgumentParser();parser.add_argument('--job',type=int,required=True);args=parser.parse_args()
    conn=sqlite3.connect('file:/data/agent.db?mode=ro',uri=True);conn.row_factory=sqlite3.Row
    row=conn.execute('SELECT job_type,status,error_code,request_payload FROM community_creative_jobs WHERE id=?',(args.job,)).fetchone();conn.close()
    assert row and row['job_type']=='cocreate' and row['status']=='failed' and row['error_code'] in {'image_provider_http','image_request_invalid'}
    directory=Path('/data/release-qa-1.10');directory.mkdir(mode=0o700,exist_ok=True)
    marker=directory/f'probe-{args.job}.started'
    descriptor=os.open(marker,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600);os.close(descriptor)
    payload=json.loads(row['request_payload']);scene=payload.get('reference_image_base64')
    assert scene, 'Only already-uploaded private scene requests are supported'
    provider=DoubaoImageEditProvider(config_prefix='COMMUNITY_IMAGE',fallback_prefix='ARK_IMAGE')
    started=time.monotonic()
    try:
        result=await asyncio.wait_for(provider.compose([payload['person_a_image_base64'],payload['person_b_image_base64']],scene,
             build_composition_prompt(2,'',payload.get('creative_prompt',''))),150)
        target=directory/f'probe-{args.job}-result.json'
        descriptor=os.open(target,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
        with os.fdopen(descriptor,'w') as output:json.dump({'image_base64':result.image_base64,'provider':result.provider,'model':result.model},output)
        report={'ok':True,'elapsed_sec':round(time.monotonic()-started,2),'private_result_saved':True,'paid_calls':1}
    except ImageGenerationError as error:
        report={'ok':False,'elapsed_sec':round(time.monotonic()-started,2),'code':error.code,'message':str(error),'paid_calls':1}
    (directory/f'probe-{args.job}-report.json').write_text(json.dumps(report,ensure_ascii=False),encoding='utf-8')
    print(json.dumps(report,ensure_ascii=False),flush=True)

if __name__=='__main__':asyncio.run(main())
