"""Small action-attention policy and weights-only checkpoints."""

import json
import math
import os
from pathlib import Path
import tempfile

import torch
from torch import nn

from .simulator import FEATURE_DIM, City


class Policy(nn.Module):
    """Score each action with candidate context (deviation from the mean candidate)."""

    def __init__(self):
        super().__init__()
        self.encoder = nn.Sequential(nn.Linear(FEATURE_DIM, 32), nn.Tanh())
        self.context = nn.Linear(32, 32, bias=False)
        self.query = nn.Linear(32, 32, bias=False)
        self.key = nn.Linear(32, 32, bias=False)
        self.score = nn.Linear(32, 1, bias=False)
        self.metadata = {}

    def forward(self, features: torch.Tensor) -> torch.Tensor:
        encoded = self.encoder(features)
        # Relative candidate context: how this action differs from the average option.
        encoded = encoded + self.context(encoded - encoded.mean(dim=0, keepdim=True))
        query = self.query(encoded.mean(dim=0))
        attention = (self.key(encoded) * query).sum(dim=-1) / math.sqrt(32)
        return self.score(encoded).squeeze(-1) + attention

    @torch.inference_mode()
    def choose(self, city: City, sample: bool = False) -> int:
        actions = city.actions
        if len(actions) == 1:
            return actions[0]
        features = torch.as_tensor(
            city.features(), dtype=torch.float32, device=self.score.weight.device
        )
        logits = self(features)
        index = (
            torch.distributions.Categorical(logits=logits).sample()
            if sample
            else logits.argmax()
        )
        return actions[int(index)]

    def save(self, path, metadata: dict) -> None:
        metadata = _json_metadata(metadata)
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
                temporary = Path(stream.name)
                torch.save(
                    {
                        "format_version": 2,
                        "state_dict": self.state_dict(),
                        "metadata": metadata,
                    },
                    stream,
                )
            os.replace(temporary, path)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
        self.metadata = metadata


def _json_metadata(metadata: dict) -> dict:
    if not isinstance(metadata, dict):
        raise ValueError("Checkpoint metadata must be a JSON object")
    return json.loads(json.dumps(metadata, allow_nan=False))


def load_policy(path) -> Policy:
    checkpoint = torch.load(path, map_location="cpu", weights_only=True)
    if not isinstance(checkpoint, dict) or checkpoint.get("format_version") != 2:
        raise ValueError("Unsupported routing policy checkpoint format (v2 required; retrain)")
    metadata = _json_metadata(checkpoint["metadata"])
    policy = Policy()
    policy.load_state_dict(checkpoint["state_dict"], strict=True)
    policy.metadata = metadata
    return policy.eval()
