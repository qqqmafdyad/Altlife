from __future__ import annotations

import base64
import io
import random
import secrets
import string
from datetime import UTC, datetime, timedelta

from . import store

CHARS = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
CAPTCHA_LENGTH = 4
CAPTCHA_EXPIRY_MINUTES = 5
WIDTH = 160
HEIGHT = 60


def generate_captcha() -> tuple[str, str]:
    answer = "".join(random.choices(CHARS, k=CAPTCHA_LENGTH))
    captcha_id = secrets.token_urlsafe(16)
    expires_at = (datetime.now(UTC) + timedelta(minutes=CAPTCHA_EXPIRY_MINUTES)).isoformat()
    store.create_captcha(captcha_id, answer.lower(), expires_at)

    image_b64 = _render_image(answer)
    return captcha_id, f"data:image/png;base64,{image_b64}"


def _render_image(text: str) -> str:
    from PIL import Image, ImageDraw, ImageFont

    bg_color = (26, 28, 30)
    text_color = (217, 205, 174)
    noise_color = (90, 82, 68)

    img = Image.new("RGB", (WIDTH, HEIGHT), bg_color)
    draw = ImageDraw.Draw(img)

    try:
        font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf", 32)
    except (OSError, IOError):
        try:
            font = ImageFont.truetype("arial.ttf", 32)
        except (OSError, IOError):
            font = ImageFont.load_default(size=32)

    for _ in range(5):
        x1, y1 = random.randint(0, WIDTH), random.randint(0, HEIGHT)
        x2, y2 = random.randint(0, WIDTH), random.randint(0, HEIGHT)
        draw.line([(x1, y1), (x2, y2)], fill=noise_color, width=1)

    for _ in range(50):
        x, y = random.randint(0, WIDTH - 1), random.randint(0, HEIGHT - 1)
        draw.point((x, y), fill=noise_color)

    total_width = 0
    char_sizes = []
    for ch in text:
        bbox = font.getbbox(ch)
        w = bbox[2] - bbox[0]
        char_sizes.append(w)
        total_width += w

    spacing = 4
    total_width += spacing * (len(text) - 1)
    x_start = (WIDTH - total_width) // 2

    x = x_start
    for i, ch in enumerate(text):
        y_offset = random.randint(-4, 4)
        y = (HEIGHT - 32) // 2 + y_offset
        draw.text((x, y), ch, fill=text_color, font=font)
        x += char_sizes[i] + spacing

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode("ascii")
