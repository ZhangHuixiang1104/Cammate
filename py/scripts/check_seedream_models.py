"""Query account-visible Seedream model IDs without generating images."""

import json
import os
from pathlib import Path
import sys
import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.core.config import load_runtime_env

load_runtime_env()


def main():
    key = (
        os.getenv("COMMUNITY_IMAGE_API_KEY", "").strip()
        or os.getenv("ARK_IMAGE_API_KEY", "").strip()
    )
    if not key:
        print("Image API key is not configured.")
        return 2
    with httpx.Client(timeout=20, trust_env=False, follow_redirects=False) as client:
        response = client.get(
            "https://ark.cn-beijing.volces.com/api/v3/models",
            headers={"Authorization": "Bearer " + key},
        )
        if not response.is_success:
            print(
                json.dumps(
                    {
                        "http_status": response.status_code,
                        "message": "Check Ark API key and account access",
                    }
                )
            )
            return 2
        values = [
            {"id": x.get("id"), "name": x.get("name")}
            for x in response.json().get("data", [])
            if x.get("domain") == "ImageGeneration"
            or "seedream" in x.get("id", "").lower()
        ]
        print(
            json.dumps(
                {
                    "visible_image_models": values,
                    "note": "Visibility is not an image-generation acceptance test.",
                },
                ensure_ascii=False,
                indent=2,
            )
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
