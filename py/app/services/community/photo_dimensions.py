"""Persist display dimensions once; never decode image blobs while listing a feed."""
from io import BytesIO
from PIL import Image


def dimensions(content: bytes) -> tuple[int, int]:
    with Image.open(BytesIO(content)) as image:
        width, height = image.size
        if image.getexif().get(274, 1) in (5, 6, 7, 8):
            width, height = height, width
        return width, height


def save_dimensions(conn, post_id: int, content: bytes) -> None:
    width, height = dimensions(content)
    conn.execute("UPDATE community_posts SET image_width=?, image_height=? WHERE id=?",
                 (width, height, post_id))
