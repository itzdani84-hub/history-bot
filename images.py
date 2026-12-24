import io, modal
app = modal.App("reel-images")
image = (modal.Image.debian_slim(python_version="3.12")
    .pip_install("torch", "diffusers>=0.37", "transformers", "accelerate", "sentencepiece", "protobuf", "pillow")
    .env({"HF_HOME": "/cache"}))
cache = modal.Volume.from_name("reel-models", create_if_missing=True)

@app.cls(image=image, gpu="L40S", volumes={"/cache": cache}, max_containers=1, timeout=1200, scaledown_window=60)
class Flux:
    @modal.enter()
    def load(self):
        import torch
        from diffusers import Flux2KleinPipeline
        self.pipe = Flux2KleinPipeline.from_pretrained("black-forest-labs/FLUX.2-klein-4B", torch_dtype=torch.bfloat16).to("cuda")

    @modal.method()
    def make(self, prompt: str) -> bytes:
        img = self.pipe(prompt=prompt, width=1280, height=720, num_inference_steps=4, guidance_scale=1.0).images[0]
        out = io.BytesIO(); img.save(out, "JPEG", quality=90)
        return out.getvalue()
