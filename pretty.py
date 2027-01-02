"""Shared look: nebula background, bloom, caption panel."""
import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter

def nebula(w=1080, h=1920, seed=5):
    rng = np.random.default_rng(seed)
    y = np.linspace(0, 1, h // 4)[:, None, None]
    img = np.array((4, 8, 24)) + np.sin(np.pi * y) * np.array((6, 14, 34))
    img = np.repeat(img, w // 4, axis=1)
    for color in ((70, 20, 110), (0, 80, 130), (120, 40, 60)):
        noise = Image.fromarray((rng.random((9, 6)) * 255).astype("uint8")).resize((w // 4, h // 4), Image.BICUBIC)
        img = img + (np.clip(np.array(noise) / 255 - .45, 0, 1) * .6)[..., None] * np.array(color)
    return Image.fromarray(np.clip(img, 0, 255).astype("uint8")).filter(ImageFilter.GaussianBlur(28)).resize((w, h), Image.BICUBIC)

def bloom(img, strength=.55):
    glow = img.resize((270, 480)).point(lambda v: max(0, v - 90) * 2).filter(ImageFilter.GaussianBlur(9))
    return ImageChops.screen(img, glow.resize(img.size).point(lambda v: int(v * strength)))

def halo(size, color):
    y, x = np.mgrid[-1:1:size * 1j, -1:1:size * 1j]
    a = np.clip(1 - np.hypot(x, y), 0, 1) ** 1.6 * 330
    rgba = np.dstack([np.full((size, size), c) for c in color] + [np.clip(a, 0, 255)])
    return Image.fromarray(rgba.astype("uint8"), "RGBA")

def panel(img, top=1345, bottom=1665):
    shade = Image.new("L", img.size, 0)
    ImageDraw.Draw(shade).rounded_rectangle([50, top, img.width - 50, bottom], 45, fill=130)
    img.paste((0, 0, 0), (0, 0), shade)
    return img
