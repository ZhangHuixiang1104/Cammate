"""Validate reference-model configuration without sending images or API requests."""
from pathlib import Path
import json,os,sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app.services.photo_agent.client import ToolCallClient
from app.core.database import open_db

planning=ToolCallClient()
url=os.getenv('ARK_CHAT_API_URL','').strip() or os.getenv('ARK_API_URL','').strip().replace('/responses','/chat/completions')
vision=ToolCallClient(endpoint=(url,os.getenv('ARK_API_KEY',''),os.getenv('ARK_MODEL','')))
conn=open_db()
tables={row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")};conn.close()
assert {'photo_references','reference_plan_versions','creative_job_deletions'}<=tables
print(json.dumps({'planning_client_configured':bool(planning.model),'vision_client_configured':bool(vision.model),
                  'reference_tables_ready':True,'model_requests_sent':0}))
