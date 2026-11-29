"""mix_cache.py: cache_mix.pt = random Odia subset (keeps Odia skill fresh) + new English/mixed items x3."""
import torch, random
random.seed(1)
old = torch.load("data/cache_t3.pt", weights_only=False); new = torch.load("data/cache_new.pt", weights_only=False)
mix = random.sample(old, 4500) + new * 3; random.shuffle(mix)
torch.save(mix, "data/cache_mix.pt"); print(len(old), len(new), "->", len(mix))
