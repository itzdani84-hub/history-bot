"""3D depth of the pictures, measured on GitHub's own machine. Same model and same finishing as in images.py, but no paid graphics card."""
import io, os

MODEL = "depth-anything/Depth-Anything-V2-Small-hf"
_MODEL = {}


def ready():
    """True if the model works here. If not, the pictures are measured on Modal, as before."""
    if "m" in _MODEL: return True
    try:
        import torch
        from PIL import Image
        from transformers import pipeline
        torch.set_num_threads(os.cpu_count() or 2)
        m = pipeline("depth-estimation", model=MODEL, device="cpu")
        m(Image.new("RGB", (640, 360), "grey"))
        _MODEL["m"] = m
        return True
    except Exception as e:
        print("depth on this machine not possible, Modal does it:", repr(e)[:200])
        return False


def finish(grey, width, height):
    """A small grey picture: white is near, black is far."""
    from PIL import ImageFilter, ImageOps
    d = ImageOps.autocontrast(grey.convert("L"), cutoff=1).resize((width // 4, height // 4))
    out = io.BytesIO(); d.filter(ImageFilter.MaxFilter(5)).filter(ImageFilter.GaussianBlur(2)).save(out, "JPEG", quality=85)
    return out.getvalue()


def measure(data):
    """The depth picture for one jpeg, or None (it is then shown flat)."""
    try:
        from PIL import Image
        img = Image.open(io.BytesIO(data)).convert("RGB")
        return finish(_MODEL["m"](img)["depth"], img.width, img.height)
    except Exception as e: print("no depth:", repr(e)[:200]); return None
