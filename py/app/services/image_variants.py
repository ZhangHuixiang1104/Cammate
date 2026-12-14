"""Bounded image preview encoding shared by public posts and private conversations."""
from io import BytesIO
from fastapi import HTTPException
from PIL import Image, ImageOps, UnidentifiedImageError


def preview_webp(source: bytes, maximum_side: int) -> bytes:
    try:
        with Image.open(BytesIO(source)) as original:
            if original.width * original.height > 40_000_000:
                raise HTTPException(413, 'image pixel count exceeds preview limit')
            picture = ImageOps.exif_transpose(original)
            picture.thumbnail((maximum_side, maximum_side), Image.Resampling.LANCZOS)
            picture = picture.convert('RGBA' if 'A' in picture.getbands() else 'RGB')
            out = BytesIO()
            picture.save(out, format='WEBP', quality=78, method=4)
            return out.getvalue()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise HTTPException(422, 'image cannot be previewed') from exc
